"""stdout belongs to the stdio protocol: nothing else may be written there."""

import json
import os
import subprocess
import sys
from typing import Any

from tests.conftest import TEST_TOKEN

MESSAGES = [
    {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
    },
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_projects", "arguments": {}}},
]


def test_stdout_carries_only_protocol_messages() -> None:
    # An unreachable instance makes the call fail (and log) without network access.
    env = {
        **os.environ,
        "AGENTIC_MCP_URL": "http://127.0.0.1:9",
        "AGENTIC_MCP_TOKEN": TEST_TOKEN,
        "AGENTIC_MCP_TIMEOUT": "2",
        "AGENTIC_MCP_LOG_LEVEL": "DEBUG",
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "agentic_mcp"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    assert process.stdin is not None and process.stdout is not None
    for message in MESSAGES:
        process.stdin.write(json.dumps(message) + "\n")
    process.stdin.flush()
    replies: list[dict[str, Any]] = []
    # Every stdout line must be a JSON-RPC message; read until the tool call answers.
    while not any(reply.get("id") == 2 for reply in replies):
        line = process.stdout.readline()
        assert line, "server exited before answering"
        replies.append(json.loads(line))
    # communicate() flushes and closes stdin: the EOF that makes the server exit.
    rest, stderr = process.communicate(timeout=30)
    replies += [json.loads(line) for line in rest.splitlines() if line.strip()]

    assert all(reply.get("jsonrpc") == "2.0" for reply in replies)
    [call] = [reply for reply in replies if reply.get("id") == 2]
    assert call["result"]["isError"] is True
    assert call["result"]["content"][0]["text"].startswith("indisponivel: ")
    assert TEST_TOKEN not in json.dumps(replies) and TEST_TOKEN not in stderr
    assert "GET /projects failed" in stderr
