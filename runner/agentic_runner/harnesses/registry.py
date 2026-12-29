"""Registry of supported CLI harness adapters and PATH-based auto-detection."""

from agentic_runner.harnesses.agy import AgyAdapter
from agentic_runner.harnesses.base import HarnessAdapter
from agentic_runner.harnesses.claude import ClaudeAdapter
from agentic_runner.harnesses.codex import CodexAdapter

HARNESS_ADAPTERS: dict[str, HarnessAdapter] = {
    "claude": ClaudeAdapter(),
    "agy": AgyAdapter(),
    "codex": CodexAdapter(),
}

# Effort levels each registered harness accepts, in canonical order (D10).
HARNESS_EFFORT_LEVELS: dict[str, tuple[str, ...]] = {
    harness_id: adapter.effort_levels for harness_id, adapter in HARNESS_ADAPTERS.items()
}


def get_adapter(harness_id: str) -> HarnessAdapter:
    """Return the registered `HarnessAdapter` for `harness_id`, or raise `ValueError`."""
    adapter = HARNESS_ADAPTERS.get(harness_id)
    if adapter is None:
        supported = ", ".join(sorted(HARNESS_ADAPTERS))
        raise ValueError(f"Unknown CLI harness {harness_id!r} (supported: {supported})")
    return adapter


def detect_available_harnesses() -> list[str]:
    """Return a sorted list of harness IDs whose CLI binaries are available on `PATH`."""
    return sorted(adapter.id for adapter in HARNESS_ADAPTERS.values() if adapter.is_available())
