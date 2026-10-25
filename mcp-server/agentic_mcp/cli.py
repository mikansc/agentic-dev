"""`agentic-mcp`: started by the MCP client, talks MCP over stdin/stdout.

stdout belongs to the protocol, so every log line goes to stderr.
"""

import logging
import os
import sys

from agentic_mcp.server import build_server


def main() -> None:
    logging.basicConfig(
        stream=sys.stderr,
        level=os.environ.get("AGENTIC_MCP_LOG_LEVEL", "WARNING").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    build_server().run("stdio")
