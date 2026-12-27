import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

from nskit.vcs.providers.exceptions import ProviderUnavailableError, RepoNotFoundError


MODULE_PATH = (
    Path(__file__).parents[3]
    / 'src'
    / 'nskit'
    / 'vcs'
    / 'providers'
    / 'azure_devops.py'
)


def _load_module():
    azure_module = types.ModuleType('azure')
    cli_module = types.ModuleType('azure.cli')
    core_module = types.ModuleType('azure.cli.core')
    core_module.get_default_cli = lambda: None
    cli_module.core = core_module
    azure_module.cli = cli_module
    fake_modules = {
        'azure': azure_module,
        'azure.cli': cli_module,
        'azure.cli.core': core_module,
    }
    spec = importlib.util.spec_from_file_location('azure_devops_under_test', MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, fake_modules):
        spec.loader.exec_module(module)
    return module


azure_devops = _load_module()


class AzureDevOpsRepoClientTestCase(unittest.TestCase):

    def setUp(self):
        self.cli = MagicMock()
        self.settings = azure_devops.AzureDevOpsSettings(
            organisation='example',
            project='project',
            _env_file=None
        )
        self.client_patch = patch.object(
            azure_devops,
            'get_default_cli',
            return_value=self.cli
        )
        self.client_patch.start()
        self.addCleanup(self.client_patch.stop)
        self.client = azure_devops.AzureDevOpsRepoClient(self.settings)

    def _write_output(self, output):
        def invoke(command, out_file=None):
            if out_file is not None:
                out_file.write(output)
            return 0
        return invoke

    def test_check_exists_true_for_existing_repo(self):
        self.cli.invoke.side_effect = self._write_output(json.dumps({'id': '1'}))
        self.assertTrue(self.client.check_exists('repo'))

    def test_check_exists_false_for_not_found(self):
        def invoke(command, out_file=None):
            out_file.write('Repository not found')
            return 1
        self.cli.invoke.side_effect = invoke
        self.assertFalse(self.client.check_exists('missing'))

    def test_check_exists_raises_for_cli_failure(self):
        def invoke(command, out_file=None):
            out_file.write('Authentication failed')
            return 1
        self.cli.invoke.side_effect = invoke
        with self.assertRaises(ProviderUnavailableError):
            self.client.check_exists('repo')

    def test_get_remote_url(self):
        self.cli.invoke.side_effect = self._write_output(
            json.dumps({'remoteUrl': 'https://dev.azure.com/example/project/_git/repo'})
        )
        self.assertEqual(
            self.client.get_remote_url('repo'),
            'https://dev.azure.com/example/project/_git/repo'
        )

    def test_list_returns_names(self):
        self.cli.invoke.side_effect = self._write_output(
            json.dumps([{'name': 'one'}, {'name': 'two'}])
        )
        self.assertEqual(self.client.list(), ['one', 'two'])

    def test_get_remote_url_missing(self):
        def invoke(command, out_file=None):
            out_file.write('TF401019: The Git repository does not exist')
            return 1
        self.cli.invoke.side_effect = invoke
        with self.assertRaises(RepoNotFoundError):
            self.client.get_remote_url('missing')

    def test_create_and_delete_raise_for_cli_failure(self):
        def fail(command, out_file=None):
            out_file.write('Permission denied')
            return 1
        self.cli.invoke.side_effect = fail
        with self.assertRaises(ProviderUnavailableError):
            self.client.create('repo')
        with self.assertRaises(ProviderUnavailableError):
            self.client.delete('repo')