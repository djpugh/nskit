"""Azure Devops provider using azure-cli to manage it."""
from io import StringIO
import json
from typing import List

try:
    from azure.cli.core import get_default_cli
except ImportError:
    raise ImportError('Azure Devops Provider requires installing extra dependencies, use pip install nskit[azure_devops]')

from pydantic import HttpUrl

from nskit.common.configuration import SettingsConfigDict
from nskit.vcs.providers.abstract import RepoClient, VCSProviderSettings
from nskit.vcs.providers.exceptions import ProviderUnavailableError, RepoNotFoundError

# Want to use MS interactive Auth as default, but can't get it working, instead, using cli invoke


def _is_not_found_message(message: str) -> bool:
    message = message.lower()
    return any(text in message for text in ('not found', 'does not exist', 'could not be found'))


class AzureDevOpsSettings(VCSProviderSettings):
    """Azure DevOps settings."""
    model_config = SettingsConfigDict(env_prefix='AZURE_DEVOPS_', env_file='.env', dotenv_extra='ignore')

    url: HttpUrl = HttpUrl('https://dev.azure.com')
    organisation: str
    project: str

    @property
    def organisation_url(self):
        """Get the organistion Url."""
        return f'{self.url}/{self.organisation}'

    @property
    def project_url(self):
        """Get the project Url."""
        return f'{self.organisation_url}/{self.project}'

    @property
    def repo_client(self) -> 'AzureDevOpsRepoClient':
        """Get the instantiated repo client."""
        return AzureDevOpsRepoClient(self)


class AzureDevOpsRepoClient(RepoClient):
    """Client for managing Azure DevOps repos using azure-cli."""

    def __init__(self, config: AzureDevOpsSettings):
        """Initialise the client."""
        self._cli = get_default_cli()
        self._config = config

    def _invoke(self, command, out_file=None):
        return self._cli.invoke(command, out_file=out_file)

    def _get_repo_info(self, repo_name: str):
        output = StringIO()
        result = self._invoke([
            'repos',
            'show',
            '--organization',
            self._config.organisation_url,
            '--project',
            self._config.project,
            '-r',
            repo_name
        ], out_file=output)
        if result:
            detail = output.getvalue()
            if _is_not_found_message(detail):
                raise RepoNotFoundError(repo_name, provider='Azure DevOps')
            raise ProviderUnavailableError(
                f"Azure DevOps could not read repository '{repo_name}': {detail or result}"
            )
        try:
            return json.loads(output.getvalue())
        except (TypeError, ValueError) as e:
            raise ProviderUnavailableError(
                f"Azure DevOps returned invalid data for repository '{repo_name}': {e}"
            ) from e

    def check_exists(self, repo_name: str) -> bool:
        """Check if the repo exists in the project."""
        try:
            self._get_repo_info(repo_name)
            return True
        except RepoNotFoundError:
            return False

    def create(self, repo_name: str):
        """Create the repo in the project."""
        output = StringIO()
        result = self._invoke([
            'repos',
            'create',
            '--organization',
            self._config.organisation_url,
            '--project',
            self._config.project,
            '--name',
            repo_name
        ], out_file=output)
        if result:
            raise ProviderUnavailableError(
                f"Azure DevOps could not create repository '{repo_name}': "
                f"{output.getvalue() or result}"
            )

    def delete(self, repo_name: str):
        """Delete the repo if it exists in the project."""
        repo_info = self._get_repo_info(repo_name)
        repo_id = repo_info['id']
        output = StringIO()
        result = self._invoke([
            'repos',
            'delete',
            '--organization',
            self._config.organisation_url,
            '--project',
            self._config.project,
            '--id',
            repo_id
        ], out_file=output)
        if result:
            raise ProviderUnavailableError(
                f"Azure DevOps could not delete repository '{repo_name}': "
                f"{output.getvalue() or result}"
            )

    def get_remote_url(self, repo_name: str) -> str:
        """Get the remote url for the repo."""
        return self._get_repo_info(repo_name)['remoteUrl']

    def list(self) -> List[str]:
        """List the repos in the project."""
        output = StringIO()
        result = self._invoke([
            'repos',
            'list',
            '--organization',
            self._config.organisation_url,
            '--project',
            self._config.project
        ], out_file=output)
        if result:
            raise ProviderUnavailableError(
                f'Azure DevOps could not list repositories: {output.getvalue() or result}'
            )
        try:
            return [repo['name'] for repo in json.loads(output.getvalue())]
        except (TypeError, ValueError) as e:
            raise ProviderUnavailableError(
                f'Azure DevOps returned invalid repository data: {e}'
            ) from e
