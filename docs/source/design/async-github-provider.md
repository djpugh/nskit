# Async GitHub provider design

Status: proposed, not scheduled for the current PR stack.

## Summary

Keep nskit's public API synchronous for now. If a service needs non-blocking GitHub operations, add an opt-in async provider and an async codebase facade beside the synchronous API. Do not make the existing `Codebase`, `Repo` or recipe APIs async in place.

The reason is not the `await` calls themselves. nskit currently performs provider lookups inside Pydantic validators, exposes provider calls through properties, and mixes network, Git and installer work in one synchronous flow. Those boundaries must change before the code can be async.

## What changes if GitHub becomes async

```mermaid
flowchart LR
    Caller["Async caller"] --> AsyncCodebase["AsyncCodebase"]
    AsyncCodebase --> AsyncRepo["AsyncRepo"]
    AsyncRepo --> AsyncProvider["AsyncRepoClient"]
    AsyncProvider --> GitHub["GitHub API"]
    AsyncRepo --> Threads["Thread offload"]
    Threads --> Git["GitPython"]
    Threads --> Installer["pip / virtualenv"]
    AsyncCodebase --> Namespace["Pre-loaded namespace validator"]
```

The affected contracts are:

* `RepoClient.create`, `delete`, `check_exists`, `list` and URL methods become awaitable.
* `GithubRepoClient` must stop performing organisation and user lookups in its constructor. Those calls need an async `connect` method or an async factory.
* `Repo.url`, `Repo.clone_url`, `Repo.exists` and `NamespaceValidationRepo.validator` cannot remain properties that perform I/O. Async callers need methods that can be awaited.
* `Repo` and `NamespaceValidationRepo` model validators must become pure. A validator cannot await a namespace repository clone or pull. Load the validator first and pass it into the model.
* `Codebase.clone`, `create_repo`, `delete_repo`, `create_namespace_repo` and `list_repos` need async variants.
* GitHub pagination changes from a synchronous loop to `async for` over the ghapi paginator, or explicit page requests.

The synchronous API stays supported so existing CLI and recipe users do not break.

## Options considered

### 1. Make the existing API async in place

Rejected for the current release line. It changes public method signatures, invalidates synchronous callers, and forces validation and construction to be redesigned. It also offers little benefit to CLI commands that spend most of their time in Git and pip.

### 2. Use ghapi 2.x async in a new provider

This is the natural ghapi design, but the ghapi 2.x version available in the review environment requires Python 3.11 or later. nskit currently supports Python 3.8 through 3.12. Choosing this option means either dropping older Python versions for the async path or maintaining two provider implementations.

### 3. Use an async HTTP client for the GitHub provider

This keeps Python 3.8 through 3.12 support. The provider needs a small GitHub surface: user and organisation lookup, repository get/create/delete/list, and the licence endpoint if licence fetching is included. The cost is owning pagination, error mapping and authentication instead of delegating them to ghapi.

### 4. Offload synchronous calls to threads

This keeps one implementation and avoids blocking an event loop, but it does not provide native async HTTP. It is useful for GitPython and subprocess work, where the operations are already synchronous. It should not be used to disguise the provider as async.

## Recommended shape

If there is a concrete service consumer that needs non-blocking GitHub calls:

1. Add an `AsyncRepoClient` interface beside `RepoClient`. Keep the synchronous interface unchanged.
2. Implement `AsyncGithubRepoClient` with an async `connect` method and awaitable repository operations. Use ghapi 2.x only if the project can require Python 3.11+ for that path. Otherwise use an async HTTP client.
3. Add an `AsyncCodebase` facade. Keep `Codebase` as the synchronous implementation. Do not add `asyncio.run()` wrappers to the synchronous API.
4. Load namespace data before model construction. Validation becomes a pure operation on a loaded validator.
5. Run GitPython and installer operations with `asyncio.to_thread`, or the Python 3.8-compatible executor equivalent. Bound concurrent clones. Keep installs into a shared virtualenv sequential.
6. Leave recipe rendering synchronous. `LicenseFile` should stay on the synchronous client unless there is a measured need to prefetch licences asynchronously.
7. Migrate one real consumer, measure it, then decide whether to expand the async surface.

If there is no such consumer, keep the synchronous provider and skip the async work. A bounded thread pool for concurrent clones is a smaller improvement that does not change the public API.

## Data and failure behaviour

* `RepoCreationResult` stays the result shape for both APIs. An async caller should receive the same `repo`, `path` and `recipe_output` fields.
* Provider errors remain `RepoNotFoundError`, `ProviderAuthenticationError` and `ProviderUnavailableError`. Async code must map HTTP status codes to the same types.
* A token is required before any network operation. Construction should not hide network calls.
* Cancellation must not leave a half-cloned repository or a partially installed codebase. Track created resources and clean them up as the synchronous implementation does.
* Concurrent clones need a limit and per-repository isolation. Install operations sharing one virtualenv must be serialised.

## Test approach

Use `unittest.IsolatedAsyncioTestCase`, not a new pytest async plugin.

Given a fake async GitHub transport with two pages of repositories, when the async client lists repositories, then it returns every name and stops after the empty page.

Given no token, when the async client connects, then it raises `ProviderAuthenticationError` without making a request.

Given a missing repository, when the async client checks existence, then it returns `False`; given an authentication failure, it raises `ProviderAuthenticationError`.

Given a running event loop, when `AsyncCodebase.create_repo` runs, then it does not call `asyncio.run()` and does not block the loop on Git or pip.

Given the existing synchronous callers, when the async adapter is added, then their tests and behaviour remain unchanged.

## Proposed slices

1. Record the Python-version decision and prove the chosen async transport against a local fake server.
2. Add the async provider interface and GitHub adapter, with contract tests.
3. Add async namespace loading and the async repository facade.
4. Add `AsyncCodebase`, thread-offloaded Git/installer work and cleanup behaviour.
5. Migrate one consumer and compare latency and failure behaviour with the synchronous path.

## Decision needed

Can the async path require Python 3.11 or later?

* **Yes:** use ghapi 2.x native async for the async adapter.
* **No:** use an async HTTP client for the small GitHub surface, or defer async.

The recommended answer is to defer unless a consumer needs it. If a consumer exists and Python 3.8 support must remain, use the async HTTP client.