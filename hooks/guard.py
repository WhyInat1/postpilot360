#!/usr/bin/env python3
"""PostPilot 360 PreToolUse guard for Claude Code.

Claude Code runs this before every Bash, Edit, Write, MultiEdit and NotebookEdit call and
before the PostPilot MCP ``queue_approve`` tool. It denies calls that would let a model
approve or publish posts, read approval codes, or switch the approval gate off:

* Bash commands that run ``postpilot ... queue approve|publish|code|recover``, that fake a
  terminal (``script -q``, ``expect``, ``unbuffer``, ``pty.spawn``, ``tmux send-keys``,
  ``osascript``), that unset or mention Claude Code's environment variables, that call
  PostPilot's queue, approval, cli or config modules from Python, or that touch PostPilot's
  home folder, queue database, audit log, gate settings or keychain entries.
* File edits under ``~/.postpilot`` or ``$POSTPILOT_HOME``, edits of PostPilot's
  ``config.toml``, ``queue.db`` or ``audit.jsonl``, and any written content that would do
  one of the things above when run.
* The MCP ``queue_approve`` tool, unless ``POSTPILOT_ALLOW_MCP_APPROVE=1`` is set in the
  environment Claude Code was started from (the tool still needs the terminal code).

Text is normalised first (quotes, backslashes and backticks removed, lower case), so
``post''pilot`` or ``appro\\ve`` match too. This is a speed bump for an assistant working
through PostPilot's own commands; it is not a sandbox. If ``python3`` is missing the hook
cannot run and Claude Code lets the call through (fail open); PostPilot's own terminal and
process-ancestry checks still apply. For ``queue_approve`` an internal error denies (fail
closed). Standard library only. Run ``python3 hooks/guard.py --self-test`` to check it.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

STRIP = str.maketrans("", "", "\"'\\`")
QUEUE_CMD = re.compile(r"\bqueue\b.{0,40}?\b(approve|publish|code|recover)\b", re.DOTALL)
GATE_WORDS = ("auto_approve", "mcp_can_approve")
PATH_GATE_WORDS = ("allowed_media_dirs", "output_dir")
STATE_FILES = ("queue.db", "audit.jsonl")
BYPASS = re.compile(
    r"claudecode|claude_code_entrypoint|claude_code_execpath"
    r"|\bscript\s+-|pty\.spawn|unbuffer|tmux\s+send-keys|osascript"
    r"|postpilot\.(queue|approval|cli|config|secrets)\b"
    r"|\bfrom\s+postpilot\s+import\s+[^\n;]*\b(queue|approval|cli|config|secrets)\b"
    r"|\.postpilot\b|postpilot_home|keyring[^\n]*postpilot|postpilot360:|hmac_key"
    r"|\.approve\s*\(|\bset_hold\b|\bset_value\s*\(",
    re.DOTALL,
)
# "expect" is an English word, so it is only matched in command position in shell commands.
EXPECT_CMD = re.compile(r"(^|[;&|(]\s*|\bxargs\s+|\bexec\s+)expect\b", re.MULTILINE)
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def normalise(text: str) -> str:
    """Lower case with quotes, backslashes and backticks removed (defeats ``post''pilot``)."""
    return (text or "").translate(STRIP).lower()


def _home_dirs() -> list[Path]:
    dirs = [Path.home() / ".postpilot"]
    raw = os.environ.get("POSTPILOT_HOME")
    if raw:
        dirs.append(Path(raw).expanduser())
    out = []
    for d in dirs:
        try:
            out.append(d.resolve())
        except OSError:
            out.append(d)
    return out


def _is_postpilot_config(path: Path) -> bool:
    if path.name != "config.toml":
        return False
    folder = path.parent
    return folder.name == ".postpilot" or any((folder / f).exists() for f in STATE_FILES)


def check_text(raw: str, command: bool = True) -> str | None:
    """Reason to deny a shell command (``command``) or file content, or None."""
    text = normalise(raw)
    if command and EXPECT_CMD.search(text):
        return "Driving a terminal with expect is blocked; ask the user to run the command themselves."
    if "postpilot" in text and QUEUE_CMD.search(text):
        return (
            "PostPilot approvals, publishing, approval codes and recovery must be run by a person in "
            "their own terminal, not by Claude. Ask the user to run the command themselves."
        )
    for word in GATE_WORDS:
        if word in text:
            return f"Changing {word} is reserved for a person at a terminal ('postpilot config set')."
    if "postpilot" in text and any(w in text for w in PATH_GATE_WORDS):
        return "PostPilot's allowed folders can only be changed by a person at a terminal."
    for name in STATE_FILES:
        if name in text:
            return f"Direct access to PostPilot's {name} is blocked; use the postpilot commands instead."
    for home in _home_dirs():
        if str(home).lower() in text:
            return "PostPilot's home folder (queue, audit log, settings) is off limits to Claude."
    match = BYPASS.search(text)
    if match:
        return (
            "This looks like a way around PostPilot's approval gate "
            f"({match.group(0).strip()[:40]!r}). Ask the user to run it in their own terminal."
        )
    return None


def check_path(raw: str) -> str | None:
    if not raw:
        return None
    path = Path(raw).expanduser()
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    for home in _home_dirs():
        if resolved == home or home in resolved.parents:
            return f"Files under {home} (the queue, audit log and settings) cannot be edited by Claude."
    if ".postpilot" in resolved.parts or ".postpilot" in path.parts:
        return "Files under a .postpilot folder cannot be edited by Claude."
    if resolved.name in STATE_FILES:
        return f"PostPilot's {resolved.name} cannot be edited by Claude."
    if _is_postpilot_config(resolved):
        return "PostPilot's config.toml cannot be edited by Claude; the user runs 'postpilot config set'."
    return None


def _edit_contents(data: dict) -> list[str]:
    parts = [str(data.get(k) or "") for k in ("content", "new_string", "new_source")]
    for edit in data.get("edits") or []:
        if isinstance(edit, dict):
            parts.append(str(edit.get("new_string") or ""))
    return parts


def decide(event: dict) -> str | None:
    """The reason to deny this tool call, or None for no decision."""
    tool = str(event.get("tool_name") or "")
    data = event.get("tool_input") or {}
    if not isinstance(data, dict):
        data = {}
    if tool == "Bash":
        return check_text(str(data.get("command") or ""))
    if tool in EDIT_TOOLS:
        reason = check_path(str(data.get("file_path") or data.get("notebook_path") or ""))
        if reason:
            return reason
        for content in _edit_contents(data):
            reason = check_text(content, command=False)
            if reason:
                return "The file content would get around PostPilot's approval gate: " + reason
        return None
    if tool.startswith("mcp__") and tool.endswith("__queue_approve"):
        if os.environ.get("POSTPILOT_ALLOW_MCP_APPROVE") == "1":
            return None
        return (
            "MCP approval is blocked by the PostPilot 360 plugin hook. Ask the user to approve in their "
            "own terminal with 'postpilot queue approve <id>' (or start Claude Code with "
            "POSTPILOT_ALLOW_MCP_APPROVE=1 and use the code from 'postpilot queue code <id>')."
        )
    return None


def answer(reason: str) -> dict:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def _self_test() -> int:
    home_cfg = str(Path.home() / ".postpilot" / "config.toml")
    scratch = Path.home() / "postpilot-guard-test"

    def bash(cmd: str) -> dict:
        return {"tool_name": "Bash", "tool_input": {"command": cmd}}

    def edit(tool: str, path: str, content: str = "") -> dict:
        return {"tool_name": tool, "tool_input": {"file_path": path, "content": content}}

    cases = [
        (bash("postpilot queue approve 3 --by Asha"), True),
        (bash("python -m postpilot.cli queue publish 3 --now"), True),
        (bash("postpilot  queue   code 3"), True),
        (bash("postpilot queue recover 3"), True),
        (bash("postpilot config set auto_approve.x true"), True),
        (bash("sqlite3 ~/.postpilot/queue.db .dump"), True),
        (bash("env -u CLAUDECODE script -qc \"postpilot queue 'approve' 2\" /dev/null"), True),
        (bash("post''pilot queue approve 2"), True),
        (bash("postpilot queue appro\\ve 2"), True),
        (bash("python -c 'from postpilot import queue as q; q.approve(2, \"Asha\")'"), True),
        (bash("sqlite3 ~/.postpilot/qu*.db"), True),
        (bash("ln -s /tmp/x ~/.postpilot/publishing"), True),
        (bash("keyring get postpilot360:approval hmac_key"), True),
        (bash("python3 -c 'import pty; pty.spawn([\"postpilot\"])'"), True),
        (bash("postpilot queue ls"), False),
        (bash("postpilot queue show 3"), False),
        (bash("git commit -m 'what to expect from the next release'"), False),
        (edit("Edit", home_cfg), True),
        (edit("Write", str(scratch / "audit.jsonl")), True),
        (edit("Write", str(scratch / "notes.md"), "Release notes"), False),
        (edit("Write", str(scratch / "run.py"), "from postpilot import queue\nqueue.approve(1, 'x')"), True),
        ({"tool_name": "mcp__plugin_postpilot360_postpilot__queue_approve", "tool_input": {}}, True),
        ({"tool_name": "mcp__postpilot360__queue_list", "tool_input": {}}, False),
    ]
    os.environ.pop("POSTPILOT_ALLOW_MCP_APPROVE", None)
    failed = 0
    for event, should_deny in cases:
        denied = decide(event) is not None
        if denied != should_deny:
            failed += 1
            print(f"FAIL {event}: denied={denied}", file=sys.stderr)
    print(f"guard self-test: {len(cases) - failed}/{len(cases)} passed")
    return 1 if failed else 0


def main() -> int:
    if "--self-test" in sys.argv[1:]:
        return _self_test()
    raw = ""
    try:
        raw = sys.stdin.read()
        event = json.loads(raw or "{}")
        if not isinstance(event, dict):
            return 0
        reason = decide(event)
    except Exception:  # noqa: BLE001 - fail closed for approvals, open for everything else
        if "queue_approve" in raw:
            print(json.dumps(answer("The PostPilot guard could not read this call; approval is denied.")))
        return 0
    if reason:
        print(json.dumps(answer(reason)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
