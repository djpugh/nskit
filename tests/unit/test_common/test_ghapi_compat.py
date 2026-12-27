import unittest
from inspect import signature

from ghapi.all import GhApi

from nskit.common.ghapi_compat import ghapi_sync_kwargs


class GhapiCompatTestCase(unittest.TestCase):

    def test_sync_client_gets_sync_keyword(self):
        class SyncClient:
            def __init__(self, sync=False):
                pass

        self.assertEqual(ghapi_sync_kwargs(SyncClient), {'sync': True})

    def test_legacy_client_does_not_get_sync_keyword(self):
        class LegacyClient:
            def __init__(self, token=None):
                pass

        self.assertEqual(ghapi_sync_kwargs(LegacyClient), {})

    def test_matches_installed_ghapi(self):
        expected = {'sync': True} if 'sync' in signature(GhApi).parameters else {}
        self.assertEqual(ghapi_sync_kwargs(GhApi), expected)