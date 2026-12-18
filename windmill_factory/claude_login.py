"""A Windmill job owns the unmodified CLI and the one-use key for its terminal input."""

import base64
import os
import re
import select
import subprocess
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from windmill_factory import browser_login, claude_client, core


def submit(attempt_id, ciphertext):
    with core.LOCK:
        attempt = browser_login.require(attempt_id)
        if attempt.get("provider") != "claude" or attempt["status"] != "waiting":
            raise ValueError("Claude Code is not waiting for a code.")
        attempt.update(status="verifying", ciphertext=ciphertext)
        core.put("logins", attempt_id, attempt)
    return {"status": "verifying"}


def sign_in_url(stream):
    output = b""
    deadline = time.monotonic() + 30
    while len(output) < 16384 and select.select([stream], [], [], max(0, deadline - time.monotonic()))[0]:
        chunk = os.read(stream.fileno(), 4096)
        if not chunk:
            break
        output += chunk
        match = re.search(rb"(https://\S+)\s", output)
        if match:
            url = match[1].decode("ascii")
            parsed = urlsplit(url)
            if (parsed.netloc, parsed.path) in {
                ("claude.com", "/cai/oauth/authorize"),
                ("claude.ai", "/oauth/authorize"),
            } and not parsed.fragment:
                return url
            break
    raise ValueError("Claude Code did not provide a valid sign-in link.")


def exchange(process, attempt):
    # Windmill persists script inputs. Only the waiting process can open this envelope.
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    url = sign_in_url(process.stdout)
    attempt_id = attempt["id"]
    with core.LOCK:
        current = browser_login.require(attempt_id)
        if current["status"] != "starting":
            return {"status": current["status"]}
        current.update(status="waiting", authorization_url=url, public_key=base64.b64encode(public).decode())
        core.put("logins", attempt_id, current)
    while process.poll() is None and time.time() < attempt["expires_at"]:
        time.sleep(1)
        with core.LOCK:
            current = browser_login.require(attempt_id)
            if current["status"] == "waiting":
                continue
            if current["status"] != "verifying":
                return {"status": current["status"]}
            encrypted = current.pop("ciphertext")
            current.pop("authorization_url", None)
            core.put("logins", attempt_id, current)
        code = key.decrypt(
            base64.b64decode(encrypted, validate=True),
            padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None),
        )
        if not re.fullmatch(rb"[!-~]{1,190}", code):
            raise ValueError
        process.communicate(code + b"\n", timeout=45)
        if process.returncode or not claude_client.account():
            break
        with core.LOCK:
            current.update(status="authorized")
            core.put("logins", attempt_id, current)
        return {"status": "authorized"}
    raise ValueError


def wait(attempt):
    try:
        with subprocess.Popen(
            ["claude", "auth", "login", "--claudeai"],
            env=claude_client.environment(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ) as process:
            try:
                return exchange(process, attempt)
            finally:
                if process.poll() is None:
                    process.kill()
    except Exception:
        raise ValueError("Claude Code sign-in failed. Start again and paste the complete code.") from None
