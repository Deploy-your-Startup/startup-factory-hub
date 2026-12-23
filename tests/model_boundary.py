"""Local external-model stand-in. The real app, Windmill, Git and containers remain in use."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


GREETING_SCENARIOS = {"Hello": "GREETING-PLAIN", "Hello!": "GREETING-EXCLAMATION"}
GREETING_FIX = "Add the exclamation mark in greeting.txt and use the same greeting in index.html."
GREETING_CHECK = f"SCENARIOS = {GREETING_SCENARIOS!r}\n" + """\
from pathlib import Path

greeting = Path('greeting.txt').read_text().strip()
assert Path('index.html').read_text().strip() == f'<h1>{greeting}</h1>'
scenario = SCENARIOS[greeting]
Path('junit.xml').write_text(
    '<testsuite><testcase name="greeting"><properties>'
    f'<property name="factory.scenario" value="{scenario}"/>'
    '</properties></testcase></testsuite>'
)
"""


def split_greeting(context, messages, model, authorization):
    """Use actual worker commands, checks and review feedback to determine each round."""
    stage = context["station"]
    alternate = stage in {"frontend", "second_review"}
    assert model == ("fixture-alternative" if alternate else "fixture")
    assert authorization == ("Bearer line-alternate" if alternate else "Bearer line-fixture")
    assert "PROOF_" + stage in messages[0]["content"]
    assert ("PRIVATE_UI_GUIDE" in messages[0]["content"]) == (stage == "frontend")
    if messages[-1]["role"] == "tool":
        assert json.loads(messages[-1]["content"])["exit_code"] == 0
    result = {"status": "pass", "summary": stage + " checked."}
    cmd = None
    if stage in {"implement", "frontend"}:
        repairing = "rework" in context or "source_status" in context["previous"]
        assert context["inputs"] == ({"repair.rules": "repair.md"} if repairing else {})
    if stage == "specify":
        if context["phase"] == "explore":
            assert "Create/update proposal.md" not in messages[0]["content"]
            return {"status": "pass", "summary": "Show greeting as a heading."}, None
        assert context["discussion"][-1]["answer"] == "Draft ticket"
        result["documents"] = {
            "proposal.md": "Show the backend greeting in an h1, with an exclamation mark.",
            "tasks.md": "Implement the greeting and page, then run python3 check.py.",
            "specs/feature/spec.md": (
                f"## {GREETING_SCENARIOS['Hello!']}\n"
                "GIVEN the backend greeting WHEN opening the page THEN show Hello!"
            ),
        }
    elif stage == "implement":
        if repairing:
            assert context["previous"]["source_status"] == "revise"
            assert context["previous"]["findings"] == [GREETING_FIX]
            assert context["previous"]["checks"] == []
        text = "Hello!" if repairing else "Hello"
        cmd = f"printf '{text}\\n' > greeting.txt"
    elif stage == "frontend":
        if repairing:
            assert context["rework"]["source_status"] == "revise"
            assert context["rework"]["findings"] == [GREETING_FIX]
            assert context["rework"]["checks"] == []
        cmd = """printf '<h1>%s</h1>\\n' "$(cat greeting.txt)" > index.html"""
    elif stage in {"review", "second_review"}:
        evidence = context["previous"]
        assert evidence["status"] == "pass"
        (proof,) = evidence["checks"]
        assert context["candidate_sha"] == evidence["delivery"]["sha"] == proof["revision"]
        assert proof["exit_code"] == 0 and proof["action"] == "checks.test"
        assert (proof["outcome"], proof["report_status"]) == ("passed", "passed")
        assert proof["report_path"] == "junit.xml"
        assert proof["report"] == {"tests": 1, "skipped": 0}
        assert not {"output", "command"} & proof.keys()
        (scenario,) = proof["scenario_ids"]
        assert scenario in GREETING_SCENARIOS.values()
        if stage == "second_review" and scenario == GREETING_SCENARIOS["Hello"]:
            result.update(status="revise", findings=[GREETING_FIX])
    else:
        raise AssertionError("Unexpected model station: " + stage)
    return result, cmd


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.headers.get("Authorization") == "Bearer bad-key":
            self.send_error(401)
            return
        url = urlsplit(self.path)
        if url.path == "/backend-api/codex/models":
            if not parse_qs(url.query).get("client_version") or self.headers.get("Authorization") not in {
                "Bearer discovery-test-secret",
                "Bearer browser-discovery-secret",
            }:
                self.send_error(400)
                return
            data = {
                "models": [
                    {"slug": "fixture", "visibility": "list"},
                    {"slug": "fixture-alternative", "visibility": "list"},
                    {"slug": "internal-review-model", "visibility": "hide"},
                ]
            }
        elif url.path == "/v1/models":
            data = {"data": [{"id": "fixture"}, {"id": "fixture-alternative"}]}
        else:
            self.send_error(404)
            return
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if payload.get("model") == "unavailable-model":
            self.send_error(404)
            return
        if self.headers.get("Authorization") == "Bearer bad-key":
            self.send_error(401)
            return
        responses = self.path.endswith("/responses")
        if responses:
            converted = []
            if payload.get("instructions") != "Follow the user request.":
                converted.append({"role": "system", "content": payload["instructions"]})
            for item in payload["input"]:
                if item.get("type") == "function_call_output":
                    converted.append(
                        {"role": "tool", "content": item["output"], "tool_call_id": item["call_id"]}
                    )
                elif item.get("type") != "function_call":
                    converted.append(item)
            payload["messages"] = converted
        anthropic = self.path.endswith("/messages")
        if anthropic:
            assert self.headers["anthropic-version"] == "2023-06-01"
            assert self.headers["x-api-key"] == "anthropic-test-key"
            converted = []
            if payload.get("system"):
                converted.append({"role": "system", "content": payload["system"]})
            for m in payload["messages"]:
                blocks = m["content"]
                if any(b["type"] == "tool_result" for b in blocks):
                    converted.extend(
                        {"role": "tool", "content": b["content"], "tool_call_id": b["tool_use_id"]}
                        for b in blocks
                        if b["type"] == "tool_result"
                    )
                else:
                    # Restore separate text blocks after Anthropic groups consecutive user turns.
                    converted.extend(
                        {"role": m["role"], "content": b["text"]} for b in blocks if b["type"] == "text"
                    )
            payload["messages"] = converted
        messages = payload["messages"]
        assert all(not ({"model", "provider_name"} & set(m)) for m in messages)
        if messages[0]["role"] == "user":
            answer = {"role": "assistant", "content": "OK"}
        else:
            context = json.loads(messages[1]["content"])
            if context.get("mode") == "factory_coach":
                import yaml

                if any(
                    "inspect evidence proof" in str(m.get("content", ""))
                    for m in messages
                    if m["role"] == "user"
                ):
                    results = [json.loads(m["content"]) for m in messages if m["role"] == "tool"]
                    for result in results:
                        assert "error" not in result, result
                    step = len(results)
                    theme = "deployment/keycloak-theme/fixture/theme.properties"
                    queries = [
                        {"action": "repository_refresh"},
                        {"action": "repository_list", "query": "keycloak"},
                        {"action": "repository_search", "query": "canonical-theme-marker"},
                        {"action": "repository_read", "path": theme},
                        {"action": "runs_list"},
                    ]
                    if step >= 5:
                        run_id = results[4]["items"][0]["id"]
                        queries.append({"action": "run_read", "run_id": run_id})
                    if step >= 6:
                        visit = next(s for s in results[5]["steps"] if s["stage"] == "specify")
                        queries += [
                            {"action": "step_read", "step_id": visit["id"], "section": "session"},
                            {"action": "step_read", "step_id": visit["id"], "section": "log"},
                            {"action": "repository_read", "path": theme, "run_id": run_id},
                            {
                                "action": "run_diff",
                                "run_id": run_id,
                                "path": results[5]["run"]["spec_path"] + "/proposal.md",
                            },
                        ]
                    if step < len(queries):
                        answer = {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "inspect-" + str(step),
                                    "type": "function",
                                    "function": {
                                        "name": "inspect_factory",
                                        "arguments": json.dumps(queries[step]),
                                    },
                                }
                            ],
                        }
                    else:
                        assert results[1]["items"][0]["path"] == theme
                        assert results[2]["matches"][0]["path"] == theme
                        assert "current-canonical-theme-marker" in "\n".join(results[3]["items"])
                        assert "historical-canonical-theme-marker" in "\n".join(results[8]["items"])
                        assert results[6]["data"]["items"]
                        assert "diff --git" in "\n".join(results[9]["items"])
                        assert "test-secret-never-return" not in json.dumps(results)
                        answer = {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "reply": "Checked repository and earlier run: " + theme,
                                    "configuration": None,
                                }
                            ),
                        }
                    self.respond(answer, responses, anthropic)
                    return
                question = messages[-1]["content"]
                if question == "Use Grill me once":
                    self.respond(
                        {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "reply": "Plan review with questions",
                                    "patch": {
                                        "stations": {
                                            "plan_review": {
                                                "skills": ["skills.grilling"],
                                                "before": ["scripts.proof"],
                                            }
                                        },
                                        "interface_additions": {
                                            "actions": {"scripts.proof": {"argv": ["printf", "hook-proof"]}}
                                        },
                                        "limits": {"rework": 2},
                                    },
                                }
                            ),
                        },
                        responses,
                        anthropic,
                    )
                    return
                factory = yaml.safe_load(context["current_factory_yaml"])
                meta = None
                if context.get("scope") == "factory":
                    assert context["factory"]["id"]
                    assert "available_projects" in context and "recent_orders" in context
                    factory["limits"]["rework"] = 2
                    factory["stations"]["plan_review"]["instructions"] = (
                        "Check the required write paths before implementation."
                    )
                    if "rename factory" in question:
                        meta = {"name": "Second factory renamed"}
                    if "continue after apply" in question:
                        factory["stations"]["specify"]["instructions"] = (
                            "Describe questions with context and two specific options."
                        )
                    if "unknown repo" in question:
                        meta = {"project_id": "missing-repository"}
                    if "select repository" in question:
                        meta = {"project_id": context["available_projects"][0]["id"]}
                else:
                    factory.setdefault("project_access", {})[context["project"]["id"]] = {
                        "write_paths": ["deployment/keycloak-theme/fixture/**"]
                    }
                if "resources proof" in question:
                    assert context["instance_runner_resources"]["memory_mb"] >= 256
                    factory = yaml.safe_load(context["current_factory_yaml"])
                    factory["resources"] = {"memory_mb": 512, "tmp_mb": 128}
                    factory["stations"]["verify"]["resources"] = {"memory_mb": 768, "tmp_mb": 256}
                if "invalid transition" in question:
                    factory["stations"]["approval"]["next"]["approve"] = "result"
                answer = {
                    "role": "assistant",
                    "content": json.dumps(
                        {
                            "reply": payload["model"]
                            if "report selected model" in question
                            else "The theme path needs a targeted write permission. The existing run stays unchanged.",
                            "factory": None if "advice only" in question else meta,
                            "configuration": None
                            if "advice only" in question or "metadata only" in question
                            else yaml.safe_dump(factory, sort_keys=False),
                        }
                    ),
                }
                self.respond(answer, responses, anthropic)
                return
            stage, task = context["station"], context["task"]
            if task == "Add a greeting" and stage == "review":
                assert payload["reasoning_effort"] == "medium"
            if task == "Add a greeting" and stage == "implement":
                assert payload["model"] == "fixture-next" and payload["reasoning_effort"] == "high"
            if "station models proof" in task:
                alternate = stage in ("specify", "implement")
                assert payload["model"] == ("fixture-alternative" if alternate else "fixture")
                assert self.headers["Authorization"] == (
                    "Bearer alternative-provider-key" if alternate else "Bearer test-secret-never-return"
                )

            if "configured instructions" in task and stage == "specify":
                assert "CONFIGURED_INSTRUCTION_PROOF" in messages[0]["content"]
            result = {"status": "pass", "summary": stage + " checked."}
            cmd = None
            if task == "rough greeting":
                answers = context["answers"]
                if not answers:
                    result.update(status="questions", questions=["Which greeting?", "Another question?"])
                elif context.get("phase") == "explore":
                    result["summary"] = "Hello" if len(answers) == 1 else "Hello on the home page"
                elif stage == "plan_review":
                    assert "Station skill skills.grilling" in messages[0]["content"]
                    assert context["before"][0]["output"] == "hook-proof"
                    if len(answers) == 3:
                        result.update(status="questions", questions=["With an exclamation mark?"])
                elif (
                    context["previous"].get("status") == "questions"
                    and len(answers) == 3
                    and not context["previous"].get("draft_offer")
                ):
                    result.update(status="questions", questions=["With an exclamation mark?"])
                else:
                    assert context["discussion"][0]["questions"][0]["question"] == "Which greeting?"
                    assert answers[:2] == ["Hello", "Only on the home page."]
                    result["documents"] = {
                        "proposal.md": "Hello on the home page",
                        "tasks.md": "Test the home page.",
                        "specs/feature/spec.md": "GIVEN a visitor WHEN opening home THEN show Hello",
                    }
            elif task == "split greeting proof":
                result, cmd = split_greeting(
                    context, messages, payload["model"], self.headers.get("Authorization")
                )
            elif stage == "specify":
                spec = context.get("spec_path")
                if "structured question" in task and context["answers"]:
                    assert context["discussion"][0]["answer"] == "Hello"
                    assert context["discussion"][0]["questions"][0]["question"] == "Which label?"
                    assert "context.discussion" in messages[0]["content"]
                if "question" in task and not context["feedback"]:
                    result = {
                        "status": "questions",
                        "summary": "Which label?",
                        "questions": [
                            {
                                "question": "Which label?",
                                "context": "The label appears as a greeting in the application.",
                                "options": ["Hello", "Hello"],
                            }
                        ]
                        if "structured" in task
                        else ["Which label?"],
                    }
                elif context.get("phase") == "explore" and task in {"structured question", "Review a greeting"}:
                    result["summary"] = "Use Hello as the label."
                elif 'return documents' in messages[0]["content"] or (spec and task == "Add a greeting"):
                    result["documents"] = {
                        "proposal.md": "Feature plan: add a greeting",
                        "tasks.md": "Implement greeting and run python3 test_app.py",
                        "specs/feature/spec.md": "GIVEN a visitor WHEN greeting THEN Hello",
                    }
                elif spec:
                    cmd = f"mkdir -p {spec}/specs/feature; printf 'Feature plan: add a greeting\\n' > {spec}/proposal.md; printf 'GIVEN a visitor WHEN greeting THEN Hello\\n' > {spec}/specs/feature/spec.md; printf 'Implement greeting and run python3 test_app.py\\n' > {spec}/tasks.md"
            elif stage == "plan_review" and task == "Review a greeting":
                if context["plan_revision"] == 1:
                    result.update(status="revise", blockers=["The greeting contradicts the request."],
                                  findings=["Check long names."])
                else:
                    assert context["plan_revision"] in {2, 3}
                    result.update(status="revise", blockers=[], findings=["Try another viewport."])
            elif stage == "implement":
                if task == "interrupted implementation" and getattr(self.server, "interrupt_build", False):
                    self.server.interrupt_build = False
                    self.send_error(503)
                    return
                broken = "rework" in task and not context["previous"].get("checks")
                if "limit" in task:
                    broken = True
                cmd = (
                    "printf 'def greeting():\\n    return \""
                    + ("broken" if broken else "Hello")
                    + "\"\\n' > app.py"
                )
                if task == "compatible greeting":
                    cmd += "; echo '# extra test' >> test_app.py"
                if task == "second greeting":
                    cmd += "; echo '# second' >> app.py"
                if context.get("run_inputs"):
                    assert len(context["run_inputs"]) == 2
                    cmd += "; echo '# second' >> app.py"
                if "theme grant" in task:
                    assert "deployment/keycloak-theme/fixture/**" in context["allowed_paths"]
                    assert "project-scoped grants" in messages[0]["content"]
                    cmd += "; mkdir -p deployment/keycloak-theme/fixture; echo styled > deployment/keycloak-theme/fixture/theme.css"
                if "theme ungranted" in task:
                    cmd += "; mkdir -p deployment/keycloak-theme/fixture; echo nope > deployment/keycloak-theme/fixture/theme.css"
                if "theme sibling" in task:
                    cmd += "; mkdir -p deployment/other; echo nope > deployment/other/forbidden"
                if "protected" in task:
                    cmd += "; mkdir -p .github; echo nope > .github/forbidden"
                if "slow" in task:
                    cmd = "sleep 30; " + cmd
            elif stage == "review" and task == "interrupted review":
                assert context["acceptance"] == "local"
                if "prior_verification" not in context:
                    result.update(status="failed", summary="Interrupted before review completed")
            if cmd and messages[-1]["role"] != "tool":
                answer = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "tool-1",
                            "type": "function",
                            "function": {"name": "shell", "arguments": json.dumps({"command": cmd})},
                        }
                    ],
                }
            else:
                answer = {"role": "assistant", "content": json.dumps(result)}
        self.respond(answer, responses, anthropic)

    def respond(self, answer, responses, anthropic):
        if anthropic:
            blocks = [{"type": "text", "text": answer["content"]}] if answer.get("content") else []
            blocks.extend(
                {
                    "type": "tool_use",
                    "id": c["id"],
                    "name": c["function"]["name"],
                    "input": json.loads(c["function"]["arguments"]),
                }
                for c in answer.get("tool_calls", [])
            )
            value = {
                "content": blocks,
                "role": "assistant",
                "stop_reason": "tool_use" if answer.get("tool_calls") else "end_turn",
            }
        else:
            value = {
                "choices": [{"message": answer}],
                "usage": {
                    "cost": 0.01082,
                    "prompt_tokens": 88,
                    "completion_tokens": 12,
                    "prompt_tokens_details": {"cached_tokens": 60},
                },
            }
        if responses:
            output = []
            if answer.get("content"):
                output.append(
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": answer["content"]}],
                    }
                )
            output.extend(
                {
                    "type": "function_call",
                    "call_id": c["id"],
                    "name": c["function"]["name"],
                    "arguments": c["function"]["arguments"],
                }
                for c in answer.get("tool_calls", [])
            )
            body = (
                "event: response.completed\ndata: "
                + json.dumps({"type": "response.completed", "response": {"output": output}})
                + "\n\n"
            ).encode()
        else:
            body = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream" if responses else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8868), Model).serve_forever()
