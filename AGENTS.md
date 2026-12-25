# BSM Test Utils — Agent & Contributor Guide

Follow [CONTRIBUTING.md](CONTRIBUTING.md) when modifying this repository.

`bsm-test-utils` provides shared `pytest` fixtures, mock HTTP/Bedrock API helpers, test datasets/addons, and the Go dummy Bedrock server (`src_go/`) used across BSM test suites.

## Architecture & Separation of Responsibilities

- **Python package (`src/`)**: Reusable fixtures, mock APIs, world/addon builders, and validation helpers. Keep utilities generic and decoupled from internal implementation details of any single BSM consumer.
- **Go dummy server (`src_go/`)**: Lightweight cross-platform fake Bedrock server binary for process/lifecycle integration testing. Keep behavior deterministic and fast to start/stop.

## Code Quality, Edge Cases & Standards

- Inspect existing fixtures, builders, and consumers before editing.
- Account for edge cases: Linux and Windows executable/signal handling, temp directory cleanup, isolated fixtures (no shared mutable state across tests), deterministic ports/timeouts, and malformed archive/manifest inputs.
- Format and typecheck Python with `black`, `isort`, `flake8`, and `mypy` (configured in `.pre-commit-config.yaml`).
- Write concise native Sphinx/reStructuredText docstrings for public fixtures and helpers, documenting setup/teardown side effects and failure modes.
- Keep `src_go/` formatted with `gofmt` and verify builds when changing Go code.
- Never weaken dependency constraints, and never commit real credentials, tokens, or secrets.

## Testing & Verification

- **Prefer integration tests where possible** (exercising real fixture lifecycles, subprocess dummy-server execution, and end-to-end HTTP/addon flows in `tests/`), supplemented by focused unit tests for pure logic, error paths, and cleanup edge cases.
- Run before submitting:

```sh
pre-commit run --all-files
pytest
```

When modifying `src_go/`:

```sh
cd src_go && go build ./...
```

## Git, Commits & Pull Requests

- Branch from `dev` (`feature/...`, `fix/...`) and target `dev`.
- Prefer smaller, focused, logical commits over a single monolithic commit that bundles everything at once; each commit should represent one coherent unit of change.
- Use Conventional Commits for commit messages and PR titles (`<type>(<optional-scope>)<!>: <lowercase concise summary>`), with `!` for breaking changes.
- Format PR descriptions with `## Summary`, `## Breaking Changes` (when applicable), and `## Verification` (exact commands run).
- Keep commits, PRs, code comments, docstrings, and docs strictly about what the code changes do and why — never include chat-specific language or internal tracking references.
