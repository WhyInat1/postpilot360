---
description: "Create, check or read out a growth experiment (titles, thumbnails, hooks, captions, posting times, Trial Reels)."
argument-hint: "<new \"hypothesis\" | status | readout <id>>"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Experiments

Request: $ARGUMENTS

Use agent `postpilot360:growth-lead` and skill `postpilot360:growth-experiments`.

- **new**: write hypothesis, primary metric, arms, minimum sample (`sample_size_per_variant`), end date; prefer native tests (YouTube Test and Compare, Instagram Trial Reels); register with `postpilot growth experiment new` or `ExperimentLog().add(...)`; at most 2 live per platform.
- **status**: list live experiments with arms, sample so far and days left.
- **readout**: `growth_experiment_analyze(experiment_id)`; report lift, p-value, whether there is enough data; propose a learning (keep, test, drop) with evidence. "No difference" is a result.

No test of misleading titles or thumbnails, no undisclosed AI arm, no spend.
