"""Who is at the keyboard? Checks that keep approvals in human hands.

Two mechanisms live here:

* :func:`human_terminal_problem` says why the current process is *not* a person at a
  terminal: stdin or stdout is not a TTY, or the process runs inside Claude Code
  (``CLAUDECODE`` / ``CLAUDE_CODE_ENTRYPOINT`` are set in every shell Claude starts). The CLI
  refuses approvals, early publishing and gate settings when it returns a reason.
* Approval codes for MCP. When ``mcp_can_approve`` is on, the MCP ``queue_approve`` tool
  still needs a 6-digit code that only ``postpilot queue code <id>`` prints, and only in a
  real terminal. The code is an HMAC of the item id and its fingerprint under a random key
  kept in the OS keychain, so it is tied to that exact content and cannot be guessed from
  the queue database or the audit log.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets as _secrets
import sys

from postpilot.errors import PostPilotError

CLAUDE_ENV_VARS = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")
CODE_DIGITS = 6
MAX_BAD_CODES = 5  # per item and fingerprint
MAX_BAD_CODES_GLOBAL = 20  # all items, 24 hours; 'postpilot queue code' unlocks
_KEY_NAMESPACE = "approval"
_KEY_NAME = "hmac_key"


class ApprovalError(PostPilotError, PermissionError):
    """An approval step was refused (no terminal, wrong code, too many attempts)."""


def _isatty(stream: object) -> bool:
    try:
        return bool(stream.isatty())  # type: ignore[attr-defined]
    except (AttributeError, ValueError, OSError):
        return False


def stdio_is_tty() -> bool:
    """True when both stdin and stdout are terminals."""
    return _isatty(sys.stdin) and _isatty(sys.stdout)


def claude_env_var() -> str | None:
    """Name of the first Claude Code environment variable that is set, if any."""
    for name in CLAUDE_ENV_VARS:
        if os.environ.get(name):
            return name
    return None


MAX_ANCESTORS = 64
Ancestor = tuple[str, list[str]]  # (executable path, argv)


def _base(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1].lower()


def is_claude_process(exe: str, argv: list[str], execpath: str | None = None) -> bool:
    """True when an (executable, argv) pair is the Claude Code CLI.

    Only the executable and the first two arguments are looked at, so a shell whose
    command text merely mentions "claude" is not mistaken for Claude Code.
    """
    heads = [exe, *argv[:2]]
    if execpath and any(h and os.path.normcase(h) == os.path.normcase(execpath) for h in heads):
        return True
    if _base(exe) in {"claude", "claude.exe"} or (argv and _base(argv[0]) in {"claude", "claude.exe"}):
        return True
    return any("@anthropic-ai/claude-code" in h.replace("\\", "/").lower() for h in heads if h)


def _linux_ancestors() -> list[Ancestor]:
    out: list[Ancestor] = []
    pid = os.getppid()
    for _ in range(MAX_ANCESTORS):
        if pid <= 1:
            break
        base = f"/proc/{pid}"
        try:
            with open(f"{base}/stat", encoding="utf-8", errors="replace") as fh:
                stat = fh.read()
            ppid = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
        try:
            exe = os.readlink(f"{base}/exe")
        except OSError:
            exe = ""
        try:
            with open(f"{base}/cmdline", "rb") as fh:
                argv = [a.decode("utf-8", "replace") for a in fh.read(8192).split(b"\0") if a]
        except OSError:
            argv = []
        out.append((exe, argv))
        pid = ppid
    return out


def _ps_ancestors() -> list[Ancestor]:  # pragma: no cover - macOS and other Unix without /proc
    import shutil
    import subprocess  # nosec B404 - fixed argv

    ps = shutil.which("ps")
    if not ps:
        return []
    out: list[Ancestor] = []
    pid = os.getppid()
    for _ in range(MAX_ANCESTORS):
        if pid <= 1:
            break
        argv_cmd = [ps, "-o", "ppid=,comm=", "-p", str(pid)]
        try:
            res = subprocess.run(  # noqa: S603 - fixed argv  # nosec B603
                argv_cmd, capture_output=True, text=True, timeout=5, check=False
            )
            ppid_text, _, comm = res.stdout.strip().partition(" ")
            ppid = int(ppid_text)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            break
        out.append((comm.strip(), [comm.strip()]))
        pid = ppid
    return out


def _psutil_ancestors() -> list[Ancestor]:  # pragma: no cover - Windows, best effort
    try:
        import psutil  # type: ignore[import-untyped]
    except ImportError:
        return []
    out: list[Ancestor] = []
    try:
        for proc in psutil.Process().parents()[:MAX_ANCESTORS]:
            try:
                out.append((proc.exe() or proc.name(), list(proc.cmdline())))
            except (psutil.Error, OSError):
                out.append((proc.name(), []))
    except (psutil.Error, OSError):
        return out
    return out


def ancestors() -> list[Ancestor]:
    """Executable and argv of every ancestor process (best effort per platform)."""
    if os.path.isdir("/proc/self"):
        return _linux_ancestors()
    if os.name == "nt":  # pragma: no cover
        return _psutil_ancestors()
    return _ps_ancestors()  # pragma: no cover


def claude_ancestor() -> str | None:
    """The first ancestor process that is Claude Code, if any.

    Unsetting ``CLAUDECODE`` does not change who started the shell, so this catches
    ``env -u CLAUDECODE script -qc "postpilot queue approve ..."`` run through Claude's Bash tool.
    """
    execpath = os.environ.get("CLAUDE_CODE_EXECPATH") or None
    for exe, argv in ancestors():
        if is_claude_process(exe, argv, execpath):
            return exe or (argv[0] if argv else "claude")
    return None


def human_terminal_problem() -> str | None:
    """Why this process is not a person at a terminal, or None when it is."""
    found = claude_env_var()
    if not found and claude_ancestor():
        found = "a parent process"
    if found == "a parent process":
        return "this command was started by Claude Code (a parent process is Claude Code)"
    if found:
        return (
            f"this command runs inside Claude Code ({found} is set). A person must run it in "
            "their own terminal"
        )
    if not stdio_is_tty():
        return "this command needs an interactive terminal (stdin and stdout must be a TTY)"
    return None


def require_human_terminal(action: str) -> None:
    """Raise :class:`ApprovalError` unless a person runs this in a terminal."""
    problem = human_terminal_problem()
    if problem:
        raise ApprovalError(f"Refused to {action}: {problem}.")


# ---------------------------------------------------------------- MCP approval codes


def _key() -> bytes:
    from postpilot import secrets

    stored = secrets.get_secret(_KEY_NAMESPACE, key=_KEY_NAME)
    if not stored:
        stored = _secrets.token_hex(32)
        secrets.set_secret(_KEY_NAMESPACE, stored, key=_KEY_NAME)
    return bytes.fromhex(str(stored))


def approval_code(item_id: int, fingerprint: str) -> str:
    """The 6-digit code for one item and one exact fingerprint."""
    msg = f"postpilot-approve:{int(item_id)}:{fingerprint}".encode()
    digest = hmac.new(_key(), msg, hashlib.sha256).digest()
    number = int.from_bytes(digest[:8], "big") % (10**CODE_DIGITS)
    return f"{number:0{CODE_DIGITS}d}"


def code_matches(item_id: int, fingerprint: str, code: str | None) -> bool:
    """Constant-time comparison of a supplied code with the expected one."""
    supplied = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(supplied) != CODE_DIGITS:
        return False
    return hmac.compare_digest(supplied, approval_code(item_id, fingerprint))


__all__ = [
    "ApprovalError",
    "CLAUDE_ENV_VARS",
    "MAX_BAD_CODES",
    "approval_code",
    "claude_env_var",
    "code_matches",
    "human_terminal_problem",
    "require_human_terminal",
    "stdio_is_tty",
]
