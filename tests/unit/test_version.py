import os
from pathlib import Path
import subprocess  # nosec B404
import sys
import unittest

import nskit


class VersionTestCase(unittest.TestCase):

    def test_version_is_a_non_empty_string(self):
        self.assertIsInstance(nskit.__version__, str)
        self.assertTrue(nskit.__version__)

    def test_missing_generated_version_uses_fallback(self):
        source_path = Path(__file__).resolve().parents[2]/'src'
        env = os.environ.copy()
        env['PYTHONPATH'] = str(source_path)
        code = (
            "import sys; "
            "sys.modules['nskit._version'] = None; "
            "import nskit; "
            "print(nskit.__version__)"
        )
        output = subprocess.check_output(  # nosec B603
            [sys.executable, '-c', code],
            env=env,
            text=True
        )
        self.assertEqual(output.strip(), '0.0.0')

    def test_generated_version_is_used(self):
        source_path = Path(__file__).resolve().parents[2]/'src'
        env = os.environ.copy()
        env['PYTHONPATH'] = str(source_path)
        code = (
            "import sys, types; "
            "module = types.ModuleType('nskit._version'); "
            "module.__version__ = '1.2.3'; "
            "sys.modules['nskit._version'] = module; "
            "import nskit; "
            "print(nskit.__version__)"
        )
        output = subprocess.check_output(  # nosec B603
            [sys.executable, '-c', code],
            env=env,
            text=True
        )
        self.assertEqual(output.strip(), '1.2.3')
