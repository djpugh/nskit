import importlib
import sys
import types
import unittest

import nskit

_MISSING = object()


class VersionTestCase(unittest.TestCase):
    def _version_with(self, version_module):
        """Re-run ``nskit/__init__.py`` with ``nskit._version`` replaced, and return the version.

        ``None`` in ``sys.modules`` makes the import raise ``ImportError``, as it does in an
        unbuilt checkout. The original module and ``nskit.__version__`` are restored afterwards.
        """
        original = sys.modules.get("nskit._version", _MISSING)

        def restore():
            if original is _MISSING:
                sys.modules.pop("nskit._version", None)
            else:
                sys.modules["nskit._version"] = original
            importlib.reload(nskit)

        self.addCleanup(restore)
        sys.modules["nskit._version"] = version_module
        return importlib.reload(nskit).__version__

    def test_version_is_a_non_empty_string(self):
        self.assertIsInstance(nskit.__version__, str)
        self.assertTrue(nskit.__version__)

    def test_missing_generated_version_uses_fallback(self):
        self.assertEqual(self._version_with(None), "0.0.0")

    def test_generated_version_is_used(self):
        version_module = types.ModuleType("nskit._version")
        version_module.__version__ = "1.2.3"
        self.assertEqual(self._version_with(version_module), "1.2.3")
