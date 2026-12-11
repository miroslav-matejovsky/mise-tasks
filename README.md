# mise-en-place tasks

Personal shared [mise](https://mise.jdx.dev/) tasks consumed from other repositories via
Remote Git task includes (`task_config.includes`).

## Task packs

- [tasks/common](tasks/common/README.md): language-agnostic tasks (`default`, `clean`,
  `dev`, `doctor`, `gcpr`, `release`).
- [tasks/go](tasks/go/README.md): Go tasks (`all`, `tidy`, `fmt`, `vet`, `deadcode`,
  `arch-lint`, `lint`, `test`, `run`, `vendor`, `deps`).

## Using in a consumer repository

Remote `git::` task includes are experimental in mise and require
`[settings] experimental = true` in the consumer's config. Consumer repositories must also
declare their own `[tools]` (including Python 3.12+ for the shared Python file tasks).

Example `.mise/config.toml` for a Go repository:

```toml
[settings]
experimental = true

[env]
GOFLAGS = "-mod=mod"

[tools]
go = "1.27.5"
python = "3.15.2"
golangci-lint = "2.15.0"
"go:golang.org/x/vuln/cmd/govulncheck" = "1.10.0"
"go:golang.org/x/tools/cmd/deadcode" = "0.53.0"
"go:gotest.tools/gotestsum" = "1.13.0"
"go:github.com/fe3dback/go-arch-lint" = "1.19.2"
gh = "latest"

[task_config]
includes = [
  "git::https://github.com/miroslav-matejovsky/mise-tasks.git//tasks/common?ref=v0.1.0",
  "git::https://github.com/miroslav-matejovsky/mise-tasks.git//tasks/go?ref=v0.1.0",
  # Append ".mise/tasks" last if the repository also defines project-local file tasks.
]
```

Pin includes to a semver tag (`?ref=v0.1.0`) rather than a moving branch so mise's remote
git cache stays predictable. Multiple includes from the same repo and ref share one cached
clone.

### Overriding tasks locally

- Inline `[tasks.<name>]` entries in the consumer's `.mise/config.toml` always override
  included tasks.
- Defining `task_config.includes` replaces mise's default `.mise/tasks` discovery. Add
  `".mise/tasks"` as the last entry in `includes` when a repository has local file tasks
  or wants local script overrides.
- Composite tasks such as `all` invoke local overrides automatically.

## Developing this repository

Note on local checkout directory name: `mise-tasks` is one of mise's built-in default task
directory names. If this repository is checked out in a folder literally named `mise-tasks`
next to other projects (for example `~/dev/personal/mise-tasks`), mise will treat it as a
parent task directory for sibling repositories under the same parent folder. Clone it under
a different local folder name (for example `git clone ... shared-mise-tasks`) or rename the
repository to avoid leaking `tasks:*` into sibling projects.

Install tools and run the test suite:

```text
mise trust
mise install
mise run all
```

Python task scripts must keep LF line endings (`.gitattributes`), a `#!/usr/bin/env python`
shebang, and executable permissions in Git (`git add --chmod=+x -- tasks/<pack>/<name>.py`).

Cut a new tagged release from a clean `main` branch with:

```text
mise run release 0.1.0
```
