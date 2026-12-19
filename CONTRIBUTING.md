# Contributing

Use Python 3.11+ and a recent FFmpeg with ebur128, alimiter and libmp3lame. From a fresh checkout run the following.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
ruff check .
ruff format --check .
pytest -q
pip-audit --skip-editable
detect-secrets scan --no-verify
python -m pip wheel --no-deps . --wheel-dir dist
```

Read [the architecture](docs/architecture.md) and [roadmap](docs/plan.md). Open a focused issue before a large change. Reproduce bugs with an isolated temporary workspace. Include tests for failures and interrupted writes. Keep all CI speech mocked. Preserve backwards compatibility for catalogue consumers. Update the operating guide when a command changes.

Use small conventional commits. In the pull request describe the user outcome, changes in cost or rights, commands run, and remaining risks. Include only original or properly licensed material you are entitled to contribute under the repository licence. Do not upload personal stories, generated recordings, private settings or credentials.
