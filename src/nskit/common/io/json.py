"""Provide a JSON Load/Dump API consistent with stdlib JSON."""

import json as _json
import warnings
from typing import Any, Callable, Optional, TextIO

# Compact separators keep the output identical to the previous orjson-based implementation.
_COMPACT_SEPARATORS = (",", ":")


def loads(s: str, **kwargs):
    """Load JSON from string."""
    return _json.loads(s, **kwargs)


def dumps(data: Any, /, default: Optional[Callable[[Any], Any]] = None, option: Optional[int] = None, **kwargs):
    """Dump JSON to string (compact by default).

    ``option`` was an orjson-specific flag and is deprecated. It is ignored; use stdlib
    ``json.dumps`` keyword arguments (e.g. ``indent``, ``sort_keys``) instead.
    """
    if option is not None:
        warnings.warn(
            "The orjson-specific 'option' argument is deprecated and ignored; nskit.common.io.json now uses stdlib json. "
            "Use stdlib keyword arguments such as indent or sort_keys instead.",
            DeprecationWarning,
            stacklevel=2,
        )
    kwargs.setdefault("separators", _COMPACT_SEPARATORS)
    return _json.dumps(data, default=default, **kwargs)


def load(fp: TextIO, **kwargs):
    """Load JSON from file."""
    return loads(fp.read(), **kwargs)


def dump(
    data: Any, f: TextIO, /, default: Optional[Callable[[Any], Any]] = None, option: Optional[int] = None, **kwargs
):
    """Dump JSON to file (compact by default). ``option`` is deprecated and ignored, see :func:`dumps`."""
    if option is not None:
        warnings.warn(
            "The orjson-specific 'option' argument is deprecated and ignored; nskit.common.io.json now uses stdlib json. "
            "Use stdlib keyword arguments such as indent or sort_keys instead.",
            DeprecationWarning,
            stacklevel=2,
        )
    f.write(dumps(data, default=default, **kwargs))
