"""Explicit trust configuration for jobs, whose environment Windmill clears."""

import os
import shlex
from pathlib import Path

CERTIFICATE_VARIABLES = (
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "REQUESTS_CA_BUNDLE",
    "CURL_CA_BUNDLE",
    "NODE_EXTRA_CA_CERTS",
)
SYSTEM_CA_FILE = Path("/etc/ssl/certs/ca-certificates.crt")


def certificate_exports(environment=None):
    """Use configured trust paths; Linux defaults to its managed system CA bundle.

    Emit only the named certificate settings, never arbitrary installer secrets.
    Paths are resolved in the installer/worker filesystem, not the browser.
    """
    environment = os.environ if environment is None else environment
    values = {key: environment[key] for key in CERTIFICATE_VARIABLES if environment.get(key)}
    if not values.get("SSL_CERT_FILE") and not values.get("SSL_CERT_DIR") and SYSTEM_CA_FILE.is_file():
        values["SSL_CERT_FILE"] = str(SYSTEM_CA_FILE)
    if values.get("SSL_CERT_FILE"):
        for key in ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "NODE_EXTRA_CA_CERTS"):
            values.setdefault(key, values["SSL_CERT_FILE"])
    for key, value in values.items():
        path = Path(value)
        if not path.is_absolute() or not (path.is_dir() if key == "SSL_CERT_DIR" else path.is_file()):
            raise ValueError(f"{key}: Der Zertifikatspfad muss absolut sein und im Worker verfügbar sein.")
    return ["export " + key + "=" + shlex.quote(value) for key, value in values.items()]
