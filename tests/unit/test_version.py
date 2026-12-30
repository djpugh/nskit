import os
import subprocess  # nosec B404
import sys
import unittest
from pathlib import Path

import nskit

SOURCE_PATH = Path(__file__).resolve().parents[2] / "src"


def _import_version(setup: str) -> str:
    """Import nskit in a fresh interpreter after ``setup`` and return its version."""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SOURCE_PATH)
    code = f"import sys, types; {setup}; import nskit; print(nskit.__version__)"
    return subprocess.check_output([sys.executable, "-c", code], env=env, text=True).strip()  # nosec B603


class VersionTestCase(unittest.TestCase):
    def test_version_is_a_non_empty_string(self):
        self.assertIsInstance(nskit.__version__, str)
        self.assertTrue(nskit.__version__)

    def test_missing_generated_version_uses_fallback(self):
        self.assertEqual(_import_version("sys.modules['nskit._version'] = None"), "0.0.0")

    def test_generated_version_is_used(self):
        setup = (
            "module = types.ModuleType('nskit._version'); "
            "module.__version__ = '1.2.3'; "
            "sys.modules['nskit._version'] = module"
        )
        self.assertEqual(_import_version(setup), "1.2.3")
