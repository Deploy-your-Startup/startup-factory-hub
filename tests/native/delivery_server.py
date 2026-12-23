"""Serve the real configuration actions on a synthetic repository for the browser test."""

import json
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from test_delivery_settings import LINE
from test_process_files import commit, connected
from windmill_factory import actions, publication, store


class Handler(BaseHTTPRequestHandler):
    def reply(self, call):
        try:
            status, value = 200, call()
        except actions.HTTPException as error:
            status, value = error.status_code, {"detail": str(error.detail)}
        except ValueError as error:
            status, value = 400, {"detail": str(error)}
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/file":
            return self.reply(lambda: (self.server.repo / "factory.yaml").read_text())
        if self.path == "/commit":
            (self.server.repo / "README.md").write_text("Changed elsewhere")
            return self.reply(lambda: [commit(self.server.repo), store.invalidate()][0])
        stage = self.path.partition("?stage=")[2]
        self.reply(lambda: actions.read_factory_config("alpha", stage or None))

    def do_POST(self):
        value = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.reply(lambda: actions.edit_factory_config(actions.FactoryEdit(**value), "alpha"))

    def log_message(self, *args):
        pass


def main():
    with tempfile.TemporaryDirectory() as directory, pytest.MonkeyPatch.context() as patch:
        root = Path(directory)
        services = connected.__wrapped__(root, patch)
        next(services)
        repo = root / "alpha"
        (repo / "factory.yaml").write_text(LINE)
        commit(repo)
        store.invalidate()
        patch.setattr(publication, "github_repo", lambda project: "acme/print-shop")
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            server.repo = repo
            print(server.server_port, flush=True)
            # The browser test closes standard input when it is done.
            threading.Thread(target=lambda: (sys.stdin.read(), server.shutdown()), daemon=True).start()
            server.serve_forever()
        next(services, None)


if __name__ == "__main__":
    main()
