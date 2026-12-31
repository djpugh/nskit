"""The project the recipe recipe generates must be a working recipe package.

The other recipe tests check which files are written. These check that the generated
Python and TOML parse, and that the entry point the generated ``pyproject.toml``
registers resolves to a recipe that renders.
"""

import ast
import importlib
import re
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path

import tomlkit

from nskit.common.contextmanagers import ChDir
from nskit.constants import RECIPE_ENTRYPOINT
from nskit.mixer import Recipe
from nskit.recipes.python.api import APIRecipe
from nskit.recipes.recipe import RecipeRecipe

_REPO = {
    "owner": "Joe Bloggs",
    "email": "joe.bloggs@test.com",
    "description": "Test",
    "url": "https://www.test.com",
}


class GeneratedRecipeProjectTestCase(unittest.TestCase):
    def _generate(self, name):
        RecipeRecipe(name=name, repo=_REPO, post_hooks=[]).create()
        return Path.cwd() / name

    @contextmanager
    def _importable(self, root, top_level):
        """Make the generated ``src`` directory importable, as an install would, then undo it."""
        sys.path.insert(0, str(root / "src"))
        try:
            yield
        finally:
            sys.path.remove(str(root / "src"))
            for module in [m for m in sys.modules if m == top_level or m.startswith(f"{top_level}.")]:
                del sys.modules[module]

    def test_generated_python_parses(self):
        for name in ("demo_recipe", "demo_recipe-sub"):
            with self.subTest(name=name), ChDir():
                root = self._generate(name)
                for path in sorted(root.rglob("*.py")):
                    ast.parse(path.read_text(), filename=str(path.relative_to(root)))

    def test_entry_point_loads_and_renders(self):
        for name, module in (("demo_recipe", "demo_recipe"), ("demo_recipe-sub", "demo_recipe.sub")):
            with self.subTest(name=name), ChDir():
                root = self._generate(name)
                pyproject = tomlkit.parse((root / "pyproject.toml").read_text())
                entry_points = pyproject["project"]["entry-points"][RECIPE_ENTRYPOINT]
                self.assertEqual(dict(entry_points), {"example": f"{module}.recipe:ExampleRecipe"})

                module_name, attr = entry_points["example"].split(":")
                with self._importable(root, module_name.split(".")[0]):
                    recipe_cls = getattr(importlib.import_module(module_name), attr)
                    self.assertTrue(issubclass(recipe_cls, Recipe))
                    with ChDir():
                        default = recipe_cls(name="generated").dryrun()
                        custom = recipe_cls(name="generated", message="hi").dryrun()
                for output, message in ((default, f"Hello from {name}"), (custom, "hi")):
                    ingredient = next(v for k, v in _flatten(output) if Path(k).name == "ingredient.py")
                    ast.parse(ingredient)
                    self.assertIn(f"message = '{message}'", ingredient)

    def test_dockerfile_labels_the_recipe_name(self):
        """The recipe client reads the ``nskit.recipe.name`` label, so it must not be empty."""
        with ChDir():
            root = self._generate("demo_recipe")
            self.assertIn("ARG RECIPE_NAME=demo_recipe\n", (root / "Dockerfile").read_text())


class GeneratedDockerBuildContextTestCase(unittest.TestCase):
    """What a generated Dockerfile reads from the build context must not be in ``.dockerignore``.

    BuildKit fails with ``"/.git": not found`` when a bind-mounted path is ignored.
    """

    def test_bind_mounted_paths_are_not_dockerignored(self):
        for recipe_cls, name in ((RecipeRecipe, "demo_recipe"), (APIRecipe, "demo_api")):
            with self.subTest(recipe=recipe_cls.__name__), ChDir():
                recipe_cls(name=name, repo=_REPO, post_hooks=[]).create()
                root = Path.cwd() / name
                mounted = set(re.findall(r"--mount=type=bind,src=([^,\s]+)", (root / "Dockerfile").read_text()))
                ignored = {line.strip() for line in (root / ".dockerignore").read_text().splitlines()}
                self.assertIn(".git", mounted, "the package version is read from the git tag")
                self.assertEqual(mounted & ignored, set())


def _flatten(tree):
    for key, value in tree.items():
        if isinstance(value, dict):
            yield from _flatten(value)
        else:
            yield key, value
