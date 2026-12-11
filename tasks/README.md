# Tasks

Published `mise` task packs organized by scope:

- [common](common/README.md): language-agnostic workflow and utility tasks.
- [go](go/README.md): Go build, lint, test, and dependency tasks.

Each directory contains a `tasks.toml` file (mise task-file format) and executable Python
file tasks using only the Python 3.12+ standard library.

Keep Python file tasks executable in Git with `git add --chmod=+x -- tasks/<pack>/<name>.py`.
