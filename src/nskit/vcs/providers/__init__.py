"""VCS Providers, accessed using entrypoints."""
from nskit.common.extensions import ExtensionsEnum
from nskit.vcs.providers.abstract import RepoClient, VCSProviderSettings  # noqa: F401
from nskit.vcs.providers.exceptions import (  # noqa: F401
    ProviderAuthenticationError,
    ProviderUnavailableError,
    RepoNotFoundError,
    RepoProviderError,
)

ENTRYPOINT = 'nskit.vcs.providers'
ProviderEnum = ExtensionsEnum.from_entrypoint('ProviderEnum', ENTRYPOINT)
