"""Unit tests for the ghapi sync-transport compatibility helper."""

from __future__ import annotations

import inspect
import re
import unittest
from importlib.metadata import version
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from packaging.version import Version

import nskit
from nskit.common import ghapi_compat
from nskit.common.ghapi_compat import (
    GH_API_ERRORS,
    APIError,
    call_or_none,
    http_status,
    paged,
    supports_sync_flag,
    sync_ghapi,
)


class TestSupportsSyncFlag(unittest.TestCase):
    """Detection of the ghapi 2.x ``sync`` constructor flag."""

    def setUp(self) -> None:
        """Clear the cache so each test sees a fresh detection."""
        supports_sync_flag.cache_clear()
        self.addCleanup(supports_sync_flag.cache_clear)

    def test_detects_flag_when_declared(self) -> None:
        """A constructor declaring ``sync`` is detected."""

        class FakeGhApi:
            def __init__(self, token=None, sync=False):  # noqa: ARG002
                pass

        with patch("ghapi.all.GhApi", FakeGhApi):
            self.assertTrue(supports_sync_flag())

    def test_detects_absence_on_1x_signature(self) -> None:
        """A 1.x-style constructor without ``sync`` is detected as unsupported.

        1.x accepts ``**kwargs``, so the flag must not be inferred from the
        call succeeding -- only from the signature declaring it.
        """

        class FakeGhApi:
            def __init__(self, token=None, **kwargs):  # noqa: ARG002
                pass

        with patch("ghapi.all.GhApi", FakeGhApi):
            self.assertFalse(supports_sync_flag())

    def test_result_is_cached(self) -> None:
        """Detection runs once per process."""
        with patch.object(ghapi_compat.inspect, "signature", wraps=inspect.signature) as sig:
            supports_sync_flag()
            supports_sync_flag()
        self.assertEqual(sig.call_count, 1)


class TestSyncGhApi(unittest.TestCase):
    """Construction of a synchronous client."""

    def setUp(self) -> None:
        """Clear the cache so each test controls the detected version."""
        supports_sync_flag.cache_clear()
        self.addCleanup(supports_sync_flag.cache_clear)

    def test_passes_sync_on_2x(self) -> None:
        """``sync=True`` is passed when the constructor declares it."""
        captured = {}

        class FakeGhApi:
            def __init__(self, token=None, sync=False):
                captured["token"] = token
                captured["sync"] = sync

        with patch("ghapi.all.GhApi", FakeGhApi):
            sync_ghapi(token="t")
        self.assertEqual(captured, {"token": "t", "sync": True})

    def test_omits_sync_on_1x(self) -> None:
        """``sync`` is not passed to a version that does not declare it.

        Passing an unknown keyword to 1.x is not guaranteed to be inert, so it
        is withheld rather than relied upon.
        """
        captured = {}

        class FakeGhApi:
            def __init__(self, token=None, **kwargs):
                captured["token"] = token
                captured["kwargs"] = kwargs

        with patch("ghapi.all.GhApi", FakeGhApi):
            sync_ghapi(token="t")
        self.assertEqual(captured, {"token": "t", "kwargs": {}})

    def test_caller_can_override_sync(self) -> None:
        """An explicit ``sync`` from the caller wins."""
        captured = {}

        class FakeGhApi:
            def __init__(self, sync=False):
                captured["sync"] = sync

        with patch("ghapi.all.GhApi", FakeGhApi):
            sync_ghapi(sync=False)
        self.assertFalse(captured["sync"])

    def test_other_kwargs_pass_through(self) -> None:
        """Unrelated keyword arguments reach the constructor untouched."""
        captured = {}

        class FakeGhApi:
            def __init__(self, token=None, gh_host=None, sync=False):
                captured.update(token=token, gh_host=gh_host, sync=sync)

        with patch("ghapi.all.GhApi", FakeGhApi):
            sync_ghapi(token="t", gh_host="https://ghe.example.com")
        self.assertEqual(captured["gh_host"], "https://ghe.example.com")


def _http_error(status: int) -> HTTPError:
    """The urllib base class fastcore's typed errors (ghapi 1.x) derive from."""
    return HTTPError("https://api.github.com/test", status, "GitHub error", {}, None)


def _errors(status: int) -> dict[str, Exception]:
    """The error each ghapi major raises for ``status``; 2.x only when installed."""
    errors: dict[str, Exception] = {"ghapi 1.x": _http_error(status)}
    if APIError is not None:
        errors["ghapi 2.x"] = APIError("GitHub error", status_code=status)
    return errors


class TestApiErrors(unittest.TestCase):
    """The installed ghapi's HTTP error types."""

    def test_includes_api_error_on_2x(self) -> None:
        """ghapi 2.x raises APIError, so it must be caught alongside fastcore's errors."""
        self.assertIn(HTTPError, GH_API_ERRORS)
        if Version(version("ghapi")).major >= 2:
            self.assertIsNotNone(APIError)
            self.assertIn(APIError, GH_API_ERRORS)


class TestHttpStatus(unittest.TestCase):
    """Reading the status from either error family."""

    def test_reads_status_from_each_family(self) -> None:
        """1.x keeps the status in ``code`` and 2.x in ``status_code``."""
        for label, error in _errors(404).items():
            with self.subTest(label):
                self.assertEqual(http_status(error), 404)

    @unittest.skipIf(APIError is None, "ghapi 2.x not installed")
    def test_ignores_api_error_provider_code(self) -> None:
        """APIError's ``code`` is a provider error code, not the HTTP status."""
        self.assertIsNone(http_status(APIError("boom", code="rate_limited")))

    def test_non_http_errors_have_no_status(self) -> None:
        """A network failure carries no status."""
        self.assertIsNone(http_status(ConnectionError("reset")))


class TestCallOrNone(unittest.TestCase):
    """Treating 404 as a missing resource."""

    def test_returns_the_response(self) -> None:
        """Arguments are forwarded and the response returned."""
        oper = MagicMock(return_value={"name": "repo"})
        self.assertEqual(call_or_none(oper, "acme", "repo", ref="main"), {"name": "repo"})
        oper.assert_called_once_with("acme", "repo", ref="main")

    def test_not_found_returns_none(self) -> None:
        """A 404 from either ghapi major returns None."""
        for label, error in _errors(404).items():
            with self.subTest(label):
                self.assertIsNone(call_or_none(MagicMock(side_effect=error)))

    def test_other_statuses_propagate(self) -> None:
        """Auth, conflict and server errors are raised, not reported as missing."""
        for status in (401, 403, 409, 500):
            for label, error in _errors(status).items():
                with self.subTest(label, status=status):
                    with self.assertRaises(type(error)):
                        call_or_none(MagicMock(side_effect=error))

    def test_unrelated_errors_propagate(self) -> None:
        """Only ghapi HTTP errors are inspected."""
        with self.assertRaises(ConnectionError):
            call_or_none(MagicMock(side_effect=ConnectionError("reset")))


