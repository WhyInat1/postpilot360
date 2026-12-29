---
description: "Scan what India and your niche care about today and write a scored, sourced trend digest."
argument-hint: "[keywords or topic, optional]"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Trend scan

Use agent `postpilot360:trend-research-analyst`. Extra focus: $ARGUMENTS

1. `trends_scan(limit=50)` and `trends_scan(limit=50, niche_only=true)`.
2. Add India and industry calendar moments from `~/.postpilot/brand/events.yaml` if present.
3. Verify the top candidates on the open web; record URL and date for each fact.
4. Rate brand risk on every topic; flag high-risk topics to `brand-guardian` and drop them.
5. Write `~/.postpilot/workspace/YYYY-MM-DD/trend_digest.md` (10 to 15 rows: topic, score, niche fit, why now, sources with dates, risk) and the JSON twin.
6. Show the human the top 5 with one line each and the source links.

Read-only command: it queues nothing.
