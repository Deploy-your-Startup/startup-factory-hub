"""Print/open the authenticated local entry point without persisting the token in HTML."""

import argparse
import webbrowser
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--no-browser", action="store_true")
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
token = (root / ".local/native-ui-token").read_text().strip()
url = "http://localhost:8787/#token=" + token
if args.no_browser:
    print(url)
else:
    webbrowser.open(url)
