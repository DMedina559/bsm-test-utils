# Contributing to BSM Test Utils

Thank you for contributing to `bsm-test-utils`!

## Getting Started

```bash
python -m venv .venv
source .venv/bin/activate  # On Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e '.[dev]'
pre-commit install
```

If modifying the Go dummy Bedrock server (`src_go/`), ensure a Go toolchain is installed.

## Architecture & Standards

- **Separation of responsibilities**: Keep `src/` focused on reusable `pytest` fixtures, mock HTTP/Bedrock API helpers, and test datasets decoupled from any single BSM consumer. Keep `src_go/` lightweight, deterministic, and cross-platform (Linux & Windows).
- **Formatting, linting & typing**: Python code must pass `black`, `isort`, `flake8`, and `mypy` via pre-commit; Go code must be formatted with `gofmt`. Write concise native Sphinx/reStructuredText docstrings for public fixtures and helpers.
- **Edge cases & test isolation**: Ensure fixtures clean up temporary resources, never share mutable state across tests, handle Linux/Windows signal and executable differences, and validate malformed inputs cleanly. Never weaken dependency constraints or commit real credentials/tokens.

## Testing & Validation

**Prefer integration tests where possible** (exercising real fixture lifecycles, subprocess dummy-server execution, and end-to-end HTTP/addon flows in `tests/`), supplemented by focused unit tests for pure logic, error paths, and cleanup edge cases.

```bash
pre-commit run --all-files
pytest
```

When modifying `src_go/`:

```bash
cd src_go && go build ./...
```

## AI-Assisted Contributions

AI tools are allowed when contributing to this repository, provided the following boundaries are respected:

- **Full contributor ownership**: You are responsible for every line of code, test, and documentation you submit.
- **Read and understand everything**: Review all AI-generated code line by line and be able to explain how it works during PR review.
- **Verify locally**: Run the linters, type checks, tests, and Go build (when applicable) locally yourself before opening a PR.
- **Keep changes focused**: Avoid unreviewed bulk changes or speculative refactors outside the scope of your PR.
- **Disclosure & clean history**: Note substantial AI assistance in the PR description when helpful for reviewers, and never include chat transcripts or prompt-specific language in commits, code comments, docstrings, or docs.
- **Licensing & security**: Respect project licensing and never include real credentials, tokens, or private data in prompts or submitted files.

## Pull Requests & Commits

- Branch from `dev` (`feature/...`, `fix/...`) and target `dev`.
- Prefer smaller, focused, logical commits over a single monolithic commit that bundles everything at once; each commit should represent one coherent unit of change.
- Format commit messages and PR titles using [Conventional Commits](https://www.conventionalcommits.org/): `<type>(<optional-scope>)<!>: <lowercase concise summary>` (use `!` for breaking changes).
- Structure PR descriptions with `## Summary`, `## Breaking Changes` (when applicable), and `## Verification`.
- Keep commits, PRs, comments, and docs strictly about what the code changes do and why.
