"""Declare the Factory tools to Claude Code over MCP. The Factory alone executes them."""

import json
import sys
from pathlib import Path


def serve(tools):
    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:
            continue
        reply = {"jsonrpc": "2.0", "id": request["id"]}
        if request["method"] == "initialize":
            reply["result"] = {
                "protocolVersion": request["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "factory", "version": "1"},
            }
        elif request["method"] == "tools/list":
            reply["result"] = {"tools": tools}
        else:
            reply["error"] = {"code": -32601, "message": "The Factory executes this tool."}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    serve(json.loads(Path(sys.argv[1]).read_text()))
