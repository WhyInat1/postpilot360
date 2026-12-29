"""Shared fixtures: every test runs as if a person were at a plain terminal outside Claude Code."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _neutral_environment(monkeypatch):
    # The approval gate refuses to run inside Claude Code; tests that check that set these again.
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    monkeypatch.delenv("POSTPILOT_ALLOW_MCP_APPROVE", raising=False)
    # Defaults for region and time zone come from the machine; pin them for stable tests.
    monkeypatch.setenv("TZ", "UTC")
    # CliRunner is not a TTY; approvals in tests act as if typed at a real terminal.
    from postpilot import approval

    monkeypatch.setattr(approval, "stdio_is_tty", lambda: True)
    # The suite may itself run under Claude Code; the ancestry check is tested on its own.
    monkeypatch.setattr(approval, "claude_ancestor", lambda: None)
    # Downloads resolve the host and refuse private addresses (SSRF guard). Tests use mocked
    # hosts such as cdn.example.org, so skip DNS here; test_security.py checks the real guard.
    from postpilot.music import sources

    monkeypatch.setattr(sources, "check_public_host", lambda url: None)
    try:
        from postpilot.design import fonts

        fonts._fc_covering.cache_clear()
    except ImportError:  # pragma: no cover
        pass
