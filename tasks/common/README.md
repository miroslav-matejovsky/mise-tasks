# Common tasks

Language-agnostic `mise` tasks shared across repositories.

| Task | Source | Behavior |
| --- | --- | --- |
| `default` | `tasks.toml` | Lists available tasks (`mise tasks ls`). |
| `clean` | `clean.py` | Removes `.test-results`, `.cache`, `site`, `bin`, and project `.exe` files under `MISE_PROJECT_ROOT` without following directory links or junctions. Preserves `.git`, `.venv`, and `vendor`. |
| `dev` | `dev.py` | Shows a summarized (`-s`/`--summary`) or detailed (`-d`/`--detailed`) overview of `dev/` (`plans`, `studies`, `issues`, `backlog`, `principles`) with `--limit` (default `5`; `0` disables). |
| `doctor` | `doctor.py` | Template placeholder; prints a notice that no checks are performed yet. Override locally when a project needs custom checks. |
| `gcpr` | `gcpr.py` | After a merged pull request and deleted remote branch, switches to `main`, pulls `--ff-only`, recreates `mirmat-wip`, and pushes it with upstream tracking. |
| `release` | `release.py` | Validates clean `main` matching `origin/main`, creates and pushes an annotated semver tag, and publishes a GitHub release via `gh`. |

## Requirements

- Python 3.12+ declared in consumer `[tools]` (standard library only).
- `git` on PATH for `gcpr` and `release`.
- Authenticated GitHub CLI (`gh`) for `release`.
