# Contributing to JoyDance

[Report a bug](https://github.com/kzvdar42/joydance/issues/new/choose) with steps to reproduce it. For pairing or gameplay issues, include the Just Dance edition, platform, pairing method, and Bluetooth controller model. To share logs, use [safe debug mode](README.md#debug-logs-for-bug-reports) and review the relevant excerpt before posting it.

## Set up the project

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), clone your fork, and run these commands from the project directory. JoyDance uses Python 3.14.

```sh
uv sync --locked
uv run --locked dance.py
```

## Format and lint Python

Run Ruff before opening a pull request. GitHub Actions checks formatting and lint across the project.

```sh
uv run --locked --only-group style ruff format path/to/file.py
uv run --locked --only-group style ruff check
```

## Run the tests

```sh
uv run --locked python -m unittest discover -s tests
```

For browser UI changes, also run the JavaScript checks with Node.js.

```sh
node --experimental-vm-modules --test tests/test_ip_address.mjs tests/test_jd23_ui.mjs
```

## Open a pull request

- Create a feature branch from `dev`, push it to your fork, and open a pull request targeting `dev`.
- Keep each PR focused on one change and link the related issue when there is one.
- Describe how you verified the change. For pairing, scoring, or controller changes, include the game editions, platforms, pairing methods, and controllers you tested. List any scenarios that still need hardware testing.
- When dependencies change, include the updated `pyproject.toml` and `uv.lock`.
