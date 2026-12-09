"""Conservative path normalisation used by workspace and file tools."""

from __future__ import annotations

import os
from pathlib import Path


def real(path: os.PathLike[str] | str) -> Path:
    return Path(os.path.realpath(os.path.expanduser(str(path))))


def is_within(child: os.PathLike[str] | str, parent: os.PathLike[str] | str) -> bool:
    child_real = real(child)
    parent_real = real(parent)
    try:
        child_real.relative_to(parent_real)
        return True
    except ValueError:
        return False


def same_or_nested(first: os.PathLike[str] | str, second: os.PathLike[str] | str) -> bool:
    return is_within(first, second) or is_within(second, first)
