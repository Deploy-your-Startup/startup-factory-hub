"""Loopback-only credential boundary. Run in its own container, never in a project job."""

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
import httpx

import broker_reader

REPO = r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9._-]{0,99}"
ROOT = Path(os.environ.get("CREDENTIAL_DIRECTORY", "/run/credentials"))
CONFIG = json.loads((ROOT / "policy.json").read_text())
MODEL_KEY = (ROOT / "model-key").read_text().strip()
SIGNER = serialization.load_pem_private_key((ROOT / "app.pem").read_bytes(), password=None)
if not isinstance(SIGNER, rsa.RSAPrivateKey) or SIGNER.key_size < 2048 or not MODEL_KEY:
    raise ValueError("Invalid credential configuration.")
FIXTURE = os.environ.get("SYNTHETIC_UPSTREAM")
if FIXTURE and not re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", FIXTURE):
    raise ValueError("Fixture services must be on loopback.")
MODEL = FIXTURE or CONFIG["model_url"].rstrip("/")
if not FIXTURE:
    target = urlsplit(MODEL)
    if (
        target.scheme != "https"
        or not target.hostname
        or target.username
        or target.password
        or target.query
        or target.fragment
    ):
        raise ValueError("A fixed HTTPS model endpoint is required.")


def b64(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=")


def assertion():
    now = int(time.time())
    header = b64(b'{"alg":"RS256","typ":"JWT"}')
    claims = b64(json.dumps({"iss": CONFIG["client_id"], "iat": now - 60, "exp": now + 480}).encode())
    data = header + b"." + claims
    return (data + b"." + b64(SIGNER.sign(data, padding.PKCS1v15(), hashes.SHA256()))).decode()


def installation_token(client, repo):
    installation = CONFIG["repositories"][repo]
    if type(installation) is not int or installation <= 0:
        raise ValueError()
    response = client.post(
        (FIXTURE or "https://api.github.com") + f"/app/installations/{installation}/access_tokens",
        headers={"Authorization": "Bearer " + assertion(), "Accept": "application/vnd.github+json"},
        json={"repositories": [repo.split("/")[1]], "permissions": {"contents": "read"}},
    )
    if response.status_code != 201:
        raise ValueError()
    result = response.json()
    permissions = result["permissions"]
    if (
        permissions.get("contents") != "read"
        or permissions.get("metadata", "read") != "read"
        or set(permissions) - {"contents", "metadata"}
        or [item["full_name"] for item in result["repositories"]] != [repo]
        or not result["token"]
    ):
        raise ValueError()
    return result["token"]


class Broker(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def upstream(self, client, body):
        if self.path == broker_reader.ROUTE and self.command == "GET" and not body:
            if not FIXTURE or os.environ.get("PUBLIC_INPUT") != "1":
                raise ValueError()
            token = Path("/run/reader/token").read_text().strip()
            if not re.fullmatch("[a-f0-9]{64}", token):
                raise ValueError()
            result = client.get("http://broker-reader:9462" + broker_reader.ROUTE,
                                headers={"Authorization": "Bearer " + token})
            if result.status_code != 200:
                raise ValueError()
            return "application/octet-stream", broker_reader.verified(result.content)
        if self.path == "/v1/chat/completions" and self.command == "POST":
            request = json.loads(body)
            if request["model"] != CONFIG["model"] or request.get("stream"):
                raise ValueError()
            response = client.post(
                MODEL + "/chat/completions", json=request, headers={"Authorization": "Bearer " + MODEL_KEY}
            )
            if response.status_code != 200:
                raise ValueError()
            data = json.dumps(response.json(), ensure_ascii=False).encode()
            if MODEL_KEY.encode() in data:
                raise ValueError()
            return "application/json", data

        suffix, content = {
            "GET": ("/info/refs?service=git-upload-pack", "advertisement"),
            "POST": ("/git-upload-pack", "result"),
        }[self.command]
        match = re.fullmatch(r"/git/(" + REPO + r")\.git" + re.escape(suffix), self.path)
        if not match or match[1] not in CONFIG["repositories"]:
            raise ValueError()
        token = installation_token(client, match[1])
        headers = {"Content-Type": "application/x-git-upload-pack-request"} if body else {}
        response = client.request(
            self.command,
            (FIXTURE or "https://github.com") + "/" + match[1] + ".git" + suffix,
            auth=("x-access-token", token),
            headers=headers,
            content=body,
        )
        expected = "application/x-git-upload-pack-" + content
        if response.status_code != 200 or response.headers.get("content-type") != expected:
            raise ValueError()
        if (
            token.encode() in response.content
            or base64.b64encode(("x-access-token:" + token).encode()) in response.content
        ):
            raise ValueError()
        return expected, response.content

    def handle_read(self):
        try:
            size = int(self.headers.get("Content-Length", 0))
            if self.headers.get("Transfer-Encoding") or not 0 <= size <= 8 * 1024 * 1024:
                raise ValueError()
            with httpx.Client(timeout=120, trust_env=False, follow_redirects=False) as client:
                kind, data = self.upstream(client, self.rfile.read(size))
        except Exception:
            self.send_error(403, "Credential request refused")
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = handle_read


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("BROKER_PORT", "9460"))), Broker).serve_forever()
