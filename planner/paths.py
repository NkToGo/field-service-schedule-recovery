"""Separate bundled simulation inputs from the dispatcher's files."""

from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
UI = PACKAGE / "ui"
# In a checkout cases sit beside planner. A wheel puts them inside planner.
ROOT = PACKAGE
if not (PACKAGE / "cases").is_dir() and (PACKAGE.parent / "pyproject.toml").is_file():
    ROOT = PACKAGE.parent


def data_root(root: Path) -> Path:
    if root == PACKAGE:
        return Path.home() / "Field Service Schedule Recovery"
    return root
