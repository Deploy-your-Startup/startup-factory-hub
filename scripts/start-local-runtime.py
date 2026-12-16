import os
import pathlib
import secrets
import subprocess
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
LOCAL.mkdir(exist_ok=True, mode=0o700)
envfile = LOCAL / "postgres.env"
if not envfile.exists():
    envfile.write_text("POSTGRES_PASSWORD=" + secrets.token_urlsafe(32) + "\nPOSTGRES_DB=windmill\n")
    envfile.chmod(0o600)
password = envfile.read_text().splitlines()[0].split("=", 1)[1]
pg = LOCAL / "postgres"
pg.mkdir(exist_ok=True)
if subprocess.run(["docker", "inspect", "factory-mvp-db"], capture_output=True).returncode:
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            "factory-mvp-db",
            "--network",
            "factory-mvp",
            "--env-file",
            str(envfile),
            "-v",
            f"{pg}:/var/lib/postgresql",
            "-p",
            "127.0.0.1:55432:5432",
            "postgres:18.6",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
else:
    subprocess.run(["docker", "start", "factory-mvp-db"], check=True, stdout=subprocess.DEVNULL)
for i in range(30):
    if (
        subprocess.run(
            ["docker", "exec", "factory-mvp-db", "pg_isready", "-U", "postgres"], capture_output=True
        ).returncode
        == 0
    ):
        break
    time.sleep(1)
base = dict(
    os.environ,
    DATABASE_URL=f"postgres://postgres:{password}@127.0.0.1:55432/windmill",
    BASE_URL="http://127.0.0.1:8800",
    PORT="8800",
    RUST_LOG="info",
    DISABLE_NSJAIL="true",
    ENABLE_UNSHARE_PID="false",
    NUM_WORKERS="1",
    HOME=str(LOCAL / "wm-home"),
)
path = LOCAL / "windmill" / "windmill"
# Windmill runs one non-native worker per process. Preserve the first three ports.
for port, instance in enumerate(("server", "worker", "control", "worker-2", "worker-3", "worker-4", "control-2"), 8800):
    mode = instance.split("-")[0]
    worker_mode = mode != "server"
    pidfile = LOCAL / f"wm-{instance}.pid"
    if pidfile.exists():
        try:
            os.kill(int(pidfile.read_text()), 0)
            continue
        except ProcessLookupError:
            pass
    # Keep prior output; QEMU on this host can fail when appending to an existing log.
    log_path = LOCAL / f"wm-{instance}.log"
    if log_path.exists():
        log_path.rename(LOCAL / f"wm-{instance}.{time.time_ns()}.log")
    log = log_path.open("wb")
    argv = [str(path)]
    if os.sysconf("SC_PAGE_SIZE") != 4096:
        root = LOCAL / "windmill-x86"
        argv = [
            str(LOCAL / "qemu7/usr/bin/qemu-x86_64-static"),
            "-L",
            str(root),
            str(root / "usr/src/app/windmill"),
        ]
    p = subprocess.Popen(
        argv,
        env=dict(
            base,
            MODE="worker" if worker_mode else "server",
            PORT=str(port),
            WORKER_GROUP="factory-control" if mode == "control" else "default",
            FORCE_WORKER_TAGS="factory-control,flow,dependency"
            if mode == "control"
            else "factory-work,bash,flow,dependency",
            CUSTOM_TAGS="factory-control,factory-work",
        ),
        cwd=path.parent,
        stdout=log,
        stderr=log,
        start_new_session=True,
    )
    pidfile.write_text(str(p.pid))
print("Windmill server and worker started on port 8800.")
