"""Argument validation shared by the local (fs / shell / document / web) tools.

Tool handlers receive model-generated JSON.  The agent loop only catches
``CwError``: any other exception raised out of a handler aborts the whole turn
and leaves the run dispatching.  Wrapping every handler converts malformed
arguments (wrong type, missing key, unreadable path) into ``Invalid`` while
leaving deliberate ``CwError``s untouched.
"""

from __future__ import annotations

import functools
from typing import Any, Callable, Dict

from cw_core.errors import CwError, Invalid

_ARGUMENT_ERRORS = (
    KeyError,
    IndexError,
    LookupError,
    TypeError,
    ValueError,
    ArithmeticError,
    UnicodeError,
    OSError,
)


def valid_args(handler: Callable[[Dict[str, Any], Any], Dict[str, Any]]):
    """Convert non-``CwError`` argument/handler failures into ``Invalid``."""

    @functools.wraps(handler)
    def wrapper(args: Dict[str, Any], ctx: Any) -> Dict[str, Any]:
        if not isinstance(args, dict):
            raise Invalid("tool arguments must be a JSON object")
        try:
            return handler(args, ctx)
        except CwError:
            raise
        except _ARGUMENT_ERRORS as exc:
            raise Invalid(f"invalid tool arguments: {exc}") from exc

    return wrapper
