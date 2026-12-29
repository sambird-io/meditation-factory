# Contributing

Use Python 3.11+ and a recent FFmpeg with ebur128, alimiter and libmp3lame. Install Node.js to exercise the offline worksheet JavaScript as part of the suite. From a fresh checkout run the following.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
python -m pip check
ruff check .
ruff format --check .
pytest -q
pip-audit --skip-editable
detect-secrets scan --no-verify
python -m pip wheel --no-deps . --wheel-dir dist
```

CI verifies the wheel in a second virtual environment. To repeat that check, activate a fresh environment outside the checkout, install the built wheel and run `python -I /absolute/path/to/tests/test_acceptance.py` from a temporary directory. Keep the new environment’s executable directory first on PATH. Run `detect-secrets` on the files staged for publication and check that its `results` object is empty. Review all introduced blobs for private text and media separately.

Read [the architecture](docs/ARCHITECTURE.md), [requirements](docs/REQUIREMENTS.md) and [acceptance criteria](docs/ACCEPTANCE_CRITERIA.md). Open a focused issue before a large change. Reproduce bugs with an isolated temporary workspace. Include tests for failures and interrupted writes. Keep all CI speech mocked. Preserve backwards compatibility for catalogue consumers. Update the operating guide when a command changes.

Use small conventional commits. In the pull request describe the user outcome, changes in cost or rights, commands run, and remaining risks. Include only original or properly licensed material you are entitled to contribute under the repository licence. Do not upload personal stories, generated recordings, private settings or credentials.
