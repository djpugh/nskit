import ast
import sys
import unittest
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

from nskit.common.contextmanagers import TestExtension
from nskit.mixer import Recipe
from nskit.recipes.python.api import APIRecipe
from nskit.recipes.python.package import PackageRecipe
from nskit.recipes.recipe import RecipeRecipe


REPO = {
    'owner': 'Joe Bloggs',
    'email': 'joe.bloggs@test.com',
    'description': 'Test recipe',
    'url': 'https://www.test.com'
}


def _flatten(tree):
    for path, content in tree.items():
        if isinstance(content, dict):
            yield from _flatten(content)
        else:
            yield path, content


class RecipeContractTestCase(unittest.TestCase):

    def test_generated_python_is_valid(self):
        for recipe_cls in (PackageRecipe, APIRecipe, RecipeRecipe):
            with self.subTest(recipe=recipe_cls.__name__):
                tree = recipe_cls(name='test_recipe', repo=REPO).dryrun()
                for path, content in _flatten(tree):
                    if Path(path).suffix == '.py':
                        with self.subTest(path=str(path)):
                            ast.parse(content)

    def test_generated_pyproject_is_valid_toml(self):
        for recipe_cls in (PackageRecipe, APIRecipe, RecipeRecipe):
            with self.subTest(recipe=recipe_cls.__name__):
                tree = recipe_cls(name='test_recipe', repo=REPO).dryrun()
                pyprojects = [
                    content for path, content in _flatten(tree)
                    if Path(path).name == 'pyproject.toml'
                ]
                self.assertEqual(len(pyprojects), 1)
                tomllib.loads(pyprojects[0])

    def test_generated_version_module_uses_generated_file(self):
        tree = PackageRecipe(name='test_recipe', repo=REPO).dryrun()
        init_content = [
            content for path, content in _flatten(tree)
            if Path(path).name == '__init__.py'
        ]
        self.assertEqual(len(init_content), 1)
        self.assertIn('from test_recipe._version import __version__', init_content[0])

    def test_generated_recipe_entry_point_loads(self):
        tree = RecipeRecipe(name='test_recipe', repo=REPO).dryrun()
        recipe_source = [
            content for path, content in _flatten(tree)
            if Path(path).name == 'recipe.py'
        ]
        self.assertEqual(len(recipe_source), 1)
        namespace = {
            '__name__': 'test_recipe.recipe',
            '__package__': 'test_recipe',
            '__file__': 'recipe.py',
        }
        exec(compile(recipe_source[0], 'recipe.py', 'exec'), namespace)
        recipe_cls = namespace['ExampleTemplate']
        with TestExtension('example', 'nskit.recipes', recipe_cls):
            loaded = Recipe.load('example', name='test_recipe', repo=REPO)
        self.assertIsInstance(loaded, recipe_cls)
        self.assertEqual(loaded.name, 'test_recipe')