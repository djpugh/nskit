"""Compatibility helper for constructing a synchronous ``GhApi``.

ghapi 2.0 made operation calls asynchronous by default, so
``GhApi().licenses.get(...)`` returns a coroutine rather than a response. Code
written against 1.x fails with errors like ``'coroutine' object has no attribute
'body'``. The same release added a ``sync`` constructor flag selecting a
synchronous transport (``SyncOpFunc`` rather than the async ``OpFunc``).

nskit makes a handful of sequential GitHub calls from synchronous code paths --
recipe rendering, repo bootstrapping, backend lookups. Async buys nothing there
and would force ``await`` through every caller and into the ``RepoClient``
interface, so this opts into the synchronous transport instead.

``sync`` does not exist on ghapi 1.x. That version does accept arbitrary keyword
arguments, but they are not necessarily inert, so the flag is passed only when
the installed version actually declares it. That keeps this working across both
majors while ``ghapi`` remains unpinned.

Pagination needs the same treatment separately: on 2.0 to 2.1.17, ``ghapi.all.paged``
is an async generator function *regardless* of the client's transport, so iterating
it raises ``'async_generator' object is not iterable`` even against a sync client;
those releases export ``sync_paged`` instead. 2.1.18 removed both functions and gave
each operation a ``pages()`` method. See :func:`paged`.

Errors changed too. ghapi 1.x raises fastcore's status-specific subclasses of
``urllib.error.HTTPError`` (``HTTP404NotFoundError`` and so on), with the status in
``code``. ghapi 2.x raises a single ``APIError`` with the status in ``status_code``,
so ``except HTTP404NotFoundError`` never matches. Use :func:`call_or_none` for
"missing is not an error" lookups and :func:`http_status` to inspect any other
status.
"""

from __future__ import annotations

import inspect
from functools import lru_cache
from typing import Any, Callable, Optional
from urllib.error import HTTPError

try:
    # ghapi.core re-exports APIError on every 2.x release; the defining package moved
    # from fastspec to fasttransport in 2.1.3.
    from ghapi.core import APIError
except ImportError:  # ghapi 1.x, or ghapi not installed
    APIError = None

#: Exceptions ghapi raises for an HTTP error response on the installed version.
GH_API_ERRORS: tuple[type[Exception], ...] = (HTTPError,) if APIError is None else (HTTPError, APIError)


@lru_cache(maxsize=1)
def supports_sync_flag() -> bool:
    """Whether the installed ghapi accepts the ``sync`` constructor flag.

    Cached: the answer cannot change within a process, and this is called on
    every client construction.
    """
    from ghapi.all import GhApi

    return "sync" in inspect.signature(GhApi.__init__).parameters


def sync_ghapi(**kwargs: Any):
    """Return a ``GhApi`` whose operations are called synchronously.

    Args:
        **kwargs: Passed through to ``GhApi`` (``token``, ``gh_host``, ...).

    Returns:
        A ``GhApi`` instance that returns responses rather than coroutines.
    """
    from ghapi.all import GhApi

    if supports_sync_flag():
        kwargs.setdefault("sync", True)
    return GhApi(**kwargs)


@lru_cache(maxsize=1)
def _pager() -> Any:
    """Resolve the module-level synchronous pager of a ghapi without ``op.pages()``.

    On 2.0 to 2.1.17 that is ``sync_paged``; ``paged`` there is an async generator
    function and cannot be iterated. On 1.x, ``paged`` is already synchronous and
    ``sync_paged`` does not exist.
    """
    import ghapi.all

    return getattr(ghapi.all, "sync_paged", None) or ghapi.all.paged


def paged(oper: Any, *args: Any, **kwargs: Any) -> Any:
    """Iterate the pages of a paginated ghapi operation.

    Uses the operation's own ``pages()`` method where it has one (ghapi 2.1.18+,
    which removed the module-level pagers), and otherwise the pager from
    :func:`_pager`.

    Args:
        oper: The ghapi operation to page, e.g. ``api.repos.list_for_org``.
        *args: Positional arguments for the operation.
        **kwargs: Keyword arguments for the operation, e.g. ``per_page``.

    Returns:
        An iterator over pages of results.
    """
    pages = getattr(oper, "pages", None)
    if callable(pages):
        return pages(*args, **kwargs)
    return _pager()(oper, *args, **kwargs)


def http_status(error: BaseException) -> Optional[int]:
    """Return the HTTP status code of a ghapi error, or ``None`` if it has none.

    Reads ``code`` from fastcore/urllib errors (ghapi 1.x) and ``status_code`` from
    ``APIError`` (ghapi 2.x). ``APIError`` also has a ``code`` attribute, but it holds
    a provider error code, not the HTTP status.
    """
    if isinstance(error, HTTPError):
        return error.code
    return getattr(error, "status_code", None)


def call_or_none(oper: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Call a ghapi operation, returning ``None`` if GitHub responds 404 Not Found.

    Every other error, including 401 and 403, propagates unchanged, so a bad token
    is never mistaken for a missing resource.

    Args:
        oper: The ghapi operation to call, e.g. ``api.repos.get``.
        *args: Positional arguments for the operation.
        **kwargs: Keyword arguments for the operation.

    Returns:
        The operation's response, or ``None`` on a 404.
    """
    try:
        return oper(*args, **kwargs)
    except GH_API_ERRORS as e:
        if http_status(e) == 404:
            return None
        raise
