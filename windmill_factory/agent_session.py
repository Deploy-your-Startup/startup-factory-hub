"""One native Claude Code or Codex session per station visit, in a container of its own.

The CLI keeps its own tools, conversation and context. Windmill still owns the flow and this
module still owns limits, evidence and the files that may return to the checkout.
"""

import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import tarfile
import tempfile
import time
import uuid

from windmill_factory import (
    browser_login, budgets, claude_client, codex_client, core, order_runner, recovery, sessions, spending, usage,
)

PROTOCOLS = {"claude": "claude-code", "anthropic": "claude-code", "codex": "codex", "responses": "codex"}
NAMES = {"claude-code": "Claude Code", "codex": "Codex"}
AUTO = "auto"
MEMORY_MB = 4096
IMAGE = re.compile(r"[a-z0-9][a-z0-9._/-]*(?::[a-zA-Z0-9_.-]+)?(?:@sha256:[0-9a-f]{64})?")
MAX_FILES_BYTES = 512 * 1024 * 1024
SPARE_LOGIN_SECONDS = 60
OLD_SHELL = "You have a shell tool in an isolated checkout."
PROMPT = (
    "You work in a full agent session with your own tools. The repository is the current directory and "
    "belongs to this visit alone. Project dependencies may be missing. Install them the way the project describes. "
)
SERVERS = {
    "claude-code": "Start an application as a background command. It stays open while you test it.",
    "codex": (
        "Start an application in its own command session without & and leave that session running. "
        "It stays open while you test it. Processes sent to the background end with their command."
    ),
}
DOCKER = (
    " Docker and Docker Compose work here with an engine that belongs to this visit. It starts with the first "
    "docker command, so run docker info before a tool that opens the Docker socket itself. Published ports are "
    "on localhost and bind mounts work below /workspace. If the project describes a Compose stack, start it, wait "
    "until it is healthy and use the application like a person would. Each visit downloads the images again, which can "
    "take several minutes. Give that command enough time. Containers and data end with this visit. "
)
VISUAL = (
    "\nFor every change people can see: start the application, use the affected flow in a real browser with "
    "synthetic data, take screenshots at desktop and phone width and open them with your image tool. {next} "
    "Never claim to have seen something you did not open.\n"
    "Chromium is already installed at /usr/bin/chromium. For your own checks do not download a browser. Use Node with "
    "require('/usr/local/lib/node_modules/playwright-core').chromium.launch({{executablePath: '/usr/bin/chromium'}}). "
    "Run the project's own browser tests with the browser version the project pins."
)
BUILD = VISUAL.format(next=(
    "Fix what looks or behaves wrong, then look again. Keep screenshots outside the repository unless the "
    "project asks for them."
))
REVIEW = VISUAL.format(next=(
    "Report what looks or behaves wrong as a finding. Your checkout is a disposable copy: you may install, build "
    "and run, but no file you change is kept."
))
CONTINUE = "The session was paused and continues now. Finish the station. End with the required JSON object."
FAILURES = {
    "authentication_failed": "The model sign-in was rejected. Please sign in again in the Factory Hub.",
    "rate_limit": "The usage limit of the model access is reached. Please try again later.",
    "billing_error": "The model provider rejected the request because of billing.",
    "model_not_found": "This model is not available with the selected access.",
    "workspace": "The files of the agent session could not be read. The checkout is unchanged.",
}


def validate(station, flow):
    """Check station settings before any order starts. Never weaken an existing restriction."""
    harness, runner = station.get("harness"), station.get("runner")
    if harness is None:
        if runner is not None:
            raise ValueError("runner needs a harness on the same station.")
        return
    if station.get("kind") != "agent" or station.get("operation") == "handoff" or station.get("role") == "result":
        raise ValueError("harness applies to working agent stations only.")
    if not isinstance(harness, dict) or set(harness) != {"type"} or harness["type"] not in (AUTO, *NAMES):
        raise ValueError("harness needs a type: auto, claude-code or codex. Set model and effort on the station.")
    if flow.get("storage") == "records":
        raise ValueError("A harness needs a line with a Git repository.")
    if "tools" in station or station.get("tool_policy"):
        raise ValueError("A harness brings its own tools. Remove tools and tool_policy, or keep the Factory tools.")
    from .sandbox import policy

    if policy(flow.get("sandbox", {}), station.get("sandbox", {}))["enabled"]:
        raise ValueError("A harness runs in its own container and cannot apply sandbox rules. Turn sandbox off here.")
    if runner is None:
        return
    if not isinstance(runner, dict) or not runner or set(runner) - {"memory_mb", "image"}:
        raise ValueError("runner supports memory_mb and image.")
    memory = runner.get("memory_mb", MEMORY_MB)
    if type(memory) is not int or not 1024 <= memory <= 16384:
        raise ValueError("runner.memory_mb must be a whole number between 1024 and 16384.")
    image = runner.get("image", "worker")
    if not isinstance(image, str) or len(image) > 255 or not IMAGE.fullmatch(image):
        raise ValueError("runner.image must be a local image reference.")


