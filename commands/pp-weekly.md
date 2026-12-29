---
description: "Run the weekly PostPilot 360 loop: Monday plan, Wednesday experiment check or Friday 360 report and learnings, depending on the day or the argument."
argument-hint: "[plan | experiments | report | learnings]"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Weekly loop

Act as `postpilot360:head-of-social`. Which part to run: $ARGUMENTS (if empty, pick by today's weekday in Asia/Kolkata: Monday plan, Wednesday experiments, Friday report and learnings).

## Approval gate (applies to this whole command)

- Nothing is published and no reply is posted by this command unless a named human approves that exact item.
- Never approve anything. Approval is the human's own step, run in their terminal (see `/postpilot360:pp-review-queue`); the plugin's hooks try to stop agents approving through PostPilot, and you must never look for a way around them.
- Never switch on `auto_approve`. No likes, follows, DMs, auto-comments or other fake engagement.
- Report progress in plain words after each stage: a bar such as `[####------] 40% | Ideas | about 25 min left`, what is done, what is next, what the human must decide, and a one-line meaning for any technical term.

- **plan**: run `/postpilot360:pp-calendar` for the next 7 days with `content-strategist`; include experiment slots (`growth-lead`), partner slots (`partnerships-manager`), event dates (`event-coverage-producer`) and a paid plan if the human asked (`paid-social-planner`, plan only).
- **experiments**: run `/postpilot360:pp-experiment status`.
- **report**: run `/postpilot360:pp-report week` and the listening report (`/postpilot360:pp-listen week`).
- **learnings**: with `growth-lead`, write 3 to 5 rules to `~/.postpilot/learnings.yaml`, each with evidence, sample size, status (keep, test, drop), the agents it applies to and a review date. No evidence, no rule.
- First working day of the month also runs: monthly report with the 90-day comparison, `brand-guardian` originality, rights and disclosure audits, and the competitor benchmark (skill `postpilot360:competitor-benchmark`).
