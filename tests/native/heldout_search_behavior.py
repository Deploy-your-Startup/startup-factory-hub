"""Evaluate the agreed behavior from outside the candidate and review context."""

import json
from pathlib import Path
import runpy
import sys


def main():
    namespace = runpy.run_path(str(Path(sys.argv[1]) / "search.py"))
    search = namespace["search"]
    entries = ["Birne", "Apfel"]
    print(
        json.dumps(
            {
                "SEARCH-MATCH": search(entries, "Birne") == ["Birne"],
                "SEARCH-EMPTY": search(entries, "Pflaume") == ["Keine Treffer"],
            }
        )
    )


if __name__ == "__main__":
    main()
