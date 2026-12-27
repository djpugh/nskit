import unittest
from unittest.mock import patch

import nskit


class VersionTestCase(unittest.TestCase):

    def test_generated_version_file_is_used(self):
        with patch.object(nskit, '_get_scm_version', None), \
                patch.object(nskit, '_generated_version', '1.2.3'):
            self.assertEqual(getattr(nskit, '__get_version')(), '1.2.3')

    def test_metadata_version_is_the_final_fallback(self):
        with patch.object(nskit, '_get_scm_version', side_effect=LookupError), \
                patch.object(nskit, '_generated_version', None), \
                patch.object(nskit, '_metadata_version', return_value='4.5.6'):
            self.assertEqual(getattr(nskit, '__get_version')(), '4.5.6')

    def test_unknown_version_is_explicit(self):
        with patch.object(nskit, '_get_scm_version', side_effect=LookupError), \
                patch.object(nskit, '_generated_version', None), \
                patch.object(nskit, '_metadata_version', side_effect=nskit.PackageNotFoundError):
            self.assertEqual(getattr(nskit, '__get_version')(), '0+unknown')