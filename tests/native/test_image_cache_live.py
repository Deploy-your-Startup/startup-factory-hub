"""Real engines share downloads through the image cache and nothing else."""

import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import image_cache  # noqa: E402
import job_engines  # noqa: E402

WORKER = os.environ.get("FACTORY_SESSION_IMAGE")
pytestmark = pytest.mark.skipif(not WORKER, reason="Set FACTORY_SESSION_IMAGE to a built worker image")
SMALL = "alpine:3.23"


def docker(*args, timeout=120, **kwargs):
    return subprocess.run(["docker", *args], check=True, capture_output=True, timeout=timeout, **kwargs).stdout


def remove(*args):
    subprocess.run(["docker", *args], capture_output=True)


@pytest.fixture
def cache(monkeypatch):
    """A separate cache, so that this test never touches the one of an installed Hub."""
    name = "factory-image-cache-test-" + uuid.uuid4().hex[:8]
    monkeypatch.setattr(image_cache, "NAME", name)
    monkeypatch.setattr(image_cache, "VOLUME", name)
    image_cache.prepare(docker)
    yield name
    remove("rm", "-f", "-v", name)
    remove("volume", "rm", name)


@pytest.fixture
def network():
    name = "factory-image-cache-test-" + uuid.uuid4().hex[:8]
    docker("network", "create", name)
    yield name
    remove("network", "rm", name)


class Engine:
    def __init__(self, network="bridge"):
        self.beside, self.name = "factory-beside-" + uuid.uuid4().hex, "factory-engine-" + uuid.uuid4().hex
        self.network = network

    def __enter__(self):
        docker("run", "-d", "--name", self.beside, "--network", self.network, "--mount",
               "type=volume,target=/engine", "--entrypoint=sleep", WORKER, "600")
        docker("exec", "-u", "0", self.beside, "chown", "1000:1000", "/engine")
        try:
            job_engines.start(docker, self.name, self.beside, 600, "--volumes-from=" + self.beside)
            job_engines.wait(self.name, threading.Event())
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        remove("rm", "-f", "-v", self.name, self.beside)

    def run(self, *args):
        return docker("exec", "-e", "DOCKER_HOST=unix:///engine/docker.sock", self.name, "docker", *args,
                      timeout=300).decode()

    def went_past_the_cache(self):
        log = subprocess.run(["docker", "logs", self.name], capture_output=True, text=True)
        return "trying next host" in log.stdout + log.stderr


def stored(cache):
    return docker("exec", cache, "find", "/var/lib/registry/docker.io", "-path", "*/blobs/*", "-name", "data").split()


def test_engines_of_different_networks_share_downloads_but_no_images(cache, network):
    # GIVEN an empty cache WHEN the engine of a session pulls an image
    with Engine() as first:
        for _ in range(3):  # An engine downloads directly while the cache starts or Docker Hub does not answer it.
            first.run("pull", "-q", SMALL)
            if blobs := stored(cache):
                break
            first.run("rmi", SMALL)
            time.sleep(3)
        assert blobs
        first.run("run", "-d", "--name", "private", SMALL, "sleep", "300")
        # AND a station in the network of a Hub needs the same image THEN it starts empty and reads the cache
        with Engine(network) as second:
            assert not second.run("ps", "-aq") and not second.run("images", "-q")
            second.run("network", "create", "stack")  # A network of the project must not hide the cache.
            second.run("pull", "-q", SMALL)
            assert not second.went_past_the_cache() and stored(cache) == blobs


def test_a_run_cannot_change_an_image_for_others(cache):
    with Engine() as engine:
        engine.run("pull", "-q", SMALL)
        address = image_cache.address(docker, engine.beside)
        upload = f"http://{address}:{image_cache.PORTS['docker.io']}/v2/library/alpine/blobs/uploads/"
        status = docker("exec", engine.beside, "curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-X", "POST",
                        upload).decode()
        assert status == "405"


def test_an_engine_downloads_directly_when_nothing_answers_at_the_cache_address(monkeypatch):
    def own_address(call, neighbor):
        return call("inspect", "-f", "{{.NetworkSettings.Networks.bridge.IPAddress}}", neighbor).decode().strip()

    monkeypatch.setattr(image_cache, "address", own_address)
    with Engine() as engine:
        engine.run("pull", "-q", SMALL)
        assert engine.went_past_the_cache()


def test_an_engine_downloads_directly_when_the_cache_stops_or_never_started(cache):
    with Engine() as engine:
        docker("rm", "-f", cache)
        engine.run("pull", "-q", SMALL)
        assert engine.went_past_the_cache()
    with Engine() as engine:
        engine.run("pull", "-q", SMALL)
        assert not engine.went_past_the_cache()


def test_prepare_keeps_a_current_cache_and_replaces_an_old_one(cache, monkeypatch):
    def identity():
        return docker("inspect", "-f", "{{.Id}}", cache)

    current = identity()
    docker("stop", "-t", "1", cache)
    image_cache.prepare(docker)
    assert identity() == current and image_cache.address(docker, cache)
    monkeypatch.setattr(image_cache, "SERVE", image_cache.SERVE + "# next version\n")
    image_cache.prepare(docker)
    assert identity() != current
