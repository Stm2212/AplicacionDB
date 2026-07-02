# Contributing

## Code Style

- Python: [Ruff](https://docs.astral.sh/ruff/) with default rules (E, F, I, N, W, UP).
- JavaScript: ES modules, no frameworks.

Run lint before committing:

```bash
make lint
```

## Commit Messages

Use conventional commits: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`.

## Pull Requests

1. Branch from `main`.
2. Keep changes focused — one feature/fix per PR.
3. Add or update tests.
4. Run `make test` and `make lint` before submitting.
