"""Exercise the broker reader without live traffic or personal credentials."""

import hashlib
import importlib.util
from pathlib import Path
import threading
from http.server import ThreadingHTTPServer

import httpx
import pytest

from scripts import broker_reader as reader

spec = importlib.util.spec_from_file_location(
    "egress", Path(__file__).resolve().parents[2] / "deploy/runners/egress.py"
)
egress = importlib.util.module_from_spec(spec)
spec.loader.exec_module(egress)


def test_pinned_input_has_no_caller_parameters(monkeypatch):
    data = b"example"
    monkeypatch.setattr(reader, "DIGEST", hashlib.sha256(data).hexdigest())
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, stream=httpx.ByteStream(data))

    assert reader.snapshot(httpx.MockTransport(respond)) == data
    request, = calls
    assert request.method == "GET" and str(request.url) == reader.URL
    assert "authorization" not in request.headers and not request.content
    for status, body in [(302, data), (200, b"tampered"), (200, b"x" * 65537)]:
        def invalid(request):
            return httpx.Response(status, headers={"Location": "https://example.invalid"},
                                  stream=httpx.ByteStream(body))

        with pytest.raises(ValueError):
            reader.snapshot(httpx.MockTransport(invalid))


def test_reader_serves_only_authenticated_cached_bytes():
    server = ThreadingHTTPServer(("127.0.0.1", 0), reader.Reader)
    server.digest = hashlib.sha256(b"Bearer fixture").hexdigest()
    server.data = b"cached"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False) as client:
            assert client.get(reader.ROUTE).status_code == 403
            client.headers["authorization"] = "Bearer fixture"
            assert client.get(reader.ROUTE).content == b"cached"
            assert client.get(reader.ROUTE + "?url=other").status_code == 403
            assert client.request("GET", reader.ROUTE, content=b"test").status_code == 403
            assert client.post(reader.ROUTE).status_code == 501
    finally:
        server.shutdown()
        server.server_close()


def test_only_isolated_reader_can_use_https():
    addresses = dict(zip(egress.HOSTS, ("1.1.1.1", "8.8.8.8")))
    net, internal, svc, deploy = list(egress.objects("image", addresses, "1" * 64))
    assert net["spec"]["podSelector"] == {"matchLabels": {"app": "broker-reader"}}
    assert net["spec"]["egress"] == [{
        "to": [{"ipBlock": {"cidr": v + "/32"}} for v in addresses.values()],
        "ports": [{"protocol": "TCP", "port": 443}],
    }]
    assert internal["spec"]["egress"] == [{
        "to": [{"podSelector": net["spec"]["podSelector"]}], "ports": [{"protocol": "TCP", "port": 9462}]
    }]
    assert svc["spec"]["type"] == "ClusterIP"
    pod = deploy["spec"]["template"]["spec"]
    assert not pod["automountServiceAccountToken"] and not pod.get("volumes")
    assert pod["dnsPolicy"] == "None"
    for ip in ("127.0.0.1", "169.254.169.254", "10.0.0.1", "100.64.0.1", "224.0.0.1", "::1"):
        with pytest.raises(ValueError):
            list(egress.objects("image", {**addresses, reader.GITHUB: ip}, "1" * 64))
    patch = egress.client_patch("image", "192.0.2.1")["spec"]["template"]["spec"]
    broker, fixture = patch["containers"]
    assert broker["name"] == "credentials" and not fixture.get("volumeMounts")
    assert broker["volumeMounts"][0]["readOnly"]

