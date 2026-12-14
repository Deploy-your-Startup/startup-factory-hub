"""One short-lived Windmill script process; result.json is the Windmill job result."""

import hashlib
import inspect
import json
import signal
import sys
import typing
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from windmill_factory import core, execution, worker
from windmill_factory.errors import ActionError


EXECUTION = {
    name: getattr(execution, name)
    for name in ("execute_stage", "checkpoint", "prepare_gate", "consume_gate", "fail_run")
}


def call(operation, payload):
    from windmill_factory import actions, factory_config

    functions = {item["action"] for item in json.loads((core.ROOT / "windmill/actions.json").read_text())}
    if operation == "scheduled_start":
        from windmill_factory.schedules import dispatch

        return dispatch(**payload)
    if operation in EXECUTION:
        return EXECUTION[operation](**payload)
    if operation == "device_login_wait":
        from windmill_factory import device_login

        return device_login.wait(**payload)
    if operation not in functions:
        raise ValueError("Unbekannte Windmill-Funktion.")
    if operation == "state":
        payload = payload.copy()
        known_revision = payload.pop("state_revision", None)
    function = getattr(actions, operation)
    hints = typing.get_type_hints(function)
    signature = inspect.signature(function)
    try:
        bound = signature.bind(**payload)
        bound.apply_defaults()
        kwargs = {
            key: TypeAdapter(hints[key]).validate_python(value) if key in hints else value
            for key, value in bound.arguments.items()
        }
        data = function(**kwargs)
        if operation == "state":
            # Windmill persists each job result. Compare the freshly authorized
            # public snapshot before handing the result to Windmill.
            snapshot = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            revision = hashlib.sha256(snapshot.encode()).hexdigest()
            if known_revision == revision:
                return {"state_unchanged": revision}
            return {"data": data, "state_revision": revision}
        return {"data": data}
    except (
        ActionError,
        factory_config.Conflict,
        ValidationError,
        ValueError,
        RuntimeError,
        TypeError,
    ) as error:
        code = getattr(error, "status_code", 409 if isinstance(error, factory_config.Conflict) else 400)
        return {"error": {"status": code, "detail": str(error)}}


def main():
    result_path = Path.cwd() / "result.json"
    operation = sys.argv[1]
    payload = json.loads(sys.argv[2] or "{}")
    core.init()

    def terminate(signum, frame):
        worker.clean_children()
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, terminate)
    signal.signal(signal.SIGINT, terminate)
    try:
        try:
            result = call(operation, payload)
        except Exception as error:
            if operation != "execute_stage":
                raise
            # Keep raw command errors and provider payloads out of native tracebacks.
            code = execution.failure_code(error)
            raise RuntimeError(execution.FAILURES[code][0]) from None
        result_path.write_text(json.dumps(result, ensure_ascii=False))
    finally:
        worker.clean_children()


if __name__ == "__main__":
    main()
