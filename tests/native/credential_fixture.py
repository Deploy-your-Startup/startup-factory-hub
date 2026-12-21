"""Offline upstream for the private pilot. No Internet traffic or personal credentials."""

import base64
import hashlib
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time

import httpx

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

import engine_check as engine


def decode(part):
    return base64.urlsafe_b64decode(part + b"=" * (-len(part) % 4))


class Fixture(engine.SearchModel):
    def send(self, code, data, kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def serve(self):
        try:
            auth = self.headers.get("Authorization", "")
            if self.path == "/chat/completions":
                assert hashlib.sha256(auth.encode()).hexdigest() == self.server.key_digest
                self.server.events.append("model")
                return super().do_POST()
            data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path == "/app/installations/42/access_tokens":
                assert auth.startswith("Bearer ")
                header, claims, signature = auth[7:].encode().split(b".")
                self.server.public.verify(
                    decode(signature), header + b"." + claims, padding.PKCS1v15(), hashes.SHA256()
                )
                assert json.loads(decode(header))["alg"] == "RS256"
                claims = json.loads(decode(claims))
                assert claims["iss"] == "fixture-app"
                assert claims["iat"] <= time.time() < claims["exp"] <= time.time() + 600
                assert json.loads(data) == {"repositories": ["search"], "permissions": {"contents": "read"}}
                token = "installation-fixture-" + secrets.token_hex(32)
                self.server.tokens.add(token)
                self.server.events.append("scoped")
                return self.send(
                    201,
                    json.dumps(
                        dict(
                            token=token,
                            repositories=[{"full_name": "example/search"}],
                            permissions={"contents": self.server.grant},
                        )
                    ).encode(),
                )
            assert self.path in (
                "/example/search.git/info/refs?service=git-upload-pack",
                "/example/search.git/git-upload-pack",
            )
            username, token = base64.b64decode(auth.removeprefix("Basic ")).decode().split(":")
            assert username == "x-access-token"
            self.server.tokens.remove(token)
            self.server.events.append("git")
            path, _, query = self.path.partition("?")
            out = subprocess.run(
                ["git", "http-backend"],
                input=data,
                capture_output=True,
                check=True,
                env=dict(
                    PATH=os.environ["PATH"],
                    GIT_HTTP_EXPORT_ALL="1",
                    GIT_PROJECT_ROOT=self.server.root,
                    REQUEST_METHOD=self.command,
                    PATH_INFO=path,
                    QUERY_STRING=query,
                    CONTENT_TYPE=self.headers.get("Content-Type", ""),
                    CONTENT_LENGTH=str(len(data)),
                ),
            ).stdout
            headers, body = out.split(b"\r\n\r\n", 1)
            kind = next(
                line.split(b": ", 1)[1] for line in headers.splitlines() if line.startswith(b"Content-Type:")
            )
            return self.send(200, body, kind.decode())
        except Exception:
            self.send_error(403)

    do_GET = do_POST = serve


def add_public_input(repo):
    from scripts import broker_reader

    with httpx.Client(base_url="http://127.0.0.1:9460", trust_env=False) as client:
        for i in range(30):
            try:
                response = client.get(broker_reader.ROUTE)
                if response.status_code == 200:
                    break
            except httpx.ConnectError:
                pass
            time.sleep(1)
        else:
            raise RuntimeError("Public input unavailable")
    raw = broker_reader.verified(response.content)
    rules = [line for line in raw.decode().splitlines() if line and not line.startswith("#")]
    if len(rules) != 99:
        raise ValueError("Unexpected rule count")
    (repo / "rules.txt").write_text(chr(10).join(rules) + chr(10))
    (repo / "source.txt").write_text(broker_reader.URL + chr(10) + broker_reader.DIGEST)
    (repo / "check_search.py").write_text(
        """import errno
import socket
from pathlib import Path
from search import search

assert len(Path("rules.txt").read_text().splitlines()) == 99
assert search("DIST/") == (["dist/", "sdist/"], "")
assert search("__pycache__") == (["__pycache__/"], "")
assert not Path("/run/reader").exists()
for family in (socket.AF_INET, socket.AF_INET6):
    for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
        try:
            socket.socket(family, kind)
        except OSError as exc:
            assert exc.errno in (errno.EPERM, errno.EACCES)
        else:
            raise AssertionError("Unexpected network access in project runner")
print("Checked 99 public rules and offline sockets")
"""
    )
    subprocess.run(["git", "add", "rules.txt", "source.txt"], cwd=repo, check=True)


def fixture(root, public, digest, port=0):
    root = Path(root)
    repo = engine.make_repo(root, "origin")
    public_input = os.environ.get("PUBLIC_INPUT") == "1"
    if public_input:
        add_public_input(repo)
    check = repo / "check_empty_state.py"
    check.write_text(
        """import os
from pathlib import Path

assert not any(Path(p).exists() for p in ("/run/credentials", "/fixture", "/admin",
                                          "/factory-data", "/var/run/secrets/kubernetes.io"))
assert not set(os.environ).intersection({"GITHUB_TOKEN", "FACTORY_GIT_TOKEN", "WM_TOKEN",
                                        "OPENAI_API_KEY", "DATABASE_URL", "KUBECONFIG"})
""" + check.read_text()
    )
    subprocess.run(["git", "commit", "-qam", "Check credential isolation"], cwd=repo, check=True)
    (root / "example").mkdir()
    subprocess.run(["git", "clone", "-q", "--bare", str(repo), str(root / "example/search.git")], check=True)
    server = ThreadingHTTPServer(("127.0.0.1", port), Fixture)
    server.public_input = public_input
    server.root = str(root)
    server.public = serialization.load_pem_public_key(public)
    server.key_digest = digest
    server.calls = []
    server.events = []
    server.tokens = set()
    server.grant = "read"
    return server


if __name__ == "__main__":
    os.environ.update(GIT_AUTHOR_DATE="2025-01-01T12:00:00Z", GIT_COMMITTER_DATE="2025-01-01T12:00:00Z")
    with tempfile.TemporaryDirectory() as work:
        fixture(
            work, Path("/fixture/app.pub").read_bytes(), Path("/fixture/digest").read_text().strip(), 9461
        ).serve_forever()
