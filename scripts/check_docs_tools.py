"""Check that every MCP tool named in the docs exists in the code.

Run from the repo root:  python scripts/check_docs_tools.py

It reads the live tool list from postpilot.mcp_server.TOOLS and
postpilot.music.mcp_tools.TOOLS, then scans README.md, CONTRIBUTING.md,
docs/, agents/, skills/ and commands/ for:

1. full plugin tool ids (mcp__plugin_postpilot360_postpilot__<name>), which
   must all exist;
2. old tool names listed in .rename_map.json (or the built-in map below),
   which must no longer appear anywhere;
3. backticked snake_case names that share a prefix with a real tool
   (queue_, music_, trends_ ...) but are not tools. These are printed as
   warnings to review by hand, because some are config keys or fields.

Exit code 1 when a hard error is found.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

DEFAULT_RENAMES = {
    "draft_from_video": "video_draft",
    "make_variants": "video_variants",
    "ideas_from_trends": "trends_ideas",
    "meme_make": "meme_create",
    "reply_draft": "comment_reply_draft",
}

# Backticked names that look like tools but are known non-tool identifiers.
ALLOWED_NON_TOOLS = {
    "brief_id", "queue_id", "video_id", "media_qa", "comments_enabled",
    "growth_lead", "design_extra", "music_extra", "voice_licences",
}

SCAN = ["README.md", "CONTRIBUTING.md", "CHANGELOG.md", "docs", "agents", "skills", "commands"]
PLUGIN_ID = re.compile(r"mcp__plugin_postpilot360_postpilot__([a-z0-9_]+)")
TICKED = re.compile(r"`([a-z][a-z0-9]*(?:_[a-z0-9]+)+)(?:\([^`]*\))?`")


def load_tools() -> list[str]:
    import postpilot.mcp_server as m
    import postpilot.music.mcp_tools as mt

    return [f.__name__ for f in m.TOOLS] + [f.__name__ for f in mt.TOOLS]


def load_renames() -> dict[str, str]:
    path = ROOT / ".rename_map.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data.get("mcp_tools"), dict):  # the code fixer's format
            data = data["mcp_tools"]
        return {old: new for old, new in data.items() if isinstance(new, str) and old != new}
    return dict(DEFAULT_RENAMES)


def files() -> list[Path]:
    out: list[Path] = []
    for entry in SCAN:
        p = ROOT / entry
        if p.is_file():
            out.append(p)
        elif p.is_dir():
            out.extend(sorted(p.rglob("*.md")))
    return out


def main() -> int:
    tools = set(load_tools())
    renames = load_renames()
    pending = {old for old in renames if old in tools}
    # While the code still carries the old names, accept the new ones.
    accepted = set(tools) | {renames[o] for o in pending}
    if pending:
        print(f"note: code still exports old names {sorted(pending)}; new names accepted for now")
    prefixes = {t.split("_", 1)[0] for t in accepted}

    errors: list[str] = []
    warnings: list[str] = []
    for path in files():
        rel = path.relative_to(ROOT)
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for name in PLUGIN_ID.findall(line):
                if name not in accepted:
                    errors.append(f"{rel}:{n}: unknown plugin tool id '{name}'")
            for old in renames:
                if re.search(rf"(?:(?<![a-z0-9_])|(?<=__)){re.escape(old)}(?![a-z0-9_])", line):
                    errors.append(f"{rel}:{n}: old tool name '{old}' (now '{renames[old]}')")
            for name in TICKED.findall(line):
                if name in accepted or name in renames or name in ALLOWED_NON_TOOLS:
                    continue
                if name.split("_", 1)[0] in prefixes:
                    warnings.append(f"{rel}:{n}: '{name}' looks like a tool name but is not one")

    for w in warnings:
        print("warning:", w)
    for e in errors:
        print("error:", e)
    print(f"{len(accepted)} tools known, {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
