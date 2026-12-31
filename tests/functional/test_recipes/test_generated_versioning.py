"""Generated projects must report their version and import cleanly.

The other recipe tests check which files are written. These import the generated code,
as an installed project would, and check what it does with the version PDM writes.
"""

import ast
import importlib
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path

import tomlkit
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from nskit.common.contextmanagers import ChDir
from nskit.recipes.python.api import APIRecipe
from nskit.recipes.python.package import PackageRecipe

_REPO = {
    "owner": "Joe Bloggs",
    "email": "joe.bloggs@test.com",
    "description": "Test",
    "url": "https://www.test.com",
}


@contextmanager
def _importable(root, top_level):
    """Make the generated ``src`` directory importable, as an install would, then undo it."""
    sys.path.insert(0, str(root / "src"))
    importlib.invalidate_caches()
    try:
        yield
    finally:
        sys.path.remove(str(root / "src"))
        for module in [m for m in sys.modules if m == top_level or m.startswith(f"{top_level}.")]:
            del sys.modules[module]


def _generate(recipe_cls, name):
    recipe_cls(name=name, repo=_REPO, post_hooks=[]).create()
    return Path.cwd() / name


class GeneratedPackageVersionTestCase(unittest.TestCase):
    def test_version_comes_from_the_file_pdm_writes(self):
        with ChDir():
            root = _generate(PackageRecipe, "acme-tools")
            # The format the generated pyproject's write_template produces.
            (root / "src/acme/tools/_version.py").write_text("__version__ = '1.2.3'")
            with _importable(root, "acme"):
                self.assertEqual(importlib.import_module("acme.tools").__version__, "1.2.3")

    def test_unbuilt_checkout_falls_back_to_0_0_0(self):
        """``_version.py`` is gitignored, so a fresh clone has none until it is installed."""
        with ChDir():
            root = _generate(PackageRecipe, "acme-tools")
            (root / "src/acme/tools/_version.py").unlink()
            with _importable(root, "acme"):
                self.assertEqual(importlib.import_module("acme.tools").__version__, "0.0.0")

    def test_mypy_ignores_the_missing_version_module_by_its_import_name(self):
        """The override must name the module mypy sees, or strict mypy fails on a fresh clone."""
        with ChDir():
            root = _generate(PackageRecipe, "acme-tools")
            pyproject = tomlkit.parse((root / "pyproject.toml").read_text())
        overrides = pyproject["tool"]["mypy"]["overrides"]
        ignored = [m for o in overrides if o.get("ignore_missing_imports") for m in o["module"]]
        self.assertIn("acme.tools._version", ignored)


class GeneratedAPIVersionTestCase(unittest.TestCase):
    def test_openapi_path_follows_the_major_version(self):
        for version, path in (("2.3.4", "/api/v2/openapi.json"), ("0.0.0", "/api/v0/openapi.json")):
            with self.subTest(version=version), ChDir():
                root = _generate(APIRecipe, "acme-svc")
                (root / "src/acme/svc/_version.py").write_text(f"__version__ = '{version}'")
                with _importable(root, "acme"):
                    app = importlib.import_module("acme.svc.app")
                    self.assertEqual(app.API_VERSION, int(version.split(".")[0]))
                    self.assertEqual(app.app.openapi_url, path)

    @unittest.skipIf(sys.version_info < (3, 10), "sys.stdlib_module_names needs Python 3.10")
    def test_every_third_party_import_is_a_declared_dependency(self):
        """A production install (``uv sync --no-dev``) only has the declared dependencies."""
        with ChDir():
            root = _generate(APIRecipe, "acme-svc")
            pyproject = tomlkit.parse((root / "pyproject.toml").read_text())
            imported = set()
            for path in (root / "src").rglob("*.py"):
                for node in ast.walk(ast.parse(path.read_text())):
                    if isinstance(node, ast.Import):
                        imported.update(alias.name.split(".")[0] for alias in node.names)
                    elif isinstance(node, ast.ImportFrom) and node.level == 0:
                        imported.add(node.module.split(".")[0])
        declared = {canonicalize_name(Requirement(d).name) for d in pyproject["project"]["dependencies"]}
        third_party = imported - set(sys.stdlib_module_names) - {"acme"}
        self.assertEqual(third_party - declared, set())
