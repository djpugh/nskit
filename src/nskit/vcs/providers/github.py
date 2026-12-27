"""Github provider using ghapi."""
from enum import Enum
from typing import List, Optional

try:
    from fastcore.net import HTTP404NotFoundError
    from ghapi.all import GhApi, GhDeviceAuth, Scope
    from ghapi.auth import _def_clientid
except ImportError:
    raise ImportError('Github Provider requires installing extra dependencies (ghapi), use pip install nskit[github]')
from pydantic import Field, field_validator, HttpUrl, SecretStr, ValidationInfo

from nskit.common.configuration import BaseConfiguration, SettingsConfigDict
from nskit.common.ghapi_compat import ghapi_sync_kwargs
from nskit.vcs.providers.abstract import RepoClient, VCSProviderSettings
from nskit.vcs.providers.exceptions import (
    ProviderAuthenticationError,
    ProviderUnavailableError,
    RepoNotFoundError,
)


class GithubRepoSettings(BaseConfiguration):
    """Github Repo settings."""
    model_config = SettingsConfigDict(env_prefix='GITHUB_REPO_', env_file='.env', dotenv_extra='ignore')

    private: bool = True
    has_issues: Optional[bool] = None
    has_wiki: Optional[bool] = None
    has_downloads: Optional[bool] = None
    has_projects: Optional[bool] = None
    allow_squash_merge: Optional[bool] = None
    allow_merge_commit: Optional[bool] = None
    allow_rebase_merge: Optional[bool] = None
    delete_branch_on_merge: Optional[bool] = None
    auto_init: bool = False


class GithubSettings(VCSProviderSettings):
    """Github settings.

    Uses PAT token for auth (set in environment variables as GITHUB_TOKEN)
    """
    model_config = SettingsConfigDict(env_prefix='GITHUB_', env_file='.env', dotenv_extra='ignore')

    interactive: bool = Field(False, description='Use Interactive Validation for token')
    url: HttpUrl = HttpUrl('https://api.github.com')
    organisation: Optional[str] = Field(None, description='Organisation to work in, otherwise uses the user for the token')
    token: Optional[SecretStr] = Field(None, validate_default=True, description='Token to use for authentication, falls back to interactive device authentication if not provided')
    repo: GithubRepoSettings = Field(default_factory=GithubRepoSettings)

    def is_configured(self) -> bool:
        """Return whether a token or interactive authentication is available."""
        token = self.token.get_secret_value() if self.token is not None else None
        return bool(token) or self.interactive

    @property
    def repo_client(self) -> 'GithubRepoClient':
        """Get the instantiated repo client."""
        return GithubRepoClient(self)

    @field_validator('token', mode='before')
    @classmethod
    def _validate_token(cls, value, info: ValidationInfo):
        if value is None and info.data.get('interactive', False):
            ghauth = GhDeviceAuth(_def_clientid, Scope.repo, Scope.delete_repo)
            print(ghauth.url_docs())
            ghauth.open_browser()
            value = ghauth.wait()
        return value


class GithubOrgType(Enum):
    """Org type, user or org."""
    user = 'User'
    org = 'Org'


class GithubRepoClient(RepoClient):
    """Client for managing github repos."""

    def __init__(self, config: GithubSettings):
        """Initialise the client."""
        self._config = config
        token = config.token.get_secret_value() if config.token is not None else None
        if not token:
            raise ProviderAuthenticationError(
                'GitHub requires a token. Set GITHUB_TOKEN or enable interactive authentication.'
            )
        self._github = GhApi(
            token=token,
            gh_host=str(config.url).rstrip('/'),
            **ghapi_sync_kwargs(GhApi)
        )
        # If the organisation is set, we get it, and assume that the token is valid
        # Otherwise default to the user
        if config.organisation:
            try:
                self._github.orgs.get(config.organisation)
                self._org_type = GithubOrgType.org
            except HTTP404NotFoundError:
                try:
                    self._github.users.get_by_username(config.organisation)
                except HTTP404NotFoundError:
                    raise RepoNotFoundError(config.organisation, provider='GitHub') from None
                except Exception as e:
                    raise ProviderUnavailableError(
                        f"Unable to look up GitHub owner '{config.organisation}': {e}"
                    ) from e
                self._org_type = GithubOrgType.user
            except Exception as e:
                raise ProviderUnavailableError(
                    f"Unable to look up GitHub organisation '{config.organisation}': {e}"
                ) from e
        else:
            try:
                config.organisation = self._github.users.get_authenticated()['login']
            except Exception as e:
                raise ProviderAuthenticationError(
                    f'Unable to resolve the authenticated GitHub user: {e}'
                ) from e
            self._org_type = GithubOrgType.user

    def _get_repo(self, repo_name: str):
        try:
            return self._github.repos.get(self._config.organisation, repo_name)
        except HTTP404NotFoundError:
            raise RepoNotFoundError(repo_name, provider='GitHub') from None
        except Exception as e:
            raise ProviderUnavailableError(
                f"Unable to read GitHub repository '{repo_name}': {e}"
            ) from e

    def create(self, repo_name: str):
        """Create the repo in the user/organisation."""
        kwargs = {
            'name': repo_name,
            'private': self._config.repo.private,
            'has_issues': self._config.repo.has_issues,
            'has_wiki': self._config.repo.has_wiki,
            'has_downloads': self._config.repo.has_downloads,
            'has_projects': self._config.repo.has_projects,
            'allow_squash_merge': self._config.repo.allow_squash_merge,
            'allow_merge_commit': self._config.repo.allow_merge_commit,
            'allow_rebase_merge': self._config.repo.allow_rebase_merge,
            'auto_init': self._config.repo.auto_init,
            'delete_branch_on_merge': self._config.repo.delete_branch_on_merge
        }
        try:
            if self._org_type == GithubOrgType.org:
                self._github.repos.create_in_org(self._config.organisation, **kwargs)
            else:
                self._github.repos.create_for_authenticated_user(**kwargs)
        except Exception as e:
            raise ProviderUnavailableError(
                f"Unable to create GitHub repository '{repo_name}': {e}"
            ) from e

    def get_remote_url(self, repo_name: str) -> str:
        """Get the remote url for the repo."""
        return self._get_repo(repo_name)['html_url']

    def get_clone_url(self, repo_name: str) -> str:
        """Get the clone url for the repo."""
        return self._get_repo(repo_name)['clone_url']

    def delete(self, repo_name: str):
        """Delete the repo if it exists in the organisation/user."""
        self._get_repo(repo_name)
        try:
            self._github.repos.delete(self._config.organisation, repo_name)
        except HTTP404NotFoundError:
            raise RepoNotFoundError(repo_name, provider='GitHub') from None
        except Exception as e:
            raise ProviderUnavailableError(
                f"Unable to delete GitHub repository '{repo_name}': {e}"
            ) from e

    def check_exists(self, repo_name: str) -> bool:
        """Check if the repo exists in the organisation/user."""
        try:
            self._get_repo(repo_name)
            return True
        except RepoNotFoundError:
            return False

    def list(self) -> List[str]:
        """List the repos in the project."""
        repos = []
        if self._org_type == GithubOrgType.org:
            get_method = self._github.repos.list_for_org
        else:
            get_method = self._github.repos.list_for_user
        try:
            page = 1
            while True:
                page_repos = get_method(
                    self._config.organisation,
                    per_page=100,
                    page=page
                )
                if not page_repos:
                    break
                repos += [repo['name'] for repo in page_repos]
                page += 1
        except Exception as e:
            raise ProviderUnavailableError(f'Unable to list GitHub repositories: {e}') from e
        return repos
