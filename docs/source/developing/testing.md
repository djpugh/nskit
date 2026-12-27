# Testing

## Test layers

* Unit tests live in ``tests/unit`` and should be fast, deterministic and free of network access.
* Functional tests live in ``tests/functional`` and exercise complete recipe and codebase journeys using local temporary directories.
* Live GitHub tests are skipped unless ``NSKIT_LIVE_TESTS=1`` is set. They are smoke tests, not part of the default gate.

The suite uses ``unittest.TestCase`` classes. Do not add pytest-style test functions.

## Running tests

```bash
# Unit tests
nox -t test

# Unit and functional tests, matching CI
nox -t test -- unit functional

# Direct pytest invocation
pytest tests/unit
pytest tests/functional

# Opt in to live GitHub API tests
NSKIT_LIVE_TESTS=1 pytest tests/functional/test_license_file.py
```

The test configuration is in ``pyproject.toml`` under ``[tool.pytest.ini_options]``. Keep ``python_classes`` as a list; a boolean value is invalid on current pytest versions.

## High-signal checks

Prefer tests that prove behaviour a caller can observe:

* Render every recipe and parse the generated Python and TOML. A file existing is not enough.
* Load a generated recipe through its entry point and instantiate it.
* Exercise provider error contracts: not-found, authentication failure and transport failure are different outcomes.
* Test namespace boundaries such as an incomplete valid prefix, not only complete names.
* Use temporary directories and local git repositories for integration tests. Mock subprocesses when the assertion is about command construction, not when the goal is to prove Git behaviour.
* Keep external services out of the default test run. Use a local double and leave at most one explicitly gated live smoke test.

Avoid tests that only assert internal mock call sequences. They are useful for a narrow adapter contract, but they do not prove the feature works.

## Test hygiene

* Do not define the same test method name twice in a class. The second definition replaces the first silently.
* Do not leave empty ``pass`` blocks in tests.
* Restore environment, working directory and import metadata state with context managers or ``addCleanup``.
* Do not run ``pip install`` or network calls in the default functional suite. Patch the installer or pre-commit hook when the journey under test is about files and repository state.

## Coverage

Coverage is a diagnostic, not the target. A high percentage does not compensate for missing provider, generated-output or failure-path contracts.