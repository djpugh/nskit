# Hidden behaviour and trust boundaries

This page records behaviour that is easy to miss when reading the public API. It is intended for people extending ``nskit`` and for agents changing it.

## Construction can perform I/O

| Operation | Hidden behaviour |
| --- | --- |
| ``Codebase()`` | Reads environment variables and ``.env``. If no provider is explicit, exactly one provider must be configured. Multiple configured providers are an error. |
| ``CodebaseSettings.provider_settings`` | Instantiates and caches the selected provider's settings on first access. |
| ``NamespaceValidationRepo.validator`` | Clones the namespace repository if needed, checks out the default branch, pulls it, reads ``namespaces.yaml`` and caches the validator. |
| ``Repo(name=..., validation_level=strict/warn)`` | Accesses the namespace validator. With a namespace repository this can clone, pull and read from disk during model validation. |
| ``GithubRepoClient(...)`` | Performs API calls to resolve the organisation or authenticated user. Uses ``ghapi`` 1.x, whose API is synchronous; ghapi 2.x is excluded until an async provider interface is designed. |
| ``LicenseFile`` content | Calls the GitHub licence API on first use and caches the result by licence. |

Prefer passing an already-loaded ``NamespaceValidator`` or a repository with a loaded validator when a caller needs validation to stay local.

## Process-wide state

``ChDir``, ``Env`` and ``TestExtension`` change process-wide state: the working directory, ``os.environ`` and ``sys.meta_path`` respectively. They are context managers, not thread-local or async-safe isolation. Do not run them concurrently in the same process.

``ChDir`` removes its temporary directory on exit. ``TestExtension`` restores the previous import metadata finder state. ``Env`` restores the environment it replaced.

Other caches are intentionally long-lived:

* ``JINJA_ENVIRONMENT_FACTORY.environment`` is created once and then reused.
* ``CodebaseSettings.provider_settings`` is cached on the settings object.
* ``_get_license_content`` uses an LRU cache.
* ``NamespaceValidationRepo.validator`` is cached on the repository object.

Tests must clear or replace these caches when they change the inputs that built them.

## Configuration precedence

``BaseConfiguration.settings_customise_sources`` applies sources in this order, highest priority first:

1. Explicit init values.
2. Environment variables.
3. JSON config files.
4. YAML config files.
5. TOML config files.
6. Dotenv values.
7. File secrets.

This means a config file overrides a value in ``.env``, while an environment variable overrides both. Provider selection also has a separate rule: set ``NSKIT_VCS_CODEBASE_VCS_PROVIDER`` when more than one provider is configured. The old implicit "last configured provider" behaviour has been removed.

## Repository creation sequence

```mermaid
sequenceDiagram
    participant Caller
    participant Codebase
    participant Repo
    participant Provider
    participant Recipe
    participant Installer

    Caller->>Codebase: create_repo(name, with_recipe)
    Codebase->>Repo: check local path and remote existence
    Codebase->>Repo: create()
    Repo->>Provider: create remote
    Repo->>Provider: clone URL
    Repo->>Repo: clone or git init
    Codebase->>Recipe: load and create
    Recipe->>Repo: write files and run hooks
    Codebase->>Repo: commit and push
    Codebase->>Installer: install dependencies
    Codebase-->>Caller: RepoCreationResult
```

If a step after the remote or local repository is created fails, ``Codebase.create_repo`` makes a best-effort cleanup of the resources it created. If cleanup also fails, it raises ``RepoCreationError`` with the original exception as the cause. A local path that already exists is rejected before creation, so cleanup does not delete a caller's existing directory.

``create_repo`` returns a ``RepoCreationResult`` with:

* ``repo``: the ``Repo`` object.
* ``path``: the local repository path.
* ``recipe_output``: the generated tree when a recipe was used, otherwise ``None``.

``Repo.create()`` returns whether it created a new remote repository. ``Repo.delete()`` now defaults to local-only deletion. ``Codebase.delete_repo()`` explicitly requests remote deletion.

## Recipe creation sequence

```mermaid
sequenceDiagram
    participant Caller
    participant Recipe
    participant PreHooks
    participant Tree
    participant PostHooks
    participant Batch

    Caller->>Recipe: create(base_path, override_path, **context)
    Recipe->>PreHooks: path and context
    PreHooks-->>Recipe: possibly changed path and context
    Recipe->>Tree: write files
    Recipe->>PostHooks: written path and context
    PostHooks-->>Recipe: possibly changed path and context
    Recipe->>Batch: write .recipe-batch.yaml with final context
    Recipe-->>Caller: generated tree
```

Pre-hooks can change where and what is written. Post-hooks run after the tree is written, so a post-hook that returns a different path does not move the files itself. The returned path is used for the batch file and the result. Hooks should make any filesystem move they require.

``.recipe-batch.yaml`` records the final context, including ``create()`` keyword overrides. It is an audit record, not a lock file.

## Provider error contract

Providers distinguish a definitive missing repository from other failures:

* ``RepoNotFoundError``: the repository does not exist.
* ``ProviderAuthenticationError``: credentials are missing or cannot be resolved.
* ``ProviderUnavailableError``: a network, CLI, response or other provider failure.

``check_exists`` returns ``False`` only for ``RepoNotFoundError``. Authentication and transport failures are not treated as a missing repository. ``list()`` returns a list or raises; it does not return ``None``.

## Trust boundaries

* Recipe entry points are arbitrary Python. Install recipes only from sources you trust.
* Recipe names and context values can influence paths and Jinja output. They are not sandboxed. In particular, a name containing ``../`` can escape the requested base path if the caller supplies it.
* ``Resource`` uses ``importlib.resources`` and can load files from any importable installed package named by a recipe.
* ``PythonInstaller`` runs ``pip install`` and ``PrecommitInstall`` runs ``pip`` and ``pre-commit``. Repository build backends and hooks therefore execute with the caller's permissions.
* ``Repo.commit`` and the installers use argument lists rather than ``shell=True``. User-supplied git paths are placed after ``--``.
* ``Logger.log_inputs`` can record function arguments. Do not use it on functions that receive tokens, passwords or personal data.

## Versioning

Version resolution is split between build time and runtime:

1. PDM's SCM integration reads ``[tool.pdm.version]`` and writes ``_version.py`` during the build.
2. At runtime, ``nskit`` imports ``__version__`` from that generated module.
3. If the module is absent, such as in an unbuilt source checkout, the fallback is ``0.0.0``.

The generated Python project recipe uses the same pattern. There are no runtime ``setuptools_scm`` calls, function-local fallback imports, or installed-metadata lookups.