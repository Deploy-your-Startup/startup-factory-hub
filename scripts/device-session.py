"""Single-owner, ephemeral Codex sign-in check. Run in a dedicated RAM-only pod."""

import hmac
import json
import os
import re
import secrets
import shutil
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from windmill_factory import codex_client, recovery

DEVICE_URL = "https://auth.openai.com/codex/device"


class Session:
    client = None
    status = "idle"

    def clear(self):
        if self.client:
            self.client.close()
            self.client = None
        self.code = self.login = None
        self.status = "idle"
        if getattr(self, "home", None) and self.home.exists():
            shutil.rmtree(self.home)

    def update(self, action):
        if action == "disconnect" or (self.client and time.monotonic() >= self.deadline):
            self.clear()
        if action == "start" and not self.client:
            account = secrets.token_hex(16)
            self.home = codex_client.home_for(account)
            self.client = codex_client.Client(account)
            result = self.client.request("account/login/start", {"type": "chatgptDeviceCode"})
            if result["verificationUrl"] != DEVICE_URL or not re.fullmatch(
                r"[A-Z0-9-]{6,24}", result["userCode"]
            ):
                raise ValueError()
            self.code = result["userCode"]
            self.login = result["loginId"]
            self.deadline = time.monotonic() + 800
            self.status = "waiting"
        if self.status == "waiting":
            for _ in range(16):
                try:
                    event = self.client.event(0.05)
                except recovery.ResponseTimeout:
                    break
                if "id" in event and "method" in event:
                    self.client.reject(event)
                params = event.get("params") or {}
                if event.get("method") == "account/login/completed" and params.get("loginId") == self.login:
                    if not params.get("success"):
                        raise ValueError()
                    codex_client.require_account(self.client)
                    self.status = "verified"
                    self.code = self.login = None
                    self.deadline = time.monotonic() + 300
                    break
            if self.status == "waiting":
                return {"status": "waiting", "code": self.code}
        return {"status": self.status}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        if self.path not in ("/start", "/status", "/disconnect") or not hmac.compare_digest(
            self.headers.get("Authorization", ""), self.server.auth
        ):
            self.send_error(403)
            return
        try:
            result = self.server.session.update(self.path[1:])
        except Exception:
            self.server.session.clear()
            result = {"status": "failed"}
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())


if __name__ == "__main__":
    os.umask(0o077)
    key = Path(os.environ["DEVICE_KEY_FILE"]).read_text().strip()
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise SystemExit(1)
    with HTTPServer(
        (os.getenv("DEVICE_BIND", "127.0.0.1"), int(os.getenv("DEVICE_PORT", "9481"))), Handler
    ) as server:
        server.auth = "Bearer " + key
        server.session = Session()
        server.timeout = 1
        try:
            while True:
                server.handle_request()
                if server.session.client and time.monotonic() >= server.session.deadline:
                    server.session.clear()
        finally:
            server.session.clear()