class TestPaged(unittest.TestCase):
    """Selection of the synchronous pager."""

    def setUp(self) -> None:
        """Clear the cache so each test controls the resolved pager."""
        ghapi_compat._pager.cache_clear()
        self.addCleanup(ghapi_compat._pager.cache_clear)

    def test_uses_the_operations_own_pages_method(self) -> None:
        """On 2.1.18+, which removed the module-level pagers, ``op.pages()`` is used."""

        class Operation:
            def __init__(self) -> None:
                self.calls = []

            def pages(self, *args, **kwargs):
                self.calls.append((args, kwargs))
                return iter([["a"], ["b"]])

        def module_pager(oper, *args, **kwargs):  # pragma: no cover - must not run
            raise AssertionError("a module-level pager must not be used when op.pages() exists")

        oper = Operation()
        with (
            patch("ghapi.all.sync_paged", module_pager, create=True),
            patch("ghapi.all.paged", module_pager, create=True),
        ):
            pages = list(paged(oper, "org", per_page=100))
        self.assertEqual(pages, [["a"], ["b"]])
        self.assertEqual(oper.calls, [(("org",), {"per_page": 100})])

    def test_prefers_sync_paged_when_available(self) -> None:
        """On 2.0 to 2.1.17, ``sync_paged`` is used rather than the async ``paged``."""
        calls = []

        def fake_sync_paged(oper, *args, **kwargs):
            calls.append((oper, args, kwargs))
            return iter([["a"], ["b"]])

        def fake_paged(oper, *args, **kwargs):  # pragma: no cover - must not run
            raise AssertionError("the async paged() must not be used")

        with (
            patch("ghapi.all.sync_paged", fake_sync_paged, create=True),
            patch("ghapi.all.paged", fake_paged, create=True),
        ):
            pages = list(paged("oper", "org", per_page=100))
        self.assertEqual(pages, [["a"], ["b"]])
        self.assertEqual(calls, [("oper", ("org",), {"per_page": 100})])

    def test_falls_back_to_paged_on_1x(self) -> None:
        """On 1.x there is no ``sync_paged``; ``paged`` is already synchronous."""
        calls = []

        def fake_paged(oper, *args, **kwargs):
            calls.append((oper, args, kwargs))
            return iter([["a"]])

        with patch("ghapi.all.sync_paged", None, create=True), patch("ghapi.all.paged", fake_paged, create=True):
            pages = list(paged("oper", "org"))
        self.assertEqual(pages, [["a"]])
        self.assertEqual(calls, [("oper", ("org",), {})])

    def test_real_operation_pages_synchronously(self) -> None:
        """Against the installed library, paging a real operation is not async.

        This is the actual regression on ghapi 2.0 to 2.1.17, where ``paged`` is an
        async generator function even for a synchronous client, so iterating it
        raises ``'async_generator' object is not iterable``. On 2.1.18 the
        module-level pagers are gone. Paging is lazy, so no request is made.
        """
        pages = paged(sync_ghapi().repos.list_releases, "owner", "repo", per_page=1)
        self.assertFalse(inspect.isasyncgen(pages))
        self.assertTrue(hasattr(pages, "__next__") or hasattr(pages, "__iter__"))


class TestNoDirectGhapiUse(unittest.TestCase):
    """No source file uses ``GhApi`` or ``paged`` from ghapi directly.

    Direct use silently gets the asynchronous form on ghapi 2.x, and the failure
    surfaces far from the cause (``'coroutine' object has no attribute ...``,
    ``'async_generator' object is not iterable``). This guard means a new call
    site cannot reintroduce that.
    """

    def test_all_construction_goes_through_the_helper(self) -> None:
        """``GhApi(`` appears nowhere in src except the compat helper itself."""
        src = Path(nskit.__file__).parent
        offenders = []
        for path in src.rglob("*.py"):
            if path.name == "ghapi_compat.py":
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if re.search(r"\bGhApi\s*\(", line):
                    offenders.append(f"{path.relative_to(src)}:{number}")
        self.assertFalse(
            offenders,
            f"construct clients via nskit.common.ghapi_compat.sync_ghapi instead of GhApi() directly: {offenders}",
        )

    def test_paged_is_not_imported_from_ghapi(self) -> None:
        """``paged`` is imported from the compat helper, not from ghapi."""
        src = Path(nskit.__file__).parent
        offenders = []
        for path in src.rglob("*.py"):
            if path.name == "ghapi_compat.py":
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if re.match(r"\s*from ghapi[\w.]* import .*\bpaged\b", line):
                    offenders.append(f"{path.relative_to(src)}:{number}")
        self.assertFalse(
            offenders,
            f"import paged from nskit.common.ghapi_compat instead of ghapi: {offenders}",
        )


class TestInstalledGhapiIsSynchronous(unittest.TestCase):
    """The helper yields a synchronous client against the installed ghapi.

    Unlike the tests above, this exercises the real library, so it catches the
    actual regression: a client whose operations return coroutines.
    """

    def test_operations_are_not_coroutine_functions(self) -> None:
        """A real client's operations are callable synchronously."""
        api = sync_ghapi()
        self.assertFalse(
            inspect.iscoroutinefunction(api.licenses.get.__call__),
            "ghapi operations are async; the sync transport was not selected",
        )


if __name__ == "__main__":
    unittest.main()
