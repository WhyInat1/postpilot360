---
description: "Turn today's trends and your pillars into scored content ideas, with the Creative Director's kill list and picks."
argument-hint: "[number of ideas or theme, optional]"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Ideas

Use agents `postpilot360:content-strategist` then `postpilot360:creative-director`, with skill `postpilot360:trend-to-idea`. Input: $ARGUMENTS

1. Read today's `trend_digest.md`; if missing, run the steps of `/postpilot360:pp-trends` first.
2. `trends_ideas(max_ideas=10, niche_only=True)` as raw material (each idea has `niche_hits` and `relevance`); add ideas from pillars, recurring audience questions and the event calendar.
3. Score each: relevance line, risk, STEPPS total, awareness level, pillar, three angles, formats, effort, days useful.
4. Creative Director kills weak ideas with a one-line reason and picks 2 to 4 for production.
5. Save `ideas.json` in today's workspace and show the human a table: idea, score, pillar, formats, verdict.

Read-only command: it queues nothing.
