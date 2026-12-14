"""Use real Git and native action entry points with local Windmill and model boundaries."""

import json
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

from windmill_factory import actions, core, entry, execution
from test_verification_evidence import Boundaries, local_workspace, project_at, run_checks


class LinkedBoundaries(Boundaries):
    def do_POST(self):
        if "/jobs/run/f/" in self.path:
            path = urlsplit(self.path)
            job_id = parse_qs(path.query)["job_id"][0]
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            run = self.server.records[f"f/factory/state_runs_{body['run_id']}"]
            if run.get("run_inputs"):
                self.server.integration_requests.append(body["run_id"])
                if self.server.fail_integration:
                    return self.reply({"error": "Synthetic Windmill rejection"}, 503)
            return self.reply(job_id)
        return super().do_POST()


def action(name, factory_id, *, value=None):
    args = {"factory_id": factory_id}
    if value is not None:
        args["value"] = value
    return entry.call(name, args)


def enable(factory_id, *, automatic=False):
    current = action("read_linked_line", factory_id)["data"]
    return action(
        "edit_linked_line",
        factory_id,
        value={"revision": current["revision"], "enabled": True, "automatic": automatic},
    )["data"]


def project_with_provider(tmp_path, server, url):
    server.integration_requests = []
    server.fail_integration = False
    core.put("settings", "provider", {"base_url": url + "/v1", "name": "Local model", "model": "fixture"})
    return project_at(tmp_path / "source")


def completed(project, env, server, name):
    return run_checks(
        core.start_run(project["id"], name, project["factory_id"]),
        name,
        server,
        env,
    )["run"]


def replay_completion(run, env):
    transition = run["transitions"][-1]
    env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
    env.setenv("WM_JOB_ID", transition["job_id"])
    assert execution.checkpoint(run["id"], "advance", transition["source"]) == transition


