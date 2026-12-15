"""Initialize only the well-known seed account of this pinned Compose database."""

import os
import secrets
import subprocess
import tempfile
import time

# Exact fresh-install marker from Windmill v1.910.0 windmill-api-users/src/users.rs.
SEED_HASH = "$argon2id$v=19$m=4096,t=3,p=1$oLJo/lPn/gezXCuFOEyaNw$i0T2tCkw3xUFsrBIKZwr8jVNHlIfoxQe+HfDnLtd12I"


def bootstrap(command, password_file):
    psql = ["psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "windmill"]
    sql = [*command, "exec", "-T", "db", *psql]
    account = "email='admin@windmill.dev'"
    seed = f"{account} AND password_hash='{SEED_HASH}'"
    # The HTTP API is ready before Windmill's asynchronous queue migration.
    ready = "EXISTS (SELECT 1 FROM windmill_migrations WHERE name='v2_finalize_job_completed')"
    query = f"SELECT password_hash='{SEED_HASH}' FROM password WHERE {account} AND {ready};"
    for _ in range(90):
        row = subprocess.run(sql, input=query, capture_output=True, text=True)
        if row.returncode == 0 and row.stdout.strip() in {"t", "f"}:
            break
        time.sleep(1)
    else:
        raise RuntimeError("Windmill database migrations did not finish")
    if row.stdout.strip() == "f":
        if not password_file.is_file():
            raise RuntimeError("Existing admin account: supply its password in " + str(password_file))
        return
    if row.stdout.strip() != "t":
        raise RuntimeError("Unexpected Windmill seed account state")
    if not password_file.exists():
        # Publish only a complete private file. Concurrent starters use the same winner.
        with tempfile.NamedTemporaryFile(dir=password_file.parent, delete=False) as pending:
            pending.write(secrets.token_urlsafe(32).encode())
        try:
            os.link(pending.name, password_file)
        except FileExistsError:
            pass
        finally:
            os.unlink(pending.name)
    # Windmill stores the encoded hash in varchar(100). Use a 16-character salt.
    argon = ["argon2", secrets.token_urlsafe(12), "-id", "-m", "16", "-t", "3", "-p", "1", "-e"]
    hashed = (
        subprocess.check_output(
            [*command, "exec", "-T", "worker", *argon], input=password_file.read_bytes().strip()
        )
        .decode()
        .strip()
    )
    if not hashed.startswith("$argon2id$") or "'" in hashed:
        raise RuntimeError("Argon2 failed")
    subprocess.run(
        sql,
        input=f"UPDATE password SET password_hash='{hashed}' WHERE {seed};",
        text=True,
        check=True,
        stdout=subprocess.DEVNULL,
    )
