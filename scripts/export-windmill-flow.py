"""Export the portable native flow; --check detects a stale checked-in definition."""

import argparse
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
flow = importlib.import_module("windmill_factory.flow")
parser = argparse.ArgumentParser()
parser.add_argument("--check", action="store_true")
args = parser.parse_args()
path = ROOT / "windmill/order.flow.json"
content = json.dumps(flow.definition(), ensure_ascii=False, indent=2) + "\n"
if args.check:
    if not path.exists() or path.read_text() != content:
        raise SystemExit("Flow export is stale. Run python3 scripts/export-windmill-flow.py.")
    print("Windmill flow export matches flow.py.")
else:
    path.write_text(content)
    print("Exported windmill/order.flow.json.")
