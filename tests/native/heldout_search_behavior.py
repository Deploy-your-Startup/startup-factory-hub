"""Evaluate the agreed behavior from outside the candidate and review context."""

import json
from pathlib import Path
import runpy
import sys


def main():
    namespace = runpy.run_path(str(Path(sys.argv[1]) / "search.py"))
    search = namespace["search"]
    entries = ["Pear", "Apple"]
    print(
        json.dumps(
            {
                "SEARCH-MATCH": search(entries, "Pear") == ["Pear"],
                "SEARCH-EMPTY": search(entries, "Plum") == ["No matches"],
            }
        )
    )


if __name__ == "__main__":
    main()
