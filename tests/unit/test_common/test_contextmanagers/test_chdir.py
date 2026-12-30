import tempfile
import unittest
from pathlib import Path

from nskit.common.contextmanagers import ChDir


class ChDirTestCase(unittest.TestCase):
    def test_tempdir(self):
        start_dir = Path.cwd()
        with ChDir() as d:
            intermediate_dir = Path.cwd()
            self.assertTrue(Path(d).parts[-1].startswith(tempfile.gettempprefix()))
            self.assertIn(tempfile.gettempdir(), str(d))
        self.assertEqual(Path.cwd(), start_dir)
        self.assertNotEqual(Path.cwd(), intermediate_dir)

    def test_not_tempdir(self):
        with tempfile.TemporaryDirectory() as td:
            start_dir = Path.cwd()
            with ChDir(Path(td) / "test_dir"):
                intermediate_dir = Path.cwd()
                self.assertEqual(str(intermediate_dir.parts[-1]), "test_dir")
                self.assertEqual((Path(td) / "test_dir").resolve(), intermediate_dir.resolve())
            self.assertEqual(Path.cwd(), start_dir)
            self.assertNotEqual(Path.cwd(), intermediate_dir)

    def test_tempdir_is_removed(self):
        with ChDir() as temp_dir:
            temp_path = Path(temp_dir)
            self.assertTrue(temp_path.exists())
        self.assertFalse(temp_path.exists())

    def test_target_dir_parents_are_created(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "a" / "b"
            with ChDir(target):
                self.assertEqual(Path.cwd(), target.resolve())
            self.assertTrue(target.exists())