def harness_for(station, provider):
    """The CLI has to fit the selected model access."""
    fitting = PROTOCOLS.get(provider.get("protocol", "openai"))
    wanted = station["harness"]["type"]
    if not fitting:
        raise ValueError(f"{provider.get('name', 'This access')} has no native agent session. Choose Claude or Codex.")
    if wanted not in (AUTO, fitting):
        raise ValueError(f"This station needs {NAMES[wanted]}, but its model access belongs to {NAMES[fitting]}.")
    return fitting


def check(flow, providers):
    for key, station in flow["stations"].items():
        if station.get("harness"):
            validate(station, flow)
            harness_for(station, providers[key])


# Sign-in. Only a short-lived access token enters the container. The Hub keeps the renewal token.


def claude_login():
    try:
        record = json.loads((core.DATA / "claude/.credentials.json").read_text())["claudeAiOauth"]
        return record["accessToken"], record["expiresAt"] / 1000
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError(claude_client.ERRORS["authentication_failed"]) from None


def codex_login(provider):
    try:
        auth = json.loads((codex_client.home_for(provider["oauth_id"]) / "auth.json").read_text())
        body = auth["tokens"]["access_token"].split(".")[1]
        expires = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))["exp"]
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        raise ValueError("Please sign in with ChatGPT again for this access.") from None
    return {**auth, "tokens": {**auth["tokens"], "refresh_token": ""}}, expires


def login(provider, renew):
    """Return the session login and the seconds it can be used."""
    protocol = provider["protocol"]
    if protocol in ("anthropic", "responses"):
        address = provider["base_url"].rstrip("/")
        if protocol == "anthropic":
            address = address.removesuffix("/v1")
        return {"api_key": provider["api_key"], "base_url": address}, float("inf")
    read = claude_login if protocol == "claude" else lambda: codex_login(provider)
    value, expires = read()
    if expires - time.time() < 5 * 60:
        renew()
        value, expires = read()
    left = expires - time.time() - SPARE_LOGIN_SECONDS
    if left < 30:
        raise ValueError(FAILURES["authentication_failed"])
    return ({"oauth": value} if protocol == "claude" else {"auth": value}), left


def renew(provider, meter):
    """Each CLI renews its own sign-in. Claude Code does so with its next regular request."""
    if provider["protocol"] == "codex":
        with codex_client.Client(provider["oauth_id"]) as client:
            client.request("account/read", {"refreshToken": True})
        return
    meter(lambda: claude_client.completion(
        {**provider, "timeout": 60}, {"messages": [{"role": "user", "content": "Reply with OK."}]}
    ))


# Files


def listed(work):
    names = core.git(work, "ls-files", "-co", "--exclude-standard", "-z").split("\0")
    return sorted({name for name in names if name})


def owned(member):
    member.uid = member.gid = 1000
    member.uname = member.gname = ""
    return member


def pack(path, work, files, state):
    """The checkout with its history, without ignored files from the worker."""
    with tarfile.open(path, "w") as target:
        for name in ("workspace", "engine", "session", "session/state"):
            folder = tarfile.TarInfo(name)
            folder.type, folder.mode = tarfile.DIRTYPE, 0o755
            target.addfile(owned(folder))
        target.add(work / ".git", arcname="workspace/.git", filter=owned)
        files_here = [name for name in listed(work) if os.path.lexists(work / name)]
        # Docker creates folders that the archive does not name as root. The agent could add no file there.
        folders = {parent.as_posix() for name in files_here for parent in list(Path(name).parents)[:-1]}
        for name in (*sorted(folders), *files_here):
            target.add(work / name, arcname="workspace/" + name, recursive=False, filter=owned)
        for name, content in files.items():
            if isinstance(content, Path):
                target.add(content, arcname="session/" + name, recursive=False, filter=owned)
                continue
            entry = tarfile.TarInfo("session/" + name)
            entry.size, entry.mode = len(content), 0o600
            target.addfile(owned(entry), io.BytesIO(content))
        if state and state.exists():
            with tarfile.open(state) as saved:
                for member in saved:
                    member.name = "session/state/" + member.name
                    target.addfile(owned(member), saved.extractfile(member) if member.isfile() else None)


