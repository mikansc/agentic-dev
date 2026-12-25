"""Discovers the skills a Claude Code agent could see in a worktree (epic 1cc2aba3, D7, D13).

A skill is a folder with a `SKILL.md`, under a `.claude/skills/` directory of the worktree, of any of its
parents up to the repository root, nested inside it, or of the user's home. Each skill answers to its folder
name and to the `name:` of its frontmatter (D13).
"""

import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

SKILLS_SUBPATH = Path(".claude") / "skills"
# Names that reach the command line (`Skill(<name>)`, `skillOverrides`): anything else is ignored (D15).
SKILL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
# Folders the nested scan never enters: vendored or generated trees only slow it down (D12).
PRUNED_DIRS = frozenset({".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".tox"})
MAX_SCAN_DIRS = 20000
_FRONTMATTER_NAME_RE = re.compile(r"^name:\s*['\"]?([^'\"\n]+?)['\"]?\s*$", re.MULTILINE)


@dataclass(frozen=True)
class DiscoveredSkill:
    """A skill found on disk: its folder name and the name its frontmatter declares, if any."""

    folder: str
    declared: str | None = None

    @property
    def names(self) -> tuple[str, ...]:
        return (self.folder,) if not self.declared or self.declared == self.folder else (self.folder, self.declared)


def _declared_name(skill_file: Path) -> str | None:
    try:
        head = skill_file.read_text(encoding="utf-8", errors="replace")[:4096]
    except OSError:
        return None
    if not head.startswith("---"):
        return None
    end = head.find("\n---", 3)
    match = _FRONTMATTER_NAME_RE.search(head[3:end] if end != -1 else head[3:])
    return match.group(1).strip() if match else None


def _skills_in(skills_dir: Path) -> list[DiscoveredSkill]:
    found: list[DiscoveredSkill] = []
    try:
        entries = sorted(skills_dir.iterdir())
    except OSError:
        return found
    for entry in entries:
        skill_file = entry / "SKILL.md"
        if entry.is_dir() and skill_file.is_file():
            found.append(DiscoveredSkill(entry.name, _declared_name(skill_file)))
    return found


def _repository_root(cwd: Path) -> Path:
    for candidate in (cwd, *cwd.parents):
        if (candidate / ".git").exists():
            return candidate
    return cwd


def _skills_dirs(cwd: Path, home: Path | None) -> Iterable[Path]:
    root = _repository_root(cwd)
    seen: set[Path] = set()

    def add(path: Path) -> Iterable[Path]:
        resolved = path.resolve()
        if resolved not in seen and path.is_dir():
            seen.add(resolved)
            yield path

    # The worktree and its parents up to the repository root.
    for directory in (cwd, *cwd.parents):
        yield from add(directory / SKILLS_SUBPATH)
        if directory == root:
            break
    # Nested ones, below the worktree.
    visited = 0
    for current, dirs, _ in os.walk(cwd):
        dirs[:] = sorted(d for d in dirs if d not in PRUNED_DIRS)
        visited += 1
        if visited > MAX_SCAN_DIRS:
            break
        if Path(current) != cwd:
            yield from add(Path(current) / SKILLS_SUBPATH)
    if home is not None:
        yield from add(home / SKILLS_SUBPATH)


def discover_skills(cwd: Path, home: Path | None = None) -> list[DiscoveredSkill]:
    """The skills visible from `cwd`: the worktree, its parents up to the repository root, nested ones and
    `~/.claude/skills` (`home`, defaulting to the user's). A folder name found twice is listed once."""
    home = Path.home() if home is None else home
    skills: dict[str, DiscoveredSkill] = {}
    for skills_dir in _skills_dirs(cwd, home):
        for skill in _skills_in(skills_dir):
            skills.setdefault(skill.folder, skill)
    return list(skills.values())


@dataclass(frozen=True)
class SkillRule:
    """What a restricted step does with the skills: `disable_all` when none is listed, else the discovered ones
    that are not listed (`disabled`) and the listed ones that exist nowhere (`missing`)."""

    disable_all: bool
    disabled: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()


def build_skill_rule(listed: Iterable[str], discovered: Iterable[DiscoveredSkill]) -> SkillRule:
    wanted = [name for name in dict.fromkeys(str(n).strip() for n in listed) if name]
    if not wanted:
        return SkillRule(disable_all=True)
    skills = list(discovered)
    known = {name for skill in skills for name in skill.names}
    missing = tuple(name for name in wanted if name not in known)
    disabled = tuple(
        dict.fromkeys(
            name
            for skill in skills
            if not any(name in wanted for name in skill.names)
            for name in skill.names
            if SKILL_NAME_RE.match(name)
        )
    )
    return SkillRule(disable_all=False, disabled=disabled, missing=missing)
