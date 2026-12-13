"""Seed the experiment demo through the same Windmill scripts used by the Hub."""

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from windmill_factory import store  # noqa: E402

FACTORY_NAME = "Suchfabrik · Experiment"
SCENARIO = {
    "hypothesis": "Öffnet jemand nach erfolgloser Suche beim nächsten Versuch einen Treffer?",
    "audience": "Personen, deren erste Suche keine Treffer lieferte",
    "distribution": "Nach einer Suche ohne Treffer folgt ein weiterer Versuch mit einem Suchhinweis.",
    "event": "Beim nächsten Versuch einen Treffer öffnen",
    "source": "Synthetisches Suchprotokoll",
    "minimum": 10,
    "target": 3,
    "observations": [{"sampleSize": 2, "eventCount": 0}, {"sampleSize": 10, "eventCount": 3}],
}


def job(operation, **payload):
    job_id = store.request("POST", store.api("/jobs/run/p/f/factory/" + operation), {"payload": json.dumps(payload)})
    for _ in range(120):
        result = store.request("GET", store.api("/jobs_u/get/" + job_id))
        if "success" in result:
            if result["success"] and result.get("result") != "WINDMILL_TOO_BIG":
                return result["result"]
            if result["success"]:
                return store.request("GET", store.api("/jobs_u/completed/get_result/" + job_id))
            raise RuntimeError(f"Native job failed: {operation} ({job_id})")
        time.sleep(0.25)
    raise RuntimeError(f"Native job did not finish: {operation} ({job_id})")


def call(operation, **payload):
    result = job(operation, **payload)
    if "error" in result:
        raise RuntimeError(result["error"]["detail"])
    return result["data"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="Local Windmill runtime directory")
    parser.add_argument("--output", type=Path, default=ROOT / ".local/demo/experiment.json")
    parser.add_argument("--factory-id", help="Use an existing synthetic factory")
    args = parser.parse_args()
    settings = json.loads((args.data / "windmill-native.json").read_text())
    os.environ.setdefault("WM_BASE_URL", settings["base_url"])
    os.environ["WM_WORKSPACE"] = settings["workspace"]
    os.environ["WM_TOKEN"] = (args.data / "native-admin-token").read_text().strip()
    factories = call("state")["factories"]
    if args.factory_id:
        factory = next(item for item in factories if item["id"] == args.factory_id)
    else:
        factory = next((item for item in factories if item["name"] == FACTORY_NAME), None)
        if factory is None:
            factory = call("create_factory", value={"name": FACTORY_NAME})
    url = "/?fabrik=" + factory["id"] + "&view=runs"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({
        "factory": factory["id"], "name": factory["name"], "url": url, "scenario": SCENARIO,
    }, ensure_ascii=False, indent=2) + "\n")
    print(url)


if __name__ == "__main__":
    main()