def unpack(output, work, state, writable=True):
    """Bring back files only. Git metadata, links that leave the checkout and special files never return."""
    if output.stat().st_size > MAX_FILES_BYTES:
        raise ValueError("The agent session returned too many files.")
    with tempfile.TemporaryDirectory(dir=work.parent) as temporary:
        scratch = Path(temporary)
        with tarfile.open(output) as archive:
            for name in ("workspace.tar", "state.tar"):
                source = archive.extractfile("./" + name if "./" + name in archive.getnames() else name)
                with (scratch / name).open("wb") as target:
                    shutil.copyfileobj(source, target)
        os.replace(scratch / "state.tar", state)
        if not writable:
            return
        files = scratch / "files"
        files.mkdir()
        with tarfile.open(scratch / "workspace.tar") as archive:
            members = archive.getmembers()
            for member in members:
                if any(part.casefold() == ".git" for part in Path(member.name).parts):
                    raise ValueError("Forbidden file change: Git metadata")
            try:
                archive.extractall(files, members, filter="data")
            except tarfile.FilterError:
                raise ValueError("Forbidden file change: unsafe path or link") from None
        for name in listed(work):
            path = work / name
            if path.is_symlink() or path.is_file():
                path.unlink()
        root = work.resolve()
        for member in members:
            source, target = files / member.name, work / member.name
            if member.isdir():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.parent.resolve().is_relative_to(root):
                raise ValueError("Forbidden file change: unsafe path or link")
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            shutil.move(source, target)


# Events


class Ledger:
    """Live usage of one container run, in the same receipts as every other model call."""

    def __init__(self, step, run, provider, baseline):
        self.run, self.provider, self.baseline = run, provider, baseline or {}
        self.directory = core.DATA / "jobs" / step["id"] / "usage"
        self.directory.mkdir(parents=True, exist_ok=True)
        self.entry = dict(
            id=uuid.uuid4().hex, protocol=provider["protocol"], model=provider["model"],
            requested_model=provider["model"], state="running", native_session=True, started=time.time(),
        )
        self.messages, self.thread, self.saved, self.changed = {}, None, 0, False
        self.write()

    def write(self):
        self.entry["seconds"] = round(time.time() - self.entry["started"], 3)
        usage.write(self.directory / (self.entry["id"] + ".json"), self.entry)
        spending.record(self.run, self.entry)
        self.saved, self.changed = time.monotonic(), False

    def save(self):
        """Limits read these receipts, also while a long command produces no new usage."""
        if self.changed and time.monotonic() - self.saved > 3:
            self.write()

    def event(self, event):
        kind, protocol = event["type"], self.provider["protocol"]
        if kind == "session" and isinstance(event.get("model"), str):
            self.entry["model"] = self.entry["reported_model"] = event["model"][:160]
        elif kind == "usage":
            self.messages[event.get("id")] = (event.get("model"), usage.tokens(event.get("usage"), protocol))
            self.total([value for value in self.messages.values()])
        elif kind == "segment_usage" and (counts := usage.tokens(event.get("usage"), protocol)):
            # The closing receipt also covers output that individual messages report too early.
            if counts["total"] >= self.entry.get("total", 0):
                self.total([(self.entry["model"], counts)])
        elif kind == "thread_usage" and (counts := usage.tokens(event.get("usage"), protocol)):
            self.thread = counts
            self.total([(self.entry["model"], {k: max(0, v - self.baseline.get(k, 0)) for k, v in counts.items()})])
        self.save()

    def total(self, rows):
        counts, dollars = {}, 0
        for model, row in rows:
            for key, value in row.items():
                counts[key] = counts.get(key, 0) + value
            price = usage.price(self.run.get("pricing", usage.CATALOG), model or self.entry["model"], row)
            dollars = None if dollars is None or "api_usd" not in price else dollars + price["api_usd"]
        self.changed = True
        self.entry.update(counts)
        self.entry.pop("api_usd", None)
        if counts and dollars is not None:
            self.entry["api_usd"] = dollars

    def close(self, failure=None):
        self.entry["state"] = "failed" if failure else "done"
        if failure:
            self.entry["failure"] = failure
        elif "total" not in self.entry:
            self.entry["usage_issue"] = "missing"
        self.write()


