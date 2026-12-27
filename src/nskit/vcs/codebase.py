"""Manage a codebase."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import sys
from typing import List, Optional

if sys.version_info.major <= 3 and sys.version_info.minor <= 8:
    from typing_extensions import Annotated
else:
    from typing import Annotated

from pydantic import Field, field_validator, ValidationInfo

from nskit.common.configuration import BaseConfiguration
from nskit.mixer import Recipe
from nskit.vcs.namespace_validator import NamespaceValidator
from nskit.vcs.repo import NamespaceOptionsType, NamespaceValidationRepo, Repo
from nskit.vcs.settings import CodebaseSettings


@dataclass(frozen=True)
class RepoCreationResult:
    """The result of creating a repository."""

    repo: Repo
    path: Path
    recipe_output: Optional[dict] = None


class RepoCreationError(RuntimeError):
    """Raised when repository creation and its cleanup both fail."""

    def __init__(self, repo_name: str, local_dir: Path, cleanup_errors: List[str]):
        """Initialise the error with the repository and cleanup details."""
        self.repo_name = repo_name
        self.local_dir = local_dir
        self.cleanup_errors = cleanup_errors
        super().__init__(repo_name, local_dir, cleanup_errors)

    def __str__(self):
        """Return a readable cleanup failure message."""
        details = '; '.join(self.cleanup_errors)
        return (
            f"Repository '{self.repo_name}' could not be created and cleanup was incomplete: {details}"
        )


class Codebase(BaseConfiguration):
    """Object for managing a codebase."""
    root_dir: Path = Field(default_factory=Path.cwd)
    namespaces_dir: Path = Path('.namespaces')
    settings: Annotated[CodebaseSettings, Field(validate_default=True)] = None
    namespace_validation_repo: Optional[NamespaceValidationRepo] = None

    @field_validator('settings', mode='before')
    @classmethod
    def _validate_settings(cls, value, info: ValidationInfo):
        if value is None:
            namespace_validation_repo = None
            if (info.data.get('root_dir')/info.data.get('namespaces_dir')).exists():
                # Namespaces repo exists
                namespace_validation_repo = NamespaceValidationRepo(local_dir=info.data.get('root_dir')/info.data.get('namespaces_dir'))
            value = CodebaseSettings(namespace_validation_repo=namespace_validation_repo)
        return value

    @field_validator('namespace_validation_repo', mode='before')
    @classmethod
    def _validate_namespace_validation_repo_from_settings(cls, value, info: ValidationInfo):
        if value is None:
            try:
                value = info.data.get('settings').namespace_validation_repo
            except (AttributeError) as e:
                raise ValueError(e) from None
        return value

    @field_validator('namespace_validation_repo', mode='after')
    @classmethod
    def _validate_namespace_validation_repo(cls, value, info: ValidationInfo):
        if value:
            value.local_dir = info.data.get('root_dir')/info.data.get('namespaces_dir')
        return value

    def model_post_init(self, *args, **kwargs):
        """Set the settings namespace validation repo to the same as the codebase."""
        super().model_post_init(*args, **kwargs)
        self.settings.namespace_validation_repo = self.namespace_validation_repo
        if self.namespace_validation_repo is not None:
            self.namespace_validation_repo.default_branch = self.settings.default_branch

    @property
    def namespace_validator(self):
        """Get the namespace validator object."""
        if self.namespace_validation_repo:
            return self.namespace_validation_repo.validator
        else:
            return NamespaceValidator(options=None)

    def list_repos(self):
        """Get the repo names that are validated by the namespace_validator if provided."""
        potential_repos = self.settings.provider_settings.repo_client.list()
        sdk_repos = []
        for repo in potential_repos:
            result, _ = self.namespace_validator.validate_name(repo)
            if result:
                sdk_repos.append(repo)
        return sdk_repos

    def clone(self):
        """Clone all repos that match the codebase to a local (nested) directory."""
        # List repos
        root = self.root_dir
        root.mkdir(exist_ok=True, parents=True)
        repos = self.list_repos()
        # Create folder structure based on namespacing
        cloned = []
        for repo in repos:
            repo_dir = self.root_dir/Path(*self.namespace_validator.to_parts(repo))
            r = Repo(
                name=repo,
                local_dir=repo_dir,
                default_branch=self.settings.default_branch,
                namespace_validation_repo=self.namespace_validation_repo,
                validation_level=self.settings.validation_level,
                provider_client=self.settings.provider_settings.repo_client)
            if not r.exists_locally:
                r.clone()
            r.install(codebase=self, deps=False)
            cloned.append(r)
        # Once installed all with no deps, install deps again
        for repo in cloned:
            repo.install(codebase=self, deps=True)
        return cloned

    def create_repo(self, name, with_recipe: Optional[str] = None, **recipe_kwargs) -> RepoCreationResult:
        """Create a repo in the codebase.

        with_recipe will instantiate it with a specific recipe - the kwargs need to be provided to the call.
        The recipe is rendered only after the repository has been created. If a
        later step fails, the newly-created remote and local repository are
        removed on a best-effort basis.
        """
        repo_dir = self.root_dir/Path(*self.namespace_validator.to_parts(name))
        r = Repo(
            name=name,
            local_dir=repo_dir,
            default_branch=self.settings.default_branch,
            namespace_validation_repo=self.namespace_validation_repo,
            validation_level=self.settings.validation_level,
            provider_client=self.settings.provider_settings.repo_client)
        if r.exists_locally:
            raise ValueError(f'Repo {name} already exists locally')
        if r.local_dir.exists():
            raise ValueError(f'Local path {r.local_dir} already exists')
        if r.exists:
            raise ValueError(f'Repo {name} already exists')
        created_remote = False
        try:
            created_remote = r.create()
            recipe_output = None
            if with_recipe is not None:
                recipe_kwargs = dict(recipe_kwargs)
                repo = dict(recipe_kwargs.get('repo', {}))
                repo['url'] = repo.get('url', r.url)
                repo['repo_separator'] = repo.get(
                    'repo_separator',
                    self.namespace_validator.repo_separator
                )
                recipe_kwargs['repo'] = repo
                recipe = Recipe.load(
                    with_recipe,
                    name=repo['repo_separator'].join(self.namespace_validator.to_parts(r.name)),
                    **recipe_kwargs
                )
                recipe_output = recipe.create(
                    base_path=r.local_dir.parent,
                    override_path=self.namespace_validator.to_parts(r.name)[-1]
                )
                r.commit('Initial commit', hooks=False)
                r.push()
                r.install(codebase=self, deps=True)
            return RepoCreationResult(repo=r, path=r.local_dir, recipe_output=recipe_output)
        except Exception as e:
            cleanup_errors = []
            if created_remote:
                try:
                    r.provider_client.delete(r.name)
                except Exception as cleanup_error:
                    cleanup_errors.append(f'remote: {cleanup_error}')
            if r.local_dir.exists():
                try:
                    shutil.rmtree(r.local_dir)
                except OSError as cleanup_error:
                    cleanup_errors.append(f'local: {cleanup_error}')
            if cleanup_errors:
                raise RepoCreationError(name, r.local_dir, cleanup_errors) from e
            raise

    def delete_repo(self, name):
        """Delete a repo from the codebase."""
        repo_dir = self.root_dir/Path(*self.namespace_validator.to_parts(name))
        r = Repo(
            name=name,
            local_dir=repo_dir,
            default_branch=self.settings.default_branch,
            namespace_validation_repo=self.namespace_validation_repo,
            validation_level=self.settings.validation_level,
            provider_client=self.settings.provider_settings.repo_client)
        r.delete(remote=True)

    def create_namespace_repo(
            self,
            name: str | None = None,
            *,
            namespace_options: NamespaceOptionsType | NamespaceValidator,
            delimiters: List[str] | None = None,
            repo_separator: str | None = None,
            namespaces_filename: str | Path = 'namespaces.yaml'):
        """Create and populate the validator repo."""
        if name is None:
            name = self.namespaces_dir.name
        self.namespace_validation_repo = NamespaceValidationRepo(
            name=name,
            namespaces_filename=namespaces_filename,
            local_dir=self.root_dir/self.namespaces_dir,
            default_branch=self.settings.default_branch
        )
        self.namespace_validation_repo.create(
            namespace_options=namespace_options,
            delimiters=delimiters,
            repo_separator=repo_separator
        )
        self.settings.namespace_validation_repo = self.namespace_validation_repo
        return self.namespace_validation_repo
