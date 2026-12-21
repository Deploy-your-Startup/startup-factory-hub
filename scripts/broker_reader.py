"""Private pilot broker: fetch one reviewed public input before accepting any internal request."""

import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import socket
import ssl

import httpx

GITHUB = "api.github.com"
MODEL = "api.openai.com"
COMMIT = "2dd7806f98e9d52e8568c52afe126c0721f38dcf"
URL = f"https://{GITHUB}/repos/github/gitignore/contents/Python.gitignore?ref={COMMIT}"
DIGEST = "fe9573d53dbdfd4d37379dc9f6b2c22a3fa745dabeadee0c4e50258275821e78"
ROUTE = "/public/python-ignore"


def verified(data):
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Unexpected public input")
    return data


def snapshot(transport=None):
    with httpx.Client(transport=transport, timeout=15, trust_env=False, follow_redirects=False) as client:
        with client.stream("GET", URL, headers={"Accept": "application/vnd.github.raw+json",
                                                "Accept-Encoding": "identity"}) as response:
            if response.status_code != 200 or response.headers.get("content-encoding", "identity") != "identity":
                raise ValueError("Unexpected public response")
            data = bytearray()
            for chunk in response.iter_raw(chunk_size=8192):
                data.extend(chunk)
                if len(data) > 65536:
                    raise ValueError("Public response too large")
            return verified(bytes(data))


def check_model_tls():
    # No HTTP request, provider credentials or prompt.
    with socket.create_connection((MODEL, 443), timeout=10) as raw:
        with ssl.create_default_context().wrap_socket(raw, server_hostname=MODEL) as tls:
            if not tls.getpeercert():
                raise ValueError("No peer certificate")


class Reader(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        digest = hashlib.sha256(self.headers.get("Authorization", "").encode()).hexdigest()
        if (self.path != ROUTE or self.headers.get("Content-Length", "0") != "0"
                or "Transfer-Encoding" in self.headers or not hmac.compare_digest(digest, self.server.digest)):
            self.send_error(403)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(self.server.data)))
        self.end_headers()
        self.wfile.write(self.server.data)


if __name__ == "__main__":
    try:
        expected = os.environ["READER_AUTH_SHA256"]
        if len(expected) != 64:
            raise ValueError()
        data = snapshot()
        check_model_tls()
    except Exception as error:
        raise SystemExit("Broker startup failed: " + type(error).__name__) from None
    print("Public input verified. Model TLS verified.", flush=True)
    server = ThreadingHTTPServer(("0.0.0.0", 9462), Reader)
    server.data = data
    server.digest = expected
    server.serve_forever()
