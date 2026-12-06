"""A small MCP server for the tests: N echo tools over standard input and output.

Usage: mcp_test_server.py COUNT [instructions]
"""
import json
import sys

COUNT = int(sys.argv[1])
INSTRUCTIONS = sys.argv[2] if len(sys.argv) > 2 else ""
PAGE = 8
TOOLS = [{"name": f"echo_{i:02d}", "description": f"Echo tool number {i}. Returns its text.",
          "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}}
         for i in range(COUNT)]


def answer(message):
    method, params = message.get("method"), message.get("params") or {}
    if method == "initialize":
        result = {"protocolVersion": params["protocolVersion"], "capabilities": {"tools": {}},
                  "serverInfo": {"name": "test", "version": "0"}}
        if INSTRUCTIONS:
            result["instructions"] = INSTRUCTIONS
        return result
    if method == "tools/list":
        start = int(params.get("cursor") or 0)
        page = {"tools": TOOLS[start:start + PAGE]}
        if start + PAGE < COUNT:
            page["nextCursor"] = str(start + PAGE)
        return page
    if method == "tools/call":
        text = params["arguments"].get("text", "")
        if text == "fail":
            return {"content": [{"type": "text", "text": "the tool failed"}], "isError": True}
        return {"content": [{"type": "text", "text": f"{params['name']} says {text}"}], "isError": False}
    raise KeyError(method)


print("starting up (not protocol output)", flush=True)
for line in sys.stdin:
    message = json.loads(line)
    if "id" not in message:
        continue
    try:
        reply = {"jsonrpc": "2.0", "id": message["id"], "result": answer(message)}
    except KeyError as error:
        reply = {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": f"no method {error}"}}
    print(json.dumps(reply), flush=True)
