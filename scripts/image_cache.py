"""One shared download cache for public images. Every engine stays private and starts empty.

Engines only pull through it. A registry in proxy mode accepts no pushes, so no run can change an
image for another run. Without the cache an engine downloads directly from the registry.
"""

import hashlib
import json
import subprocess
import threading

IMAGE = "registry:3@sha256:b16f50434f3fc0f545c4b340b166b0d80f229c027859729bff1407396d006586"
NAME = "factory-image-cache"
VOLUME = "factory-cache-images"
KEEP = "336h"  # Unlike a size limit, the registry supports an expiry after the download.
UPSTREAMS = {
    "docker.io": "https://registry-1.docker.io",
    "ghcr.io": "https://ghcr.io",
    "quay.io": "https://quay.io",
    "gcr.io": "https://gcr.io",
    "mcr.microsoft.com": "https://mcr.microsoft.com",
}
PORTS = {host: 5000 + index for index, host in enumerate(UPSTREAMS)}
# One registry process serves one upstream. If one ends, Docker restarts all of them.
SERVE = "set -e\n" + "".join(
    f"""cat > /tmp/{host}.yml <<'YAML'
version: 0.1
log: {{level: warn, accesslog: {{disabled: true}}}}
storage: {{filesystem: {{rootdirectory: /var/lib/registry/{host}}}}}
http: {{addr: ":{PORTS[host]}"}}
proxy: {{remoteurl: "{url}", ttl: {KEEP}}}
YAML
registry serve /tmp/{host}.yml &
"""
    for host, url in UPSTREAMS.items()
) + "wait -n\nexit 1\n"
# The default networks of an engine would hide the cache and other containers beside the engine.
NETWORKS = ["--bip=10.100.0.1/24", "--default-address-pool=base=10.101.0.0/16,size=24"]
lock = threading.Lock()


def prepare(docker):
    """Start or update the cache. A failure costs download time and never stops a run."""
    version = hashlib.sha256((IMAGE + SERVE).encode()).hexdigest()[:16]
    with lock:
        try:
            state = json.loads(docker("container", "inspect", NAME))[0]
            if state["Config"]["Labels"].get("factory.version") == version:
                docker("start", NAME)
                return
            docker("rm", "-f", NAME)
        except subprocess.CalledProcessError:
            pass  # There is no cache yet.
        except (OSError, subprocess.SubprocessError) as error:
            print("Image cache unavailable:", type(error).__name__, flush=True)
            return
        try:
            docker(
                "run", "-d", "--name", NAME, "--label", "factory.version=" + version, "--init",
                "--restart=unless-stopped", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                "--memory=512m", "--pids-limit=256", "--log-driver=local", "--log-opt=max-size=5m",
                "--network=bridge", "--mount", f"type=volume,source={VOLUME},target=/var/lib/registry",
                "--entrypoint=sh", IMAGE, "-c", SERVE, timeout=300,
            )
        except (OSError, subprocess.SubprocessError) as error:
            print("Image cache unavailable:", type(error).__name__, flush=True)


def address(docker, neighbor):
    """Return the address of the running cache in a network of the neighbor, or None."""
    def networks(name):
        state = json.loads(docker("container", "inspect", name))[0]
        found = state["NetworkSettings"]["Networks"] if state["State"]["Running"] else {}
        return {key: value["IPAddress"] for key, value in found.items() if value["IPAddress"]}

    with lock:
        try:
            cache, beside = networks(NAME), networks(neighbor)
            if cache and beside and not cache.keys() & beside.keys():
                docker("network", "connect", sorted(beside)[0], NAME)
                cache = networks(NAME)
        except (OSError, subprocess.SubprocessError):
            return None
        return next((cache[key] for key in sorted(cache.keys() & beside.keys())), None)


def daemon(cache):
    """Return the engine command. It asks the cache first and falls back to the registry."""
    lines = ["set -e"]
    for host, url in UPSTREAMS.items() if cache else ():
        folder = "$HOME/.config/docker/certs.d/" + host
        lines.append(
            f'mkdir -p "{folder}"\ncat > "{folder}/hosts.toml" <<\'TOML\'\nserver = "{url}"\n'
            f'[host."http://{cache}:{PORTS[host]}"]\ncapabilities = ["pull", "resolve"]\nTOML'
        )
    return ["sh", "-c", "\n".join([*lines, 'exec dockerd-entrypoint.sh "$@"']), "sh", "dockerd", *NETWORKS]
