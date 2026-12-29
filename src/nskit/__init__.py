"""nskit.

Namespace development kit, helpful scaffolding for building python namespace repos (and other software).
"""
try:
    from nskit._version import __version__  # noqa: F401
except ImportError:
    __version__ = '0.0.0'

from nskit.mixer import CodeRecipe, Recipe  # noqa: F401, E402
from nskit.recipes.python import PyRecipe, PyRepoMetadata  # noqa: F401, E402
from nskit.vcs import Codebase, Repo  # noqa: F401, E402
