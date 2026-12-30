"""Unit tests for the GithubRepoClient contents/branch/pages/release helpers."""

from __future__ import annotations

import base64
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from fastcore.net import ExceptionsHTTP
from pydantic import ValidationError

from nskit.common.ghapi_compat import APIError
from nskit.vcs.providers.github import GithubRepoClient, GithubSettings
from nskit.vcs.providers.github import provider as github_module
from nskit.vcs.providers.github.rulesets import Enforcement, Ruleset


def _fastcore_error(status: int) -> HTTPError:
    """Build fastcore's status-specific error the way ghapi 1.x raises it, without a request.

    fastcore 2.3.31 changed the typed errors' constructor from ``(url, hdrs, fp)`` to
    urllib's ``(url, code, msg, hdrs, fp)``. Python 3.11+ installs the new form and older
    interpreters the old one, so initialise through ``urllib.error.HTTPError``, which
    both forms delegate to.
    """
    error_cls = ExceptionsHTTP[status]
    error = error_cls.__new__(error_cls)
    HTTPError.__init__(error, "https://api.github.com/test", status, "GitHub error", {}, None)
    return error


def _api_errors(status: int) -> dict[str, Exception]:
    """Return the error each ghapi major raises for ``status``, keyed by a subTest label.

    ghapi 1.x raises fastcore errors and 2.x raises ``APIError``. The 2.x form is only
    included when ghapi 2.x is installed (Python 3.10+).
    """
    errors: dict[str, Exception] = {"ghapi 1.x": _fastcore_error(status)}
    if APIError is not None:
        errors["ghapi 2.x"] = APIError("GitHub error", status_code=status)
    return errors


class GithubRepoClientTestCase(unittest.TestCase):
    """Base case wiring a client to a mocked API client."""

    def setUp(self) -> None:
        """Patch the client factory and build a client against a fake org.

        The provider constructs clients via ``ghapi_compat.sync_ghapi`` rather
        than ``GhApi`` directly, so that is what has to be patched.
        """
        patcher = patch.object(github_module, "sync_ghapi")
        self.addCleanup(patcher.stop)
        self.gh_api_cls = patcher.start()
        self.api = self.gh_api_cls.return_value
        settings = GithubSettings(token="secret-token", organisation="acme", use_gh_cli=False)
        self.client = GithubRepoClient(settings)
        self.org = "acme"


class TestCheckExists(GithubRepoClientTestCase):
    """Repository existence."""

    def test_existing_repo(self) -> None:
        """A successful lookup means the repo exists."""
        self.api.repos.get.return_value = {"name": "repo"}
        self.assertTrue(self.client.check_exists("repo"))

    def test_missing_repo(self) -> None:
        """A 404 means the repo does not exist."""
        for label, error in _api_errors(404).items():
            with self.subTest(label):
                self.api.repos.get.side_effect = error
                self.assertFalse(self.client.check_exists("repo"))

    def test_auth_failures_are_not_reported_as_missing(self) -> None:
        """A rejected token raises, so callers never try to create a repo that exists."""
        for status in (401, 403):
            for label, error in _api_errors(status).items():
                with self.subTest(label, status=status):
                    self.api.repos.get.side_effect = error
                    with self.assertRaises(type(error)):
                        self.client.check_exists("repo")


class TestOwnerType(unittest.TestCase):
    """Whether the configured organisation is an organisation or a user account."""

    def _client(self, configure_api) -> GithubRepoClient:
        with patch.object(github_module, "sync_ghapi") as gh_api_cls:
            configure_api(gh_api_cls.return_value)
            return GithubRepoClient(GithubSettings(token="secret-token", organisation="acme", use_gh_cli=False))

    def test_organisation(self) -> None:
        """An owner found by the organisations API is an organisation."""
        client = self._client(lambda api: None)
        self.assertEqual(client._org_type, github_module.GithubOrgType.org)

    def test_user_account(self) -> None:
        """An owner the organisations API reports as missing is looked up as a user."""
        for label, error in _api_errors(404).items():
            with self.subTest(label):

                def configure(api, error=error):
                    api.orgs.get.side_effect = error

                client = self._client(configure)
                self.assertEqual(client._org_type, github_module.GithubOrgType.user)
                client._github.users.get_by_username.assert_called_once_with("acme")

    def test_auth_failure_is_raised(self) -> None:
        """A rejected token is not mistaken for a user-owned account."""
        for label, error in _api_errors(401).items():
            with self.subTest(label):

                def configure(api, error=error):
                    api.orgs.get.side_effect = error

                with self.assertRaises(type(error)):
                    self._client(configure)