class Transcript:
    """The visible session. Tool names and output, never private reasoning or a login."""

    def __init__(self, step, run, context, messages, secrets, timing):
        self.step, self.run, self.secrets, self.timing = step, run, secrets, timing
        self.messages = messages or [{"role": "user", "content": json.dumps(context, ensure_ascii=False)}]
        self.started, self.changed, self.saved = {}, True, 0

    def event(self, event):
        kind = event["type"]
        if kind == "text":
            self.messages.append({"role": "assistant", "content": event["text"]})
        elif kind == "tool":
            self.started[event["id"]] = (event["name"], time.time())
            call = {"name": event["name"], "arguments": event["input"]}
            self.messages.append({"role": "assistant", "tool_calls": [{"function": call}]})
        elif kind == "tool_result":
            self.messages.append({"role": "tool", "content": event["output"]})
            name, started = self.started.pop(event["id"], ("tool", time.time()))
            code = event.get("exit")
            if code is None and event.get("failed") is not None:
                code = int(event["failed"])
            if self.timing:
                self.timing("shell" if name == "Bash" else name, started, {"exit_code": code})
        else:
            return
        self.messages, self.changed = self.messages[:1] + self.messages[1:][-600:], True
        self.save()

    def save(self, force=False):
        if self.changed and (force or time.monotonic() - self.saved > 1):
            sessions.record(self.step, self.run, self.messages, self.secrets)
            self.changed, self.saved = False, time.monotonic()


# Session


def queue():
    root = core.DATA / "sandbox-queue"
    heartbeat = root / "heartbeat"
    if order_runner.enabled() or not heartbeat.exists() or time.time() - heartbeat.stat().st_mtime > 15:
        raise RuntimeError("Agent sessions need the local Docker runner. Start the Hub with scripts/start-compose.py.")
    return root


def container(files, work, state, runner, cache, on_event, should_stop, writable):
    """Run one container to its end. Returns its last event."""
    with tempfile.TemporaryDirectory(dir=queue(), prefix="session-") as directory:
        task = Path(directory)
        pack(task / "input.tar", work, files, state)
        (task / "input.tar").chmod(0o600)
        lease = task / "lease"
        lease.touch()
        request = {"cache": cache, "memory_mb": runner.get("memory_mb", MEMORY_MB), "image": runner.get("image")}
        (task / "partial").write_text(json.dumps(request))
        (task / "partial").replace(task / "request")
        final, position, rest = None, 0, b""
        while True:
            done = (task / "result").exists()
            os.utime(lease)
            if (task / "events").exists():
                with (task / "events").open("rb") as stream:
                    stream.seek(position)
                    chunk = stream.read()
                position += len(chunk)
                *lines, rest = (rest + chunk).split(b"\n")
                for line in lines:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                        continue
                    if event["type"] in ("result", "stopped", "error"):
                        final = event
                    elif event["type"] == "engine":
                        (task / "engine").touch()
                    else:
                        on_event(event)
            if done:
                break
            if not (task / "stop").exists() and should_stop():
                (task / "stop").touch()
            time.sleep(0.3)
        outcome = json.loads((task / "result").read_text())
        if outcome.get("out_of_memory"):
            raise RuntimeError("The agent session ran out of memory. Raise runner.memory_mb on this station.")
        if "error" in outcome or final is None:
            raise RuntimeError("The agent session container failed. Check Docker and the runner log.")
        if final.get("kind") != "workspace":
            unpack(task / "output.tar", work, state, writable)
        return final


def prompt(config, runtime, harness, operation):
    from .feature_execution import BUILDERS

    text = config["prompt"].replace(OLD_SHELL, PROMPT + SERVERS[harness] + DOCKER)
    optional = {k: v for k, v in runtime.packages.items() if k not in runtime.active}
    if optional:
        text += "\nOptional project skills. Read SKILL.md in the folder before using one: " + json.dumps(
            {k: {"path": v["path"], "description": v["description"]} for k, v in optional.items()}, ensure_ascii=False
        )
    return text + (BUILD if operation in BUILDERS else REVIEW if operation == "review_candidate" else "")


