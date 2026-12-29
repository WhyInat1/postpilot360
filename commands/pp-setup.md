---
description: "Set up PostPilot 360 for a brand: check the engine, connected platforms and approver, and create the brand kit files the crew reads."
argument-hint: "[brand name]"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Setup

Brand: $ARGUMENTS

1. Check the engine: `platform_status`. If the tool is missing, tell the human to install the engine (`pip install "postpilot360[mcp] @ git+https://github.com/WhyInat1/postpilot360"`), run `postpilot init`, and restart Claude Code.
2. Show which platforms are connected and how to connect the rest (`postpilot connect <platform>`; guides in `docs/platforms/`). Be honest about platform approvals: YouTube uploads from unverified API projects stay private until Google's audit; Meta app review; LinkedIn Community Management API; X paid API.
3. Create the brand kit from `${CLAUDE_PLUGIN_ROOT}/brand-kit.example/`: append its `[brand_kit]` table (from `brand.toml`) to `~/.postpilot/config.toml` if the config has none, and copy the other files into `~/.postpilot/brand/`. Keep `banned_words`, `competitors` and `confidential_terms` in the config table in step with `banned.txt`, `competitors.txt` and `confidential.txt`, so `qa_check` enforces them. Then walk the human through filling it: voice, banned words, pillars and target mix, competitors (kept local), confidential terms, claims ledger seed, pronunciation list, client permissions, sales contacts.
4. Record the human approver's name for this conversation, and remind them that `auto_approve` stays off.
5. Suggest the first run: `/postpilot360:pp-trends`, then `/postpilot360:pp-daily`.

Do not write any secret or token into these files; tokens live in the OS keychain via `postpilot connect`.