def test_linked_selection_is_scoped_verified_and_idempotent(tmp_path):
    with local_workspace(tmp_path, LinkedBoundaries) as (env, server, url):
        project = project_with_provider(tmp_path, server, url)
        factory_id = project["factory_id"]
        first = completed(project, env, server, "first")
        second = completed(project, env, server, "second")
        unfinished = core.start_run(project["id"], "Unfinished", factory_id)
        foreign_factory = entry.call(
            "create_factory", {"value": {"name": "Separate factory", "project_id": project["id"]}}
        )["data"]["id"]
        foreign = completed(project | {"factory_id": foreign_factory}, env, server, "foreign")
        run_ids = [first["id"], second["id"]]

        # GIVEN checked Git results WHEN the feature is disabled THEN the owner cannot start a linked line.
        original = action("read_linked_line", factory_id)["data"]
        assert original["enabled"] is False
        assert action("start_linked_line", factory_id, value={"run_ids": run_ids})["error"]["status"] == 409
        saved = enable(factory_id)
        assert saved["input"] == "run_results" and saved["trigger"] == "manual"
        assert {candidate["run_id"]: candidate["sha"] for candidate in saved["eligible"]} == {
            run["id"]: run["delivery"]["sha"] for run in (first, second)
        }
        stale = action(
            "edit_linked_line",
            factory_id,
            value={"revision": original["revision"], "enabled": True, "automatic": True},
        )
        assert stale["error"]["status"] == 409
        for invalid, status in (
            ([first["id"]], 400),
            ([first["id"], second["id"], foreign["id"]], 400),
            ([first["id"], first["id"]], 400),
            ([first["id"], unfinished["id"]], 409),
            ([first["id"], foreign["id"]], 409),
        ):
            error = action("start_linked_line", factory_id, value={"run_ids": invalid})
            assert error["error"]["status"] == status

        # A run branch at the internal evidence commit fails even with a passing delivery record.
        repo = core.mirror(project)
        ref = "refs/heads/" + second["branch"]
        core.git(repo, "update-ref", ref, second["sha"])
        mismatched = action("start_linked_line", factory_id, value={"run_ids": run_ids})
        assert mismatched["error"]["status"] == 409
        core.git(repo, "update-ref", ref, second["delivery"]["sha"])

        # WHEN the same verified set is selected concurrently THEN one job receives the exact delivery SHAs.
        def start(ids):
            return action("start_linked_line", factory_id, value={"run_ids": ids})["data"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            launches = list(pool.map(start, [run_ids, run_ids[::-1]]))
        combined = launches[0]
        assert combined["id"] == launches[1]["id"]
        assert server.integration_requests == [combined["id"]]
        assert combined["configuration"]["flow"]["input_type"] == "run_results"
        assert {item["run_id"]: (item["sha"], item["base_sha"]) for item in combined["run_inputs"]} == {
            run["id"]: (run["delivery"]["sha"], run["base_sha"]) for run in (first, second)
        }
        for item in combined["run_inputs"]:
            assert core.git(repo, "show", f"{item['sha']}:case.txt") in {"first", "second"}
            assert not core.git(repo, "ls-tree", item["sha"], "--", ".factory")

        # A stopped attempt with an earlier approval can be retried only with a fresh plan.
        prior = core.get("runs", combined["id"])
        prior.update(state="stopped", stopped=True, approved_sha=prior["base_sha"], approval_digest="old")
        core.put("runs", prior["id"], prior)
        retried = core.retry_run(prior["id"])
        assert retried["parent_run_id"] == prior["id"]
        assert retried["run_inputs"] == prior["run_inputs"]
        assert retried["spec_path"] != prior["spec_path"]
        assert retried["stage"] == retried["configuration"]["flow"]["start"]
        assert retried["approved_sha"] is None
        assert not retried.get("resume_implementation") and not retried.get("resume_verify")


def test_automatic_link_batches_completion_events_once_and_records_start_failure(tmp_path):
    with local_workspace(tmp_path, LinkedBoundaries) as (env, server, url):
        project = project_with_provider(tmp_path, server, url)
        factory_id = project["factory_id"]

        def overview():
            return next(f for f in actions.state()["factories"] if f["id"] == factory_id)

        assert overview()["integration_line"] is None
        previous = completed(project, env, server, "previous")

        # GIVEN an opt-in completion link WHEN earlier and duplicated events arrive THEN only new results count.
        assert enable(factory_id, automatic=True)["trigger"] == "production_line.completed"
        graph = overview()["integration_line"]
        assert graph["line_label"] == "Integrationslinie"
        assert graph["stations"]["merge_candidates"]["requires_approval"]
        replay_completion(previous, env)
        first = completed(project, env, server, "first")
        replay_completion(first, env)
        assert action("read_linked_line", factory_id)["data"]["pending_count"] == 1
        assert server.integration_requests == []
        second = completed(project, env, server, "second")
        replay_completion(second, env)
        launched = action("read_linked_line", factory_id)["data"]
        assert launched["pending_count"] == 0 and launched["error"] is None
        assert server.integration_requests == [launched["last_run_id"]]
        queued = entry.call("run", {"run_id": launched["last_run_id"]})["data"]["run"]
        assert [item["run_id"] for item in queued["run_inputs"]] == [first["id"], second["id"]]

        # WHEN Windmill refuses the next automatic launch THEN the source succeeds and the failure is visible.
        third = completed(project, env, server, "third")
        server.fail_integration = True
        fourth = completed(project, env, server, "fourth")
        replay_completion(third, env)
        replay_completion(fourth, env)
        failed = action("read_linked_line", factory_id)["data"]
        assert fourth["state"] == "completed" and failed["pending_count"] == 0
        assert failed["error"] and failed["last_run_id"] == server.integration_requests[-1]
        assert len(server.integration_requests) == 2
        stopped = entry.call("run", {"run_id": failed["last_run_id"]})["data"]["run"]
        assert stopped["state"] == "stopped"


def test_historical_delivery_requires_its_exact_candidate_ref(tmp_path):
    with local_workspace(tmp_path, LinkedBoundaries) as (env, server, url):
        project = project_with_provider(tmp_path, server, url)
        completed_run = completed(project, env, server, "historical")
        run = core.get("runs", completed_run["id"])
        run["flow"].pop("engine")
        core.put("runs", run["id"], run)
        step = next(visit for visit in core.run_steps(run["id"]) if visit["stage"] == "verify")
        for check in step["result"]["checks"]:
            for key in ("outcome", "revision", "report_status", "report_path"):
                check.pop(key, None)
        core.put("steps", step["id"], step)
        repo = core.mirror(project)
        ref = f"refs/heads/candidates/{step['id']}"
        sha = run["delivery"]["sha"]
        core.git(repo, "update-ref", "-d", ref + "-" + sha)
        core.git(repo, "update-ref", ref, sha)

        # GIVEN a historical delivery recorded at the old ref WHEN it resolves exactly THEN it is still eligible.
        eligible = action("read_linked_line", project["factory_id"])["data"]["eligible"]
        assert [(item["run_id"], item["sha"]) for item in eligible] == [(run["id"], sha)]
        core.git(repo, "update-ref", ref, run["base_sha"])
        assert action("read_linked_line", project["factory_id"])["data"]["eligible"] == []
