"""nskit.

Namespace development kit, helpful scaffolding for building python namespace repos (and other software).
"""
from importlib.metadata import PackageNotFoundError, version as _metadata_version

try:
    from setuptools_scm import get_version as _get_scm_version
except ImportError:
    _get_scm_version = None

try:
    from nskit._version import __version__ as _generated_version
except ImportError:
    _generated_version = None


def __get_version() -> str:
    """Get version information or return the unknown version marker."""
    if _get_scm_version is not None:
        try:
            return _get_scm_version(root='../../', version_scheme='no-guess-dev', relative_to=__file__)
        except LookupError:
            pass
    if _generated_version is not None:
        return _generated_version
    try:
        return _metadata_version('nskit')
    except PackageNotFoundError:
        return '0+unknown'


__version__ = __get_version()

from nskit.mixer import CodeRecipe, Recipe  # noqa: F401, E402
from nskit.recipes.python import PyRecipe, PyRepoMetadata  # noqa: F401, E402
from nskit.vcs import Codebase, Repo  # noqa: F401, E402
