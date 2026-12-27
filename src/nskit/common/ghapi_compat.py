"""Compatibility helpers for the optional ghapi client.

Older ghapi releases are synchronous and do not accept a ``sync`` argument. Newer
releases default to asynchronous endpoint methods, so the synchronous mode must
be requested explicitly.
"""
from inspect import signature
from typing import Any, Dict


def ghapi_sync_kwargs(client_cls: Any) -> Dict[str, bool]:
    """Return keyword arguments that keep a ghapi client synchronous."""
    try:
        supports_sync = 'sync' in signature(client_cls).parameters
    except (TypeError, ValueError):
        supports_sync = False
    if supports_sync:
        return {'sync': True}
    return {}
