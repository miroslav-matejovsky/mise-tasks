# Go tasks

Go development, linting, testing, and dependency tasks shared across Go repositories.

| Task | Source | Behavior |
| --- | --- | --- |
| `all` | `tasks.toml` | Runs `clean`, `tidy`, `fmt`, `vet`, `deadcode`, `arch-lint`, `lint`, and `test` in order; stops on failure. |
| `tidy` | `tasks.toml` | Runs `go mod tidy`. |
| `fmt` | `tasks.toml` | Formats Go packages with `go fmt ./...`. |
| `vet` | `tasks.toml` | Runs `go vet ./...`. |
| `deadcode` | `deadcode.py` | Checks `./cmd/...` with `deadcode`; fails on findings or tool errors. |
| `arch-lint` | `tasks.toml` | Checks package dependencies using `.go-arch-lint.yml`. |
| `lint` | `tasks.toml` | Runs `golangci-lint run ./...`. |
| `test` | `test.py` | Runs Go unit tests with `gotestsum`, streaming output and saving a UTF-8 log to `.test-results/unit-<timestamp>.log`. |
| `run` | `tasks.toml` | Starts the application with `go run ./cmd/...`. |
| `vendor` | `tasks.toml` | Runs `go mod tidy` and `go mod vendor`. |
| `deps` | `tasks.toml` | Tidies modules and lists direct dependencies with available updates. |

## Requirements

- Include `tasks/common` alongside `tasks/go` (needed by `all` for `clean`).
- Declare Go, Python 3.12+, `golangci-lint`, `deadcode`, `gotestsum`, and `go-arch-lint`
  in the consumer repository's `[tools]`.
- Consumer repositories that do not use `./cmd/...` or `.go-arch-lint.yml` can override
  individual tasks (such as `run` or `all`) inline in `.mise/config.toml`.
