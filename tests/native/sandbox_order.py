"""Real order in the disposable gate-test workspace, with two distinct sandbox policies."""

import os
import subprocess
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from engine_check import SearchModel, call, complete, connect, make_repo


def main():
    data = Path("/factory-data")
    os.environ.update(
        WM_BASE_URL="http://windmill:8000",
        WM_WORKSPACE="gate-test",
        WM_TOKEN=(data / "native-admin-token").read_text().strip(),
        FACTORY_DATA=str(data),
    )
    folder = Path(tempfile.mkdtemp(dir=data))
    repo = make_repo(folder, "search")
    playbook = repo / "factory.yaml"
    playbook.write_text(
        playbook.read_text()
        .replace(
            "      empty_state:\n",
            "      empty_state:\n        sandbox: {enabled: true, network: {mode: disabled}}\n",
        )
        .replace(
            "      verify:\n",
            """      verify:
        sandbox:
          enabled: true
          network: {mode: restricted, allow: [example.com, example.org], deny: [example.org]}
""",
        )
    )
    for name in ("check_empty_state", "check_search"):
        with (repo / (name + ".py")).open("a") as out:
            out.write("""
import os, socket
from pathlib import Path
assert Path.cwd() == Path('/workspace')
assert not Path('/factory-data').exists() and not Path('.git').exists()
assert not os.getenv('WM_TOKEN')
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
    try:
        probe.connect(('192.0.2.1', 443))
    except OSError:
        pass
    else:
        raise AssertionError('Direct IPv4 route available')
assert not any(row.split()[1] == '00000000' for row in Path('/proc/net/route').read_text().splitlines()[1:])
""")
            if name == "check_search":
                out.write("""
import subprocess
def status(url):
    return subprocess.check_output(['curl','-s','-o','/dev/null','--max-time','15','-w','%{http_connect}',url],
                                   stderr=subprocess.DEVNULL)
assert status('https://example.com') == b'200'
blocked = subprocess.run(['curl','-s','-o','/dev/null','--max-time','10','-w','%{http_connect}',
                          'https://example.org'],capture_output=True)
assert blocked.returncode and blocked.stdout == b'403'
""")
            else:
                out.write("assert not os.getenv('HTTPS_PROXY')\n")
    subprocess.run(["git", "-C", str(repo), "commit", "-am", "Check sandbox boundaries"], check=True)
    with ThreadingHTTPServer(("127.0.0.1", 0), SearchModel) as model:
        model.calls = []
        threading.Thread(target=model.serve_forever, daemon=True).start()
        call(
            "connect_provider",
            value=dict(
                name="Sandbox test",
                protocol="openai",
                model="fixture",
                base_url=f"http://127.0.0.1:{model.server_port}/v1",
                api_key="synthetic",
            ),
        )
        factory = connect(repo, folder.name)
        job, _ = complete(factory, "Search function with notice", ["pass"])
        print("PASS offline and restricted checks in order", job)


if __name__ == "__main__":
    main()