class TestGetFileContents(GithubRepoClientTestCase):
    """Reading file contents."""

    def test_decodes_base64_content(self) -> None:
        """Content is base64-decoded to text."""
        self.api.repos.get_content.return_value = {"content": base64.b64encode(b"hello: world").decode("ascii")}
        self.assertEqual(self.client.get_file_contents("repo", "cfg.yaml"), "hello: world")

    def test_passes_ref_when_given(self) -> None:
        """An explicit ref is forwarded."""
        self.api.repos.get_content.return_value = {"content": base64.b64encode(b"x").decode("ascii")}
        self.client.get_file_contents("repo", "cfg.yaml", ref="v1")
        self.api.repos.get_content.assert_called_once_with(self.org, "repo", "cfg.yaml", ref="v1")

    def test_missing_file_returns_none(self) -> None:
        """A 404 is reported as None rather than raising."""
        for label, error in _api_errors(404).items():
            with self.subTest(label):
                self.api.repos.get_content.side_effect = error
                self.assertIsNone(self.client.get_file_contents("repo", "nope.yaml"))


class TestCreateOrUpdateFile(GithubRepoClientTestCase):
    """Writing a single file."""

    def test_new_file_sends_no_sha(self) -> None:
        """Creating a file omits the blob sha."""
        for label, error in _api_errors(404).items():
            with self.subTest(label):
                self.api.repos.get_content.side_effect = error
                self.client.create_or_update_file("repo", "a.txt", "body", "msg", branch="main")
                _, kwargs = self.api.repos.create_or_update_file_contents.call_args
                self.assertNotIn("sha", kwargs)
                self.assertEqual(base64.b64decode(kwargs["content"]).decode(), "body")
                self.assertEqual(kwargs["branch"], "main")

    def test_existing_file_sends_sha(self) -> None:
        """Updating a file supplies the existing sha, which GitHub requires."""
        self.api.repos.get_content.return_value = {"sha": "abc123"}
        self.client.create_or_update_file("repo", "a.txt", "body", "msg")
        _, kwargs = self.api.repos.create_or_update_file_contents.call_args
        self.assertEqual(kwargs["sha"], "abc123")


class TestBranches(GithubRepoClientTestCase):
    """Branch creation."""

    def test_create_branch_points_at_source_head(self) -> None:
        """A new branch is created at the source branch's head sha."""
        self.api.git.get_ref.return_value = {"object": {"sha": "deadbeef"}}
        self.client.create_branch("repo", "feature", "main")
        self.api.git.get_ref.assert_called_once_with(self.org, "repo", "heads/main")
        self.api.git.create_ref.assert_called_once_with(self.org, "repo", "refs/heads/feature", "deadbeef")

    def test_orphan_branch_commit_has_no_parents(self) -> None:
        """An orphan branch's commit has no parents, so it carries no history."""
        self.api.git.create_blob.return_value = {"sha": "blob1"}
        self.api.git.create_tree.return_value = {"sha": "tree1"}
        self.api.git.create_commit.return_value = {"sha": "commit1"}

        self.client.create_orphan_branch("repo", "gh-pages", {"index.html": "<html/>"}, message="init")

        _, commit_kwargs = self.api.git.create_commit.call_args
        self.assertEqual(commit_kwargs["parents"], [])
        self.assertEqual(commit_kwargs["tree"], "tree1")
        self.api.git.create_ref.assert_called_once_with(self.org, "repo", "refs/heads/gh-pages", "commit1")

    def test_orphan_branch_creates_a_blob_per_file(self) -> None:
        """Each file becomes a blob entry in the tree."""
        self.api.git.create_blob.return_value = {"sha": "blob"}
        self.api.git.create_tree.return_value = {"sha": "tree"}
        self.api.git.create_commit.return_value = {"sha": "commit"}

        self.client.create_orphan_branch("repo", "gh-pages", {"a.html": "a", "b.html": "b"})

        self.assertEqual(self.api.git.create_blob.call_count, 2)
        _, tree_kwargs = self.api.git.create_tree.call_args
        self.assertEqual(sorted(entry["path"] for entry in tree_kwargs["tree"]), ["a.html", "b.html"])


