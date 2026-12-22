"""Real HTTP, Git, RSA JWT and Hub UI proxy with synthetic upstream services."""

import contextlib
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from windmill_factory import core

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/native"))
from credential_fixture import fixture  # noqa: E402


@contextlib.contextmanager
def process(args, port, **env):
    with subprocess.Popen(
        args, cwd=ROOT, env={**os.environ, **env}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    ) as child:
        try:
            for _ in range(100):
                assert child.poll() is None
                with socket.socket() as sock:
                    if not sock.connect_ex(("127.0.0.1", port)):
                        break
                time.sleep(0.05)
            else:
                raise TimeoutError()
            yield
        finally:
            child.terminate()


def test_server_broker(tmp_path, monkeypatch):
    # GIVEN a signing key and a model key mounted exclusively into the broker
    monkeypatch.setenv("FACTORY_PRIVATE_CREDENTIALS", "1")
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    (tmp_path / "app.pem").write_bytes(
        private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    key = secrets.token_hex(32)
    (tmp_path / "model-key").write_text(key)
    (tmp_path / "policy.json").write_text(
        json.dumps(dict(client_id="fixture-app", model="fixture", repositories={"example/search": 42}))
    )
    server = fixture(tmp_path, public, hashlib.sha256(("Bearer " + key).encode()).hexdigest())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with process(
            [sys.executable, "scripts/credential-broker.py"],
            9460,
            CREDENTIAL_DIRECTORY=str(tmp_path),
            SYNTHETIC_UPSTREAM=f"http://127.0.0.1:{server.server_port}",
        ):
            # WHEN Git and chat use the same local server contract
            source = "https://github.com/example/search.git"
            env = core.git_auth_env(dict(source=source))
            assert "FACTORY_GIT_TOKEN" not in env
            mirror = tmp_path / "mirror"
            subprocess.run(["git", "clone", "--bare", source, str(mirror)], env=env, check=True)
            assert (mirror / "HEAD").exists()
            assert key not in (mirror / "config").read_text()
            provider = dict(
                protocol="openai", base_url="http://127.0.0.1:9460/v1", model="fixture", api_key=""
            )
            body = {"messages": [{"role": "user", "content": "hello"}]}
            assert core.model_request(body, provider)["choices"][0]["message"]["content"] == "OK"
            assert server.events.count("scoped") == server.events.count("git") >= 2
            assert server.events.count("model") == 1
            # THEN a different repo, write operation or model never reaches either upstream
            before = server.events.copy()
            with httpx.Client(base_url="http://127.0.0.1:9460", trust_env=False) as client:
                assert (
                    client.get("/git/example/other.git/info/refs?service=git-upload-pack").status_code == 403
                )
                assert client.post("/git/example/search.git/git-receive-pack").status_code == 403
                assert client.post("/v1/chat/completions", json={"model": "other"}).status_code == 403
                assert before == server.events
                server.grant = "write"
                assert (
                    client.get("/git/example/search.git/info/refs?service=git-upload-pack").status_code == 403
                )
                assert server.events == before + ["scoped"]
            with pytest.raises(ValueError):
                core.model_request(body, {**provider, "api_key": "do-not-use"})
            with pytest.raises(ValueError):
                core.git_auth_env(dict(source=source, git_token="do-not-use"))
    finally:
        server.shutdown()
        server.server_close()


def test_private_ui_refuses_secrets_before_queue(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with process(
        ["node", "scripts/serve-ui.mjs"],
        port,
        PORT=str(port),
        FACTORY_PRIVATE_CREDENTIALS="1",
        WM_BASE_URL="http://127.0.0.1:1",
        WM_WORKSPACE="factory",
        WM_BASE_PATH="",
        HOST="127.0.0.1",
    ):
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}/api/w/factory/jobs/run/p/f/factory/",
            headers={"Authorization": "Bearer fixture"},
            trust_env=False,
        ) as client:
            for operation, value in (
                ("connect_provider", {"api_key": "fake"}),
                ("project", {"git_token": "fake"}),
                ("project", {"source": "https://fake@example.invalid/repo"}),
                ("state", {"nested": [{"token": "fake"}]}),
            ):
                assert (
                    client.post(operation, json={"payload": json.dumps({"value": value})}).status_code == 403
                )
            assert client.post("state", json={"payload": "{}"}).status_code == 502


