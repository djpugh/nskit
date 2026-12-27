"""Exceptions raised by repository providers."""
from __future__ import annotations


class RepoProviderError(RuntimeError):
    """Base class for repository provider failures."""


class RepoNotFoundError(RepoProviderError):
    """Raised when a repository does not exist in the provider."""

    def __init__(self, repo_name: str, provider: str | None = None):
        """Initialise the error with the repository and provider names."""
        self.repo_name = repo_name
        self.provider = provider
        super().__init__(repo_name, provider)

    def __str__(self):
        """Return a readable not-found message."""
        provider_detail = f' in {self.provider}' if self.provider else ''
        return f"Repository '{self.repo_name}' was not found{provider_detail}."


class ProviderAuthenticationError(RepoProviderError):
    """Raised when provider credentials are missing or invalid."""


class ProviderUnavailableError(RepoProviderError):
    """Raised when a provider cannot complete an operation."""
