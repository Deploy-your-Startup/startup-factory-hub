"""TLS regression: a Windmill-style clean job environment must use configured trust."""

import json
import os
import shlex
import ssl
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from windmill_factory.runtime_environment import certificate_exports


@pytest.fixture
def https_endpoint(tmp_path):
    # The CA is trusted explicitly for this test only; no global trust changes.
    cert = tmp_path / "CA with 'quote' and $(unused).pem"
    key = tmp_path / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=DNS:localhost",
        ],
        check=True,
        capture_output=True,
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield cert, server.server_port
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def request_from_clean_job(exports, url):
    code = "import httpx; print(httpx.get(" + repr(url) + ", timeout=5).text)"
    command = "\n".join(exports + [shlex.quote(sys.executable) + " -c " + shlex.quote(code)])
    return subprocess.run(
        ["bash", "-c", command], env={"PATH": os.defpath}, capture_output=True, text=True, timeout=10
    )


def test_cleared_job_environment_rejects_ca_until_explicitly_configured(https_endpoint):
    cert, port = https_endpoint
    url = f"https://localhost:{port}/"
    missing = request_from_clean_job([], url)
    assert missing.returncode != 0 and "CERTIFICATE_VERIFY_FAILED" in missing.stderr
    configured = request_from_clean_job(certificate_exports({"SSL_CERT_FILE": str(cert)}), url)
    assert configured.returncode == 0, configured.stderr
    assert json.loads(configured.stdout) == {"ok": True}


def test_trusted_ca_still_rejects_wrong_hostname(https_endpoint):
    cert, port = https_endpoint
    result = request_from_clean_job(
        certificate_exports({"SSL_CERT_FILE": str(cert)}), f"https://127.0.0.1:{port}/"
    )
    assert result.returncode != 0 and "CERTIFICATE_VERIFY_FAILED" in result.stderr
    assert "IP address mismatch" in result.stderr


def test_missing_configured_ca_fails_instead_of_falling_back(tmp_path):
    with pytest.raises(ValueError, match="SSL_CERT_FILE"):
        certificate_exports({"SSL_CERT_FILE": str(tmp_path / "missing.pem")})


def test_certificate_exports_do_not_copy_other_secrets(https_endpoint):
    cert, _ = https_endpoint
    exports = certificate_exports({"SSL_CERT_FILE": str(cert), "WM_TOKEN": "private-admin-token"})
    assert "private-admin-token" not in "\n".join(exports)
