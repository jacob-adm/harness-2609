"""Starts the ACP server with a scripted model, for the tests and for checks with outside clients.

Usage: acp_test_agent.py MODE SCRIPT_JSON
SCRIPT_JSON is a list of [content_blocks, stop_reason] pairs the model will answer with.
"""
import json
import sys

from h2609.acp import AcpServer
from h2609.cli import build_agent
from h2609.provider import Response, ScriptedModel

mode, script = sys.argv[1], json.loads(sys.argv[2])
model = ScriptedModel([Response(content, stop) for content, stop in script])
AcpServer(lambda cwd, ask, go_on: build_agent(model, cwd, mode=mode, ask=ask, ask_continue=go_on, sandbox=False,
                                              max_turns=6)).serve()
