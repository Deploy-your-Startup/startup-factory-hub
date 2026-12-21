"""Run in the disposable gate workspace. Recreate the work container between invocations."""

import json
import os
import socket
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import yaml
from engine_check import SearchModel, call, connect, make_repo, until
from windmill_factory import core, factory_config

DATA = Path("/factory-data")
STATE = DATA / "planning-gate.json"
PORT = 18273


class Plans(SearchModel):
    def answer(self, messages):
        if messages[0]["role"] != "system":
            return super().answer(messages)
        ctx = json.loads(messages[1]["content"])
        stage = ctx["station"]
        result = {"status": "pass", "summary": "Ready"}
        if stage == "specify":
            self.server.drafts += 1
            old = self.server.drafts == 1
            result["documents"] = {"brief.txt": "First" if old else "Final\n",
                                   "cases/search/nested.md": "Old" if old else "Zero matches\n"}
            if old:
                result["documents"]["cases/stale.txt"] = "Discard this"
        elif stage == "plan_review":
            if ctx["plan_revision"] == 1:
                result.update(status="revise", blockers=["Specify zero matches."])
            else:
                assert ctx["inputs"]["specify.examples"]["files"] == ["cases/search/nested.md"]
                self.server.reviewed = ctx["inputs"]["specify.examples"]["revision"]
        elif stage == "implement":
            expected = json.loads(STATE.read_text())
            ticket, examples = (ctx["inputs"]["specify." + key] for key in ("ticket", "examples"))
            assert ticket["revision"] == examples["revision"] == expected["revision"]
            if messages[-1]["role"] == "tool":
                assert "verified-plan-bytes" in messages[-1]["content"]
                self.server.verified = True
            else:
                cmd = (f"printf 'Final\\n' | cmp - '{ticket['path']}' && "
                       f"printf 'Zero matches\\n' | cmp - '{examples['path']}/search/nested.md' && "
                       f"test ! -e '{examples['path']}/stale.txt' && echo verified-plan-bytes && "
                       "printf 'def search(query):\\n    matches = [e for e in (\"Apple\", \"Pear\") if query.lower() in e.lower()]\\n"
                       "    return matches, \"\" if matches else \"No matches\"\\n' > search.py")
                return self.respond({"role": "assistant", "content": None, "tool_calls": [
                    {"id": "read-plan", "type": "function", "function": {
                        "name": "shell", "arguments": json.dumps({"command": cmd})}}]}, False, False)
        else:
            assert not any(key.startswith("specify.") for key in ctx["inputs"])
            return super().answer(messages)
        return self.respond({"role": "assistant", "content": json.dumps(result)}, False, False)


def main():
    os.environ.update(WM_BASE_URL="http://windmill:8000", WM_WORKSPACE="gate-test",
                      WM_TOKEN=(DATA / "native-admin-token").read_text().strip())
    handler = SearchModel if sys.argv[1] == "direct" else Plans
    with ThreadingHTTPServer(("127.0.0.1", PORT), handler) as model:
        model.drafts, model.calls = 0, []
        threading.Thread(target=model.serve_forever, daemon=True).start()
        if sys.argv[1] == "direct":
            call("connect_provider", value=dict(name="Direct fixture", protocol="openai", model="fixture",
                                                base_url=f"http://127.0.0.1:{PORT}/v1", api_key="synthetic"))
            folder = Path(tempfile.mkdtemp(dir=DATA))
            repo = make_repo(folder, "search")
            (repo / "factory.yaml").write_text("""version: 1
workflows:
  feature:
    start: scope
    publish: {mode: local, automatic: false, draft: true, target: main}
    stations:
      scope:
        uses: approval
        on: {approve: implement, reject: stop}
      implement:
        uses: edit
        on: {pass: examples, failed: stop}
      examples:
        uses: verify
        checks: [checks.empty_state]
        on: {pass: regression, failed: implement}
      regression:
        uses: verify
        checks: [checks.test]
        on: {pass: design, failed: implement}
      design:
        uses: review
        on: {pass: copy, revise: implement, failed: stop}
      copy:
        uses: review
        on: {pass: accessibility, revise: implement, failed: stop}
      accessibility:
        uses: review
        on: {pass: signoff, revise: implement, failed: stop}
      signoff:
        uses: approval
        on: {approve: ship, reject: stop}
      ship:
        uses: deliver
        on: {pass: complete, failed: stop}
""")
            core.git(repo, "commit", "-am", "Compose the project operations")
            factory = connect(repo, folder.name)
            run = call("new_run", value={"factory_id": factory, "task": "Show empty results with rework"})
            for name in ("scope", "signoff"):
                pending = until(run["id"], {"awaiting_approval"}, cursor=name)
                assert pending["gate_kind"] == "decision"
                call("decision", run_id=run["id"], value={"action": "approve", "digest": pending["gate_digest"]})
            final = until(run["id"], {"completed", "stopped"})
            assert final["state"] == "completed", final.get("error")
            assert [edge["source"] for edge in final["transitions"]] == [
                "scope", "implement", "examples", "implement", "examples", "regression",
                "design", "copy", "accessibility", "signoff", "ship"]
            assert final["delivery"]["sha"] and not final["approved_sha"] and not final.get("plan_snapshot")
            print("PASS independent decisions, rebuild, two verification suites, three reviews and local delivery")
        elif sys.argv[1] == "prepare":
            call("connect_provider", value=dict(name="Planning fixture", protocol="openai", model="fixture",
                                                base_url=f"http://127.0.0.1:{PORT}/v1", api_key="synthetic"))
            folder = Path(tempfile.mkdtemp(dir=DATA))
            repo = make_repo(folder, "search")
            doc = factory_config.parse((repo / "factory.yaml").read_text())
            nodes = doc["workflows"]["feature"]["stations"]
            nodes["specify"]["outputs"] = {"ticket": {"type": "file", "path": "brief.txt"},
                                             "examples": {"type": "directory", "path": "cases"}}
            for stage in ("plan_review", "approval", "implement"):
                nodes[stage]["inputs"] = ["specify.ticket", "specify.examples"]
            (repo / "factory.yaml").write_text(yaml.safe_dump(doc))
            core.git(repo, "commit", "-am", "Bind planning inputs")
            factory = connect(repo, folder.name)
            run = call("new_run", value={"factory_id": factory, "task": "Show empty results"})
            pending = until(run["id"], {"awaiting_approval", "stopped"})
            assert pending["state"] == "awaiting_approval", pending.get("error")
            assert model.drafts == pending["revision"] == 2
            assert model.reviewed == pending["plan_snapshot"]["revision"]
            STATE.write_text(json.dumps(dict(id=run["id"], revision=model.reviewed, host=socket.gethostname(),
                                             digest=pending["approval_digest"])))
        else:
            previous = json.loads(STATE.read_text())
            assert previous["host"] != socket.gethostname()
            call("decision", run_id=previous["id"], value={"action": "approve", "digest": previous["digest"]})
            final = until(previous["id"], {"completed", "stopped"})
            assert final["state"] == "completed", final.get("error")
            assert model.verified
            print("PASS distinct workers, revised file and nested directory, approval, checks, review, local delivery")


if __name__ == "__main__":
    main()
