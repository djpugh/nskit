"""Provide a JSON Load/Dump API consistent with stdlib JSON."""

import json as _json
from typing import Any, Callable, Optional, TextIO

# Compact separators keep the output identical to the previous orjson-based implementation.
_COMPACT_SEPARATORS = (",", ":")


def loads(s: str, **kwargs):
    """Load JSON from string."""
    return _json.loads(s, **kwargs)


def dumps(data: Any, /, default: Optional[Callable[[Any], Any]] = None, **kwargs):
    """Dump JSON to string (compact by default)."""
    kwargs.setdefault("separators", _COMPACT_SEPARATORS)
    return _json.dumps(data, default=default, **kwargs)


def load(fp: TextIO, **kwargs):
    """Load JSON from file."""
    return loads(fp.read(), **kwargs)


def dump(data: Any, f: TextIO, /, default: Optional[Callable[[Any], Any]] = None, **kwargs):
    """Dump JSON to file (compact by default)."""
    f.write(dumps(data, default=default, **kwargs))