class TestPages(GithubRepoClientTestCase):
    """GitHub Pages."""

    def test_enable_pages_reports_true_when_created(self) -> None:
        """Enabling Pages returns True and sends the source config."""
        self.assertTrue(self.client.enable_pages("repo", branch="gh-pages"))
        self.api.repos.create_pages_site.assert_called_once_with(
            self.org, "repo", source={"branch": "gh-pages", "path": "/"}
        )

    def test_already_enabled_reports_false(self) -> None:
        """GitHub's 409 Conflict for "already enabled" is not an error."""
        for label, error in _api_errors(409).items():
            with self.subTest(label):
                self.api.repos.create_pages_site.side_effect = error
                self.assertFalse(self.client.enable_pages("repo"))

    def test_other_errors_propagate(self) -> None:
        """Any other failure, such as a 422 for a missing branch, is raised."""
        for label, error in _api_errors(422).items():
            with self.subTest(label):
                self.api.repos.create_pages_site.side_effect = error
                with self.assertRaises(type(error)):
                    self.client.enable_pages("repo")


class TestReleases(GithubRepoClientTestCase):
    """Release listing and lookup."""

    def _paged(self, releases: list[dict]) -> None:
        with_paged = patch.object(github_module, "paged", return_value=[releases])
        self.addCleanup(with_paged.stop)
        with_paged.start()

    def test_drafts_are_always_excluded(self) -> None:
        """Draft releases never appear."""
        self._paged([{"tag_name": "v1", "draft": True}, {"tag_name": "v2", "draft": False}])
        self.assertEqual(self.client.get_available_versions("repo"), ["v2"])

    def test_prereleases_excluded_by_default(self) -> None:
        """Prereleases are opt-in."""
        self._paged([{"tag_name": "v2rc", "prerelease": True}, {"tag_name": "v1", "prerelease": False}])
        self.assertEqual(self.client.get_available_versions("repo"), ["v1"])

    def test_prereleases_included_on_request(self) -> None:
        """Prereleases appear when asked for."""
        self._paged([{"tag_name": "v2rc", "prerelease": True}, {"tag_name": "v1", "prerelease": False}])
        self.assertEqual(self.client.get_available_versions("repo", include_prereleases=True), ["v2rc", "v1"])

    def test_missing_tag_returns_none(self) -> None:
        """A 404 on a tag lookup is reported as None."""
        for label, error in _api_errors(404).items():
            with self.subTest(label):
                self.api.repos.get_release_by_tag.side_effect = error
                self.assertIsNone(self.client.get_release_by_tag("repo", "v9"))

    def test_missing_latest_release_returns_none(self) -> None:
        """A repo with no releases reports None."""
        for label, error in _api_errors(404).items():
            with self.subTest(label):
                self.api.repos.get_latest_release.side_effect = error
                self.assertIsNone(self.client.get_latest_release("repo"))