def test_device_owner_and_cleanup(tmp_path):
    # GIVEN a real private Hub and sign-in service with a synthetic Codex executable.
    with socket.socket() as a, socket.socket() as b:
        a.bind(("127.0.0.1", 0))
        b.bind(("127.0.0.1", 0))
        port, device = a.getsockname()[1], b.getsockname()[1]
    binary = tmp_path / "bin" / "codex"
    binary.parent.mkdir()
    binary.write_text("""#!/usr/bin/env python3
import json, sys, os
from pathlib import Path
for line in sys.stdin:
    call = json.loads(line)
    if 'id' not in call:
        continue
    method = call['method']
    result = {}
    if method == 'account/login/start':
        assert call['params'] == {'type':'chatgptDeviceCode'}
        result = dict(loginId='fixture', verificationUrl='https://auth.openai.com/codex/device',
                      userCode='FAKE-1234')
    if method == 'account/read':
        result = dict(account=dict(type='chatgpt', email='private@example.invalid'))
    print(json.dumps(dict(id=call['id'], result=result)),flush=True)
    if method == 'account/login/start':
        import time
        time.sleep(0.3)
        Path(os.environ['CODEX_HOME'],'auth.json').write_text('fake-secret')
        print(json.dumps(dict(method='account/login/completed',params=dict(loginId='fixture',success=True))),flush=True)
""")
    binary.chmod(0o700)
    key = secrets.token_hex(32)
    keyfile = tmp_path / "key"
    keyfile.write_text(key)
    config = tmp_path / "server.json"
    config.write_text(
        json.dumps(
            dict(owner=hashlib.sha256(b"owner").hexdigest(), key=key, endpoint=f"http://127.0.0.1:{device}")
        )
    )
    origin = f"http://127.0.0.1:{port}"
    with (
        process(
            [sys.executable, "scripts/device-session.py"],
            device,
            FACTORY_DATA=str(tmp_path),
            DEVICE_KEY_FILE=str(keyfile),
            DEVICE_PORT=str(device),
            PYTHONPATH=str(ROOT),
            PATH=str(binary.parent) + os.pathsep + os.environ["PATH"],
        ),
        process(
            ["node", "scripts/serve-ui.mjs"],
            port,
            PORT=str(port),
            FACTORY_PRIVATE_CREDENTIALS="1",
            FACTORY_DEVICE_FILE=str(config),
            HOST="127.0.0.1",
        ),
        httpx.Client(
            base_url=origin + "/private/device/",
            trust_env=False,
            headers={"Authorization": "Bearer owner", "Origin": origin, "Sec-Fetch-Site": "same-origin"},
        ) as client,
    ):
        # WHEN the browser starts a session THEN only the configured owner can read the code.
        assert client.post("start", headers={"Origin": "https://example.invalid"}).status_code == 403
        assert client.post("start", headers={"Authorization": "Bearer fake"}).status_code == 403
        assert client.post("start?x").status_code == 404
        assert client.post("start").json() == {"status": "waiting", "code": "FAKE-1234"}
        assert client.post("status", headers={"Authorization": "Bearer fake"}).status_code == 403
        for _ in range(30):
            response = client.post("status")
            if response.json()["status"] == "verified":
                break
            time.sleep(0.1)
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {"status": "verified"}
        assert list(tmp_path.glob("codex/*/auth.json"))
        # WHEN disconnected THEN the session directory and credentials are gone.
        assert client.post("disconnect").json() == {"status": "idle"}
        assert not list(tmp_path.glob("codex/*"))
