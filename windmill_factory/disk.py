"""Free space on the disks that hold containers and Factory data. A full disk is never a code defect."""

import os
import re
import shutil

from . import core, order_runner

GB = 1024 ** 3
# A check can hide the message of the program that ran out of space. Below this rest nothing is reliable.
EXHAUSTED = GB
NO_SPACE = re.compile(r"No space left on device|\bENOSPC\b|Disk quota exceeded", re.I)


class Full(RuntimeError):
    """The station can run again once the owner has freed space."""

    def __init__(self):
        super().__init__("Not enough free disk space.")


def free():
    """The root of a Compose worker lies on Docker's disk, together with images, engines and sessions."""
    return min(shutil.disk_usage(path).free for path in ("/", core.DATA))


def require():
    """Stop before a station spends time and tokens. Only the Compose installation sets a limit."""
    limit = float(os.environ.get("FACTORY_MIN_FREE_GB") or 0)
    # Commands in Kubernetes run on another node, whose disk this worker cannot see.
    if limit and not order_runner.enabled() and free() < limit * GB:
        raise Full()


def exhausted(output):
    return bool(NO_SPACE.search(output)) or (not order_runner.enabled() and free() < EXHAUSTED)
