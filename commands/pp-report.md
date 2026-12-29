---
description: "Build the 360 report (week, month or a custom number of days) with own-baseline comparisons and five actions."
argument-hint: "[week | month | <days>]"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch, mcp__plugin_postpilot360_postpilot__report360_build, mcp__plugin_postpilot360_postpilot__learnings_add, mcp__plugin_postpilot360_postpilot__learnings_list
---
# 360 report

Period: $ARGUMENTS (default: week)

Use agent `postpilot360:analytics-lead` and skill `postpilot360:analytics-360-report`.

1. `report360_build(days=7 | 30 | <days>)` for KPIs, week-over-week, the 90-day median baseline per platform with outlier flags (2x above or half below the median), top and bottom posts and best hours, for every connected platform.
2. Copy the report's notes about missing permissions or API plans into the report as they are; never estimate those numbers.
3. Add cohorts (pillar, format, hook pattern, length, slot, language), experiments (`growth-lead`), community and leads (`community-manager`), listening themes (`social-listening-analyst`), compliance (`brand-guardian`).
4. End with at most five actions, each tied to a metric and an owner. Record the ones backed by enough data with `learnings_add` (outcome, numbers, sample sizes, links).
5. Save `~/.postpilot/reports/week-NN.md` (or `month-YYYY-MM.md`) and show the headline and actions to the human.

It queues nothing; the only thing it writes besides the report is `learnings.yaml`.
