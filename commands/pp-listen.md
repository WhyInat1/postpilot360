---
description: "Run brand and keyword listening: mentions, sentiment, themes, competitor moves from public data, and early crisis signals."
argument-hint: "[today | week | topic]"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Listening

Scope: $ARGUMENTS (default: today)

Use agent `postpilot360:social-listening-analyst` with skills `postpilot360:listening-report` and `postpilot360:competitor-benchmark`.

1. `listening_scan` (MCP) or `postpilot listen` if your engine has them; plus `comments_fetch` on recent own posts and web search for public mentions.
2. Record each mention with source, link, date, sentiment and topic; read every negative item.
3. Check signals: negative spike (3x usual), safety or legal claims, misinformation, leads, recurring questions. Escalate per the skill.
4. For `week`: write `reports/listening-week-NN.md` with themes, competitor moves (public data only) and three opportunities.

Never like, follow, comment on or reply to competitor accounts. Read-only command.
