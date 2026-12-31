"""Requirement IDs cited by an epic's PRD (RF-12): the only ones a card may link manually."""

import re

# `RF-01`, `RNF-02`, `US-05`: same shape the technical agent cites in `requirement_refs`.
_REQUIREMENT_ID = re.compile(r"\b(?:RF|RNF|US)-\d+\b")


def detect_requirement_ids(prd: str | None) -> list[str]:
    """IDs `RF-n`, `RNF-n` and `US-n` found in `prd`, without repetition, in order of first appearance."""
    if not prd:
        return []
    return list(dict.fromkeys(_REQUIREMENT_ID.findall(prd)))