class TestSearch(GithubRepoClientTestCase):
    """Repository search."""

    def test_query_is_passed_through_and_items_returned(self) -> None:
        """The query is forwarded verbatim and items unwrapped."""
        self.api.search.repos.return_value = {"items": [{"name": "a"}, {"name": "b"}]}
        result = self.client.search_repositories("org:acme topic:recipe")
        self.api.search.repos.assert_called_once_with(q="org:acme topic:recipe")
        self.assertEqual([r["name"] for r in result], ["a", "b"])

    def test_no_items_returns_empty_list(self) -> None:
        """A response without items yields an empty list."""
        self.api.search.repos.return_value = {}
        self.assertEqual(self.client.search_repositories("q"), [])


class TestRulesetMethods(GithubRepoClientTestCase):
    """Ruleset create/list/update/delete."""

    def test_create_sends_rendered_payload_and_returns_id(self) -> None:
        """The composed ruleset is rendered and the new ID returned."""
        self.api.repos.create_repo_ruleset.return_value = {"id": 77}
        ruleset = Ruleset(name="Protect main").block_deletion()
        self.assertEqual(self.client.create_ruleset("repo", ruleset), 77)
        _, kwargs = self.api.repos.create_repo_ruleset.call_args
        self.assertEqual(kwargs["name"], "Protect main")
        self.assertEqual(kwargs["rules"], [{"type": "deletion"}])

    def test_list_fetches_each_ruleset_in_full(self) -> None:
        """The summary list is expanded, because summaries omit rules."""
        self.api.repos.get_repo_rulesets.return_value = [{"id": 1}]
        self.api.repos.get_repo_ruleset.return_value = {
            "id": 1,
            "name": "Protect main",
            "enforcement": "active",
            "rules": [{"type": "deletion"}],
        }
        rulesets = self.client.list_rulesets("repo")
        self.assertEqual(len(rulesets), 1)
        self.assertEqual(rulesets[0].id, 1)
        self.assertEqual([r.type for r in rulesets[0].rules], ["deletion"])

    def test_list_returns_empty_when_absent(self) -> None:
        """A 404 yields an empty list."""
        for label, error in _api_errors(404).items():
            with self.subTest(label):
                self.api.repos.get_repo_rulesets.side_effect = error
                self.assertEqual(self.client.list_rulesets("repo"), [])

    def test_update_forwards_changes(self) -> None:
        """Enforcement changes are forwarded."""
        self.client.update_ruleset("repo", 5, enforcement=Enforcement.disabled.value)
        self.api.repos.update_repo_ruleset.assert_called_once_with(self.org, "repo", 5, enforcement="disabled")

    def test_delete_forwards_id(self) -> None:
        """Deletion targets the given ruleset ID."""
        self.client.delete_ruleset("repo", 9)
        self.api.repos.delete_repo_ruleset.assert_called_once_with(self.org, "repo", 9)


class TestGhCliToken(unittest.TestCase):
    """The gh CLI token source."""

    def test_returns_token_on_success(self) -> None:
        """A successful gh call yields the trimmed token."""
        completed = MagicMock(returncode=0, stdout="gho_abc123\n")
        with patch.object(github_module.subprocess, "run", return_value=completed):
            self.assertEqual(github_module.gh_cli_token(), "gho_abc123")

    def test_returns_none_when_gh_missing(self) -> None:
        """A missing gh binary yields None rather than raising."""
        with patch.object(github_module.subprocess, "run", side_effect=FileNotFoundError):
            self.assertIsNone(github_module.gh_cli_token())

    def test_returns_none_when_not_authenticated(self) -> None:
        """A non-zero exit yields None."""
        completed = MagicMock(returncode=1, stdout="")
        with patch.object(github_module.subprocess, "run", return_value=completed):
            self.assertIsNone(github_module.gh_cli_token())

    def test_not_used_unless_opted_in(self) -> None:
        """Settings do not consult the gh CLI unless use_gh_cli is set.

        Ambient credentials must not be picked up silently by a caller that
        supplied no token: with no token and no opted-in fallback, settings
        validation fails rather than quietly finding one.
        """
        with patch.object(github_module, "gh_cli_token") as token:
            with patch.dict("os.environ", {}, clear=True):
                with self.assertRaises(ValidationError):
                    GithubSettings(organisation="acme", use_gh_cli=False)
            token.assert_not_called()

    def test_used_when_opted_in(self) -> None:
        """With use_gh_cli set, a gh token satisfies settings validation."""
        with patch.object(github_module, "gh_cli_token", return_value="gho_from_cli") as token:
            with patch.dict("os.environ", {}, clear=True):
                settings = GithubSettings(organisation="acme", use_gh_cli=True)
            token.assert_called_once()
            self.assertEqual(settings.token.get_secret_value(), "gho_from_cli")


