import unittest
from unittest.mock import patch

from fastcore.net import HTTP404NotFoundError

from nskit.vcs.providers.exceptions import (
    ProviderAuthenticationError,
    ProviderUnavailableError,
    RepoNotFoundError,
)
from nskit.vcs.providers.github import GithubRepoClient, GithubSettings


class GithubSettingsTestCase(unittest.TestCase):

    def test_not_configured_without_token_or_interactive(self):
        settings = GithubSettings(token=None, interactive=False, _env_file=None)
        self.assertFalse(settings.is_configured())

    def test_configured_with_token(self):
        settings = GithubSettings(token='secret', interactive=False, _env_file=None)
        self.assertTrue(settings.is_configured())

    def test_configured_with_interactive(self):
        settings = GithubSettings.model_construct(token=None, interactive=True)
        self.assertTrue(settings.is_configured())


class GithubRepoClientTestCase(unittest.TestCase):

    def setUp(self):
        self.settings = GithubSettings(
            token='secret',
            organisation='example',
            interactive=False,
            _env_file=None
        )
        sync_patch = patch(
            'nskit.vcs.providers.github.ghapi_sync_kwargs',
            return_value={'sync': True}
        )
        sync_patch.start()
        self.addCleanup(sync_patch.stop)

    @patch('nskit.vcs.providers.github.GhApi')
    def test_client_uses_synchronous_ghapi(self, ghapi):
        client = GithubRepoClient(self.settings)
        ghapi.assert_called_once_with(
            token='secret',
            gh_host='https://api.github.com',
            sync=True
        )
        self.assertIsNotNone(client)

    @patch('nskit.vcs.providers.github.GhApi')
    def test_missing_token_is_an_authentication_error(self, ghapi):
        settings = GithubSettings(
            token=None,
            organisation='example',
            interactive=False,
            _env_file=None
        )
        with self.assertRaises(ProviderAuthenticationError):
            GithubRepoClient(settings)
        ghapi.assert_not_called()

    @patch('nskit.vcs.providers.github.GhApi')
    def test_check_exists_false_only_for_not_found(self, ghapi):
        ghapi.return_value.orgs.get.return_value = {}
        client = GithubRepoClient(self.settings)
        ghapi.return_value.repos.get.side_effect = HTTP404NotFoundError(None, None, None, None, None)
        self.assertFalse(client.check_exists('missing'))
        ghapi.return_value.repos.get.side_effect = RuntimeError('network failed')
        with self.assertRaises(ProviderUnavailableError):
            client.check_exists('missing')

    @patch('nskit.vcs.providers.github.GhApi')
    def test_urls_raise_for_missing_repo(self, ghapi):
        ghapi.return_value.orgs.get.return_value = {}
        client = GithubRepoClient(self.settings)
        ghapi.return_value.repos.get.side_effect = HTTP404NotFoundError(None, None, None, None, None)
        with self.assertRaises(RepoNotFoundError):
            client.get_remote_url('missing')
        with self.assertRaises(RepoNotFoundError):
            client.get_clone_url('missing')

    @patch('nskit.vcs.providers.github.GhApi')
    def test_urls_come_from_provider_response(self, ghapi):
        ghapi.return_value.orgs.get.return_value = {}
        ghapi.return_value.repos.get.return_value = {
            'html_url': 'https://github.example/repo',
            'clone_url': 'https://github.example/repo.git'
        }
        client = GithubRepoClient(self.settings)
        self.assertEqual(client.get_remote_url('repo'), 'https://github.example/repo')
        self.assertEqual(client.get_clone_url('repo'), 'https://github.example/repo.git')

    @patch('nskit.vcs.providers.github.GhApi')
    def test_list_uses_all_pages(self, ghapi):
        ghapi.return_value.orgs.get.return_value = {}
        ghapi.return_value.repos.list_for_org.side_effect = [
            [{'name': 'one'}],
            [{'name': 'two'}],
            []
        ]
        client = GithubRepoClient(self.settings)
        self.assertEqual(client.list(), ['one', 'two'])