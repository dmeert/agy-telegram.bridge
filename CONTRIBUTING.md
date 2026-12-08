# Contributing

Thank you for your interest in contributing to `agy-telegram.bridge`.

## Development Setup

```bash
git clone https://github.com/dmeert/agy-telegram.bridge.git
cd agy-telegram.bridge
python3 -m venv .venv
.venv/bin/pip install -e .
```

Run the test suite:

```bash
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
```

## Guidelines

- **Keep dependencies minimal.** `python-telegram-bot` is intentionally the only runtime dependency; prefer Python's standard library for host telemetry, HTTP probes, and parsing.
- **Keep code generic and secret-free.** Never commit tokens, hardcoded usernames, home directories, private IPs, or personal automation scripts. Use `Path.home()`, environment variables, and XDG defaults.
- **Test behavioral changes.** Add or update unit tests in `tests/` for bug fixes, formatting edge cases, and configuration rules. CI runs `unittest` on Python 3.11 and 3.13 for every pull request.
- **Conventional commits.** Prefer clear commit prefixes (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`).

## Pull Request Process

1. Branch from `main` with a descriptive name (for example, `fix/utf16-clipping` or `docs/setup-guide`).
2. Keep pull requests focused on a single concern.
3. Verify tests pass locally before opening the PR.
4. Ensure CI checks (`test (3.11)` and `test (3.13)`) pass; maintainers merge via rebase or squash.

## Licensing

By contributing, you agree that your contributions are licensed under the [Apache License 2.0](LICENSE).
