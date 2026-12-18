"""Real CLI, installed Windmill scripts and the UI's scoped access, without an account."""

import base64
import os
import time
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from engine_check import call


def status(attempt_id, expected):
    for _ in range(40):
        result = call("browser_login_status", attempt_id=attempt_id)
        if result["status"] == expected:
            return result
        time.sleep(0.5)
    raise AssertionError(f"Expected {expected}, got {result['status']}")


def main():
    os.environ.update(
        WM_BASE_URL="http://windmill:8000",
        WM_WORKSPACE="gate-test",
        WM_TOKEN=Path("/factory-data/native-ui-token").read_text().strip(),
    )
    # GIVEN a clean worker, WHEN starting the CLI, THEN only Anthropic can host the login.
    attempt = call("start_browser_login", value={"provider": "claude"})["id"]
    ready = status(attempt, "waiting")
    assert ready["authorization_url"].startswith("https://claude.com/cai/oauth/authorize?")
    duplicate = call("start_browser_login", value={"provider": "claude"}, allow_error=True)
    assert duplicate["error"]["status"] == 400
    key = serialization.load_der_public_key(base64.b64decode(ready["public_key"]))
    encrypted = key.encrypt(
        b"invalid\ninput",
        padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None),
    )
    # WHEN terminal input contains a newline, THEN it is rejected and cannot be replayed.
    payload = {
        "provider": "claude",
        "terminal_input": {"attempt_id": attempt, "ciphertext": base64.b64encode(encrypted).decode()},
    }
    call("start_browser_login", value=payload)
    failed = status(attempt, "failed")
    assert "ciphertext" not in failed and "authorization_url" not in failed
    replay = call("start_browser_login", value=payload, allow_error=True)
    assert replay["error"]["status"] == 400
    other = call("start_browser_login", value={"provider": "claude"})["id"]
    status(other, "waiting")
    call("cancel_browser_login", attempt_id=other)
    status(other, "cancelled")
    print("PASS Claude Code login, exclusive attempt, invalid input, replay and cancellation")


if __name__ == "__main__":
    main()
