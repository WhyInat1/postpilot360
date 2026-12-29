# Contributing

Thanks for helping. Bug reports, platform fixes, docs and tests are all welcome.

## Set up

```bash
git clone https://github.com/WhyInat1/postpilot360
cd postpilot360
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,mcp]"
```

You also need ffmpeg on your PATH for the media tests.

## Before you open a pull request

```bash
ruff check src tests
pytest -q
bandit -q -r src
python scripts/check_docs_tools.py
```

All four must pass. The last one checks that every MCP tool named in the README, docs, agents, skills and commands exists in the code, so rename a tool and its docs in the same pull request. CI runs the same checks on Python 3.11 to 3.14, plus `pip-audit`.

## Ground rules

- **Official APIs only.** No browser automation, scraping or unofficial endpoints. Pull requests that add them will be closed.
- **Secrets go through `postpilot.secrets`.** Never write a token to disk, a log, an exception or a `repr`. Run error text through `postpilot.secrets.redact` before showing it.
- **Nothing bypasses the approval gate.** Publishing happens only in `postpilot.queue.publish`. Platform code must not be called to publish from anywhere else. Approval paths go through `postpilot.approval`: the CLI refuses without a real terminal, and MCP approval needs the one-time code.
- **Files.** Read media only after `postpilot.config.assert_allowed`. Call external tools with argument lists; never use `shell=True`.
- **Network.** Use `httpx` with explicit timeouts, and retry 429 and 5xx responses with backoff (respect `Retry-After`).
- **Tests run offline.** Mock HTTP with `respx` and mock `googleapiclient` objects. A new module needs unit tests.
- **No telemetry**, ever.

## Style

- Python 3.11+, type hints, small modules.
- Plain comments that explain why, not what. No banners or emoji.
- Docs in plain English. Say what a feature does and what it does not do. Be honest about platform limits.
- Working on PostPilot itself with Claude Code? Disable the 360 Crew plugin in that checkout. Its safety hook blocks edits that mention the approval settings, which includes parts of this codebase.
- Agents, skills and commands live in `agents/`, `skills/` and `commands/`. Keep their frontmatter valid (`claude plugin validate --strict .`) and their examples free of real client or brand names.
- Site and brand assets: `docs/index.html` is the project site, `assets/*.html` are the sources for the banner, social preview and logo PNG. Re-render with `python scripts/render.py` (see the comment at the top of each file).

## Adding a platform

1. Add a value to `Platform` in `models.py` only if it is a new platform.
2. Implement `Publisher` from `platforms/base.py` in `platforms/<name>.py`.
3. Register it in `platforms/registry.py`.
4. Add `docs/platforms/<name>.md` with setup steps and the platform's review requirements.
5. Add tests with mocked HTTP.

## Reporting bugs

Open an issue with the command you ran, what you expected, what happened, and your OS and Python version. Remove tokens and personal data from logs before posting. Security issues go through [SECURITY.md](SECURITY.md), not public issues.

## Licence

By contributing you agree that your contribution is licensed under the MIT licence of this project.
