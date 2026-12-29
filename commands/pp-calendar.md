---
description: "Plan or update the content calendar for the next 7 days across connected platforms, with pillars, experiments, owners and IST times."
argument-hint: "[start date YYYY-MM-DD or change request]"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Content calendar

Input: $ARGUMENTS

Use agent `postpilot360:content-strategist` and skill `postpilot360:content-calendar`.

1. `platform_status`: only connected platforms get slots.
2. Gather ideas (`ideas.json`), pillar targets, events, partner and paid plans, learnings marked `test`.
3. `calendar_plan(topics, start, platforms, out_path)` for slots at good times; `growth_suggest_times(platform)` to check.
4. Enrich each slot: pillar, format, owner, due time (24 h before slot), experiment hypothesis, trend risk.
5. Check pillar mix (plus or minus 10 points), at least 20% experiments, no asset reused unchanged.
6. Save `~/.postpilot/calendar/week-NN.yaml` and `.ics`; show the human a day-by-day table.

Planning only: it queues nothing.
