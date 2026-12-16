"""Options of `.gitignore` and license for a new repository, with a 24h cache and an embedded fallback.

GitHub's catalog endpoints are anonymous: no token is needed and the lists stay current without a deploy
(RF-02, D5). A failure (network, 5xx, rate limit or an unexpected body) is not an error to the caller: the
curated fallback is served instead. Successful answers are cached for 24 hours; the fallback is cached for a
short window, so an outage does not make every page load call GitHub again but a recovered API is picked up
within minutes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.models.mixins import utcnow
from app.schemas.github import GitHubLicenseOption, GitHubRepoOptions
from app.services.errors import GitHubUnavailableError
from app.services.github_client import get_github_client

logger = logging.getLogger(__name__)

CACHE_TTL = timedelta(hours=24)
FALLBACK_TTL = timedelta(minutes=5)

# Curated enough for the common stacks; the live GitHub list wins whenever it is reachable (D21).
FALLBACK_GITIGNORE_TEMPLATES: tuple[str, ...] = (
    "C",
    "C++",
    "CSharp",
    "Go",
    "Java",
    "JavaScript",
    "Kotlin",
    "Node",
    "Python",
    "Ruby",
    "Rust",
    "Swift",
    "TypeScript",
    "Unity",
    "VisualStudio",
    "Vim",
    "macOS",
    "Windows",
)

FALLBACK_LICENSES: tuple[GitHubLicenseOption, ...] = (
    GitHubLicenseOption(
        key="mit", name="MIT License", spdx_id="MIT", url="https://api.github.com/licenses/mit"
    ),
    GitHubLicenseOption(
        key="apache-2.0",
        name="Apache License 2.0",
        spdx_id="Apache-2.0",
        url="https://api.github.com/licenses/apache-2.0",
    ),
    GitHubLicenseOption(
        key="gpl-3.0",
        name="GNU General Public License v3.0",
        spdx_id="GPL-3.0",
        url="https://api.github.com/licenses/gpl-3.0",
    ),
    GitHubLicenseOption(
        key="lgpl-3.0",
        name="GNU Lesser General Public License v3.0",
        spdx_id="LGPL-3.0",
        url="https://api.github.com/licenses/lgpl-3.0",
    ),
    GitHubLicenseOption(
        key="agpl-3.0",
        name="GNU Affero General Public License v3.0",
        spdx_id="AGPL-3.0",
        url="https://api.github.com/licenses/agpl-3.0",
    ),
    GitHubLicenseOption(
        key="mpl-2.0",
        name="Mozilla Public License 2.0",
        spdx_id="MPL-2.0",
        url="https://api.github.com/licenses/mpl-2.0",
    ),
    GitHubLicenseOption(
        key="bsd-2-clause",
        name="BSD 2-Clause \"Simplified\" License",
        spdx_id="BSD-2-Clause",
        url="https://api.github.com/licenses/bsd-2-clause",
    ),
    GitHubLicenseOption(
        key="bsd-3-clause",
        name="BSD 3-Clause \"New\" or \"Revised\" License",
        spdx_id="BSD-3-Clause",
        url="https://api.github.com/licenses/bsd-3-clause",
    ),
    GitHubLicenseOption(
        key="epl-2.0",
        name="Eclipse Public License 2.0",
        spdx_id="EPL-2.0",
        url="https://api.github.com/licenses/epl-2.0",
    ),
    GitHubLicenseOption(
        key="unlicense",
        name="The Unlicense",
        spdx_id="Unlicense",
        url="https://api.github.com/licenses/unlicense",
    ),
)


@dataclass(frozen=True)
class _CachedOptions:
    options: GitHubRepoOptions
    expires_at: datetime


# Per process: the project runs a single worker (ADR-0009, ADR D5).
_cache: _CachedOptions | None = None


def clear_cache() -> None:
    """Drop the cached catalog (tests change the GitHub mocks within one process)."""
    global _cache
    _cache = None


def _fallback(now: datetime) -> GitHubRepoOptions:
    return GitHubRepoOptions(
        gitignore_templates=list(FALLBACK_GITIGNORE_TEMPLATES),
        licenses=list(FALLBACK_LICENSES),
        source="fallback",
        fetched_at=now,
    )


async def get_repo_options() -> GitHubRepoOptions:
    """The `.gitignore` and license options, from the cache, from GitHub or from the embedded fallback."""
    global _cache
    now = utcnow()
    cached = _cache
    if cached is not None and now < cached.expires_at:
        return cached.options

    client = get_github_client()
    try:
        templates = await client.list_gitignore_templates()
        licenses = await client.list_licenses()
    except GitHubUnavailableError as exc:
        logger.warning("GitHub repo options unavailable, serving the fallback: %s", exc)
        fallback = _fallback(now)
        _cache = _CachedOptions(options=fallback, expires_at=now + FALLBACK_TTL)
        return fallback

    options = GitHubRepoOptions(
        gitignore_templates=templates,
        licenses=[
            GitHubLicenseOption(key=item.key, name=item.name, spdx_id=item.spdx_id, url=item.url)
            for item in licenses
        ],
        source="github",
        fetched_at=now,
    )
    _cache = _CachedOptions(options=options, expires_at=now + CACHE_TTL)
    return options