class TestTopics(GithubRepoClientTestCase):
    """Repository topics."""

    def test_set_topics_calls_replace_all_topics(self) -> None:
        """Topics are set via repos.replace_all_topics."""
        self.client.set_topics("repo", ["python", "platform"])
        self.api.repos.replace_all_topics.assert_called_once_with(self.org, "repo", names=["python", "platform"])

    def test_set_empty_topics_clears_all(self) -> None:
        """An empty list clears all topics."""
        self.client.set_topics("repo", [])
        self.api.repos.replace_all_topics.assert_called_once_with(self.org, "repo", names=[])


class TestCustomProperties(GithubRepoClientTestCase):
    """Repository custom properties."""

    def test_set_custom_properties_sends_patch(self) -> None:
        """Custom properties are set via PATCH /orgs/{org}/properties/values."""
        self.client.set_custom_properties("repo", {"team": "platform", "tier": "internal"})
        self.api.assert_called_once_with(
            "/orgs/acme/properties/values",
            "PATCH",
            data={
                "repository_names": ["repo"],
                "properties": [
                    {"property_name": "team", "value": "platform"},
                    {"property_name": "tier", "value": "internal"},
                ],
            },
        )

    def test_set_single_property(self) -> None:
        """A single property is wrapped correctly."""
        self.client.set_custom_properties("repo", {"language": "python"})
        _, kwargs = self.api.call_args
        self.assertEqual(
            kwargs["data"]["properties"],
            [{"property_name": "language", "value": "python"}],
        )


class TestConfigureWithTopicsAndProperties(GithubRepoClientTestCase):
    """configure() applies topics and custom properties when configured."""

    def _client_with_settings(self, **kwargs):
        """Build a client whose GithubRepoSettings has the given fields."""
        from nskit.vcs.providers.github import GithubRepoSettings

        settings = GithubSettings(
            token="secret-token",
            organisation="acme",
            use_gh_cli=False,
            repo=GithubRepoSettings(**kwargs),
        )
        return GithubRepoClient(settings)

    def test_configure_sets_topics_when_present(self) -> None:
        """configure() calls set_topics when topics are configured."""
        client = self._client_with_settings(topics=["python", "ci"])
        client.configure("repo")
        self.api.repos.replace_all_topics.assert_called_once_with("acme", "repo", names=["python", "ci"])

    def test_configure_sets_custom_properties_when_present(self) -> None:
        """configure() calls set_custom_properties when configured."""
        client = self._client_with_settings(custom_properties={"team": "platform"})
        client.configure("repo")
        self.api.assert_called_with(
            "/orgs/acme/properties/values",
            "PATCH",
            data={
                "repository_names": ["repo"],
                "properties": [{"property_name": "team", "value": "platform"}],
            },
        )

    def test_configure_skips_topics_when_none(self) -> None:
        """configure() does not call set_topics when topics is None."""
        client = self._client_with_settings(has_wiki=False)
        client.configure("repo")
        self.api.repos.replace_all_topics.assert_not_called()

    def test_configure_skips_custom_properties_when_none(self) -> None:
        """configure() does not call custom properties API when None."""
        client = self._client_with_settings(has_wiki=False)
        client.configure("repo")
        # The raw API call (for custom properties) should not be made.
        # Only repos.update should be called.
        self.api.repos.update.assert_called_once()


if __name__ == "__main__":
    unittest.main()
