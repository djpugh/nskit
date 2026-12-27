# Architecture

``nskit`` has four cooperating layers:

* ``nskit.mixer`` builds a file tree from composable ``File`` and ``Folder`` objects. It can render that tree without writing it (``dryrun``), write it (``create``) or compare it with an existing tree (``validate``).
* ``nskit.recipes`` contains the built-in recipes and the ingredients that make up their files. Recipes are discovered through the ``nskit.recipes`` entry point.
* ``nskit.vcs`` manages repositories and codebases through a provider interface. It is the layer that can change local files, clone repositories, create remote repositories and install dependencies.
* ``nskit.common`` provides configuration loading, entry-point helpers, logging and context managers used by the other layers.

```mermaid
flowchart LR
    Caller["Caller"] --> Recipe["Recipe.create / dryrun"]
    Recipe --> Mixer["File and Folder tree"]
    Mixer --> Files["Local files"]

    Caller --> Codebase["Codebase.create_repo"]
    Codebase --> Provider["RepoClient provider"]
    Codebase --> Repo["Repo"]
    Repo --> Provider
    Repo --> Git["Local git repository"]
    Repo --> Installer["Language installer"]
    Provider --> GitHub["GitHub API"]
    Provider --> Azure["Azure DevOps CLI"]
```

The important boundary is between **describing** and **applying**. ``dryrun`` and ``validate`` should be safe to run repeatedly. ``create``, ``create_repo``, ``clone``, ``delete_repo`` and the post-creation hooks cross into local or remote side effects.

See [Hidden behaviour and trust boundaries][hidden-behaviour] for the details that are not obvious from the public method names.

[hidden-behaviour]: hidden-behaviour.md