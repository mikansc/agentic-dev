"""Required settings for test runs (feature 012). Import before anything that builds the app.

Shared with the mcp-server integration tests, which import the backend app too. `setdefault` keeps
values exported by the developer (e.g. AGENTIC_TEST_DATABASE_URL runs) untouched.
"""

import logging
import os

PUBLIC_URL = "http://testserver"
ROOT_ADMIN_EMAIL = "root@example.com"
GITHUB_CLIENT_ID = "Iv23test"
GITHUB_CLIENT_SECRET = "test-secret"
GITHUB_APP_SLUG = "agentic-dev-test"
# Fixed so encrypted values are stable within a run; never used outside tests.
TOKEN_ENCRYPTION_KEY = "rf0cGPJwGvNL3WNBqqEI7wYDMg9KkY7bYiIphbe9AyE="

TEST_ENV = {
    "AGENTIC_PUBLIC_URL": PUBLIC_URL,
    "AGENTIC_ROOT_ADMIN_EMAIL": ROOT_ADMIN_EMAIL,
    "AGENTIC_GITHUB_CLIENT_ID": GITHUB_CLIENT_ID,
    "AGENTIC_GITHUB_CLIENT_SECRET": GITHUB_CLIENT_SECRET,
    "AGENTIC_GITHUB_APP_SLUG": GITHUB_APP_SLUG,
    "AGENTIC_TOKEN_ENCRYPTION_KEY": TOKEN_ENCRYPTION_KEY,
}

for _key, _value in TEST_ENV.items():
    os.environ.setdefault(_key, _value)

# Building the app builds the MCP server, whose logging.basicConfig() installs a RichHandler on the root logger:
# it would render every INFO record of the run (each TestClient request logs one), which pytest already captures
# for the failure reports. A root handler of our own makes that basicConfig a no-op; the root keeps the INFO level
# basicConfig would have set, so the captured records stay the same.
_root_logger = logging.getLogger()
if not _root_logger.handlers:
    _root_logger.addHandler(logging.NullHandler())
    _root_logger.setLevel(logging.INFO)
