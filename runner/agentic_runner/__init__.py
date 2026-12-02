from importlib.metadata import PackageNotFoundError, version as _dist_version
from pathlib import Path
import tomllib

PACKAGE_NAME = "agentic-runner"


def _resolve_version() -> str:
    """Return the package version from installed metadata, falling back to pyproject.toml."""
    try:
        return _dist_version(PACKAGE_NAME)
    except PackageNotFoundError:
        pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
        if pyproject.is_file():
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            project = data.get("project")
            if isinstance(project, dict) and isinstance(project.get("version"), str):
                return str(project["version"])
        return "0.0.0+unknown"


__version__ = _resolve_version()