def fail(kind):
    if kind == "overloaded":
        raise recovery.Capacity("Model at capacity.")
    if kind in ("server_error", "closed"):
        raise recovery.ConnectionLost("The connection to the model was interrupted.")
    if kind == "format":
        raise ValueError("Model returned an invalid status")
    raise ValueError(FAILURES.get(kind, "The agent session could not complete its work."))


def execute(config, runtime, *, step, run, station, seconds, run_container=container):
    """Continue one conversation until it returns a result, reaches a limit or has to pause."""
    from .feature_execution import BUILDERS, operation_for

    provider = run.get("station_providers", {}).get(step["stage"], run["provider"])
    harness = harness_for(station, provider)
    work = Path(config["workdir"])
    resume = config.get("resume") or {}
    saved = resume.get("session") or {}
    if saved and saved["harness"] != harness:
        raise ValueError("The saved session belongs to another agent.")
    session, cumulative = saved.get("id"), saved.get("usage")
    state = work.parent / "agent-session.tar"
    operation = operation_for(run["flow"], step["stage"])
    # Other stations only return their answer. Leftovers of a test run must not fail a review.
    writable = operation in BUILDERS or (operation == "draft_plan" and "spec_path" in config["context"])
    system = prompt(config, runtime, harness, operation)
    images = {f"images/{name}": data for name, data in (config.get("review_images") or {}).items()}
    secrets = sessions.credentials(step, run) + browser_login.secret_values()
    transcript = Transcript(step, run, config["context"], saved.get("messages"), secrets, config.get("tool_timing"))
    transcript.save(force=True)
    cache = hashlib.sha256(str(run["project_id"]).encode()).hexdigest()[:24]
    # Leave time to copy files back and to store the visit.
    deadline = time.monotonic() + seconds - min(90, seconds / 5)

    def measured(call):
        return usage.measure(
            core.DATA / "jobs" / step["id"] / "usage", provider, run.get("pricing", usage.CATALOG), call,
            record=lambda entry: spending.record(run, entry),
        )

    def hold():
        """Save what a later visit needs. A limit can be reached before the agent has a session."""
        config["resume"] = {
            "before": config["context"].get("before", []), "harness_events": runtime.events.copy(),
            "session": dict(id=session, harness=harness, usage=cumulative, messages=transcript.messages),
        }

    while True:
        try:
            budgets.check(run)
        except budgets.Pause:
            hold()
            raise
        access, usable = login(provider, lambda: renew(provider, measured))
        until = min(deadline, time.monotonic() + usable)
        ledger = Ledger(step, run, provider, cumulative)
        reason, checked = None, time.monotonic()

        def on_event(event):
            nonlocal session
            if event["type"] == "session" and isinstance(event.get("id"), str):
                session = event["id"]
            ledger.event(event)
            transcript.event(event)

        def should_stop():
            nonlocal reason, checked
            now = time.monotonic()
            transcript.save()
            ledger.save()
            if now >= until:
                reason = "time" if until == deadline else "login"
            elif now - checked > 3:
                checked = now
                if run.get("budgets") and budgets.blocked(run):
                    reason = "budget"
            return reason is not None

        request = {
            "harness": harness, "model": provider["model"], "effort": provider.get("effort"), "resume": session,
            "prompt": CONTINUE if session else json.dumps(config["context"], ensure_ascii=False),
        }
        files = {
            "request.json": json.dumps(request).encode(), "login.json": json.dumps(access).encode(),
            "system.txt": system.encode(), **images,
            **config.get("session_files", {}),
        }
        try:
            final = run_container(files, work, state, station.get("runner") or {}, cache, on_event, should_stop, writable)
        except Exception:
            ledger.close("provider")
            raise
        finally:
            transcript.save(force=True)
        ledger.close(final["kind"] if final["type"] == "error" else None)
        cumulative = ledger.thread or cumulative
        if final["type"] == "result":
            from .worker import agent_result

            return agent_result(final["result"])
        if final["type"] == "error":
            fail(final["kind"])
        if reason == "budget":
            hold()
            raise budgets.Pause()
        if reason != "login":
            return {
                "status": "failed", "error_kind": "timeout",
                "summary": "The time limit of this station has been reached. The worker is saving the allowed changes.",
            }

