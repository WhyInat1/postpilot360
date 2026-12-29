---
description: "Run today's PostPilot 360 social loop up to the human approval batch: numbers, trends, ideas, briefs, production, QA and queue."
argument-hint: "[focus or platforms, optional]"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Daily loop

Act as `postpilot360:head-of-social` (read `${CLAUDE_PLUGIN_ROOT}/agents/head-of-social.md` first) and run today's loop in Asia/Kolkata time. Extra focus from the user: $ARGUMENTS

## Approval gate (applies to this whole command)

- Nothing is published and no reply is posted by this command unless a named human approves that exact item.
- Never approve anything. Approval is the human's own step, run in their terminal (see `/postpilot360:pp-review-queue`); the plugin's hooks try to stop agents approving through PostPilot, and you must never look for a way around them.
- Never switch on `auto_approve`. No likes, follows, DMs, auto-comments or other fake engagement.
- Report progress in plain words after each stage: a bar such as `[####------] 40% | Ideas | about 25 min left`, what is done, what is next, what the human must decide, and a one-line meaning for any technical term.

## Steps

1. **Set up**: `platform_status`; read `~/.postpilot/learnings.yaml`, this week's `~/.postpilot/calendar/`, and the brand kit in `~/.postpilot/brand/`. If the brand kit is missing, stop and suggest `/postpilot360:pp-setup`.
2. **Numbers** (agent `postpilot360:analytics-lead`): `analytics_summary(days=1)` and the anomaly note.
3. **Listening** (agent `postpilot360:social-listening-analyst`): overnight mentions and any crisis signal. A crisis signal stops the loop and runs skill `postpilot360:crisis-response`.
4. **Trends and search terms** (agents `postpilot360:trend-research-analyst`, `postpilot360:search-seo-specialist`): `trend_digest.md` with 10 to 15 sourced topics.
5. **Ideas** (agents `postpilot360:content-strategist`, `postpilot360:creative-director`): 10 scored ideas, kill list, pick 2 to 4 against today's calendar slots.
6. **Briefs** (`creative-director` with the platform leads): `brief_create` plus `brief.yaml` per item.
7. **Production** (dispatch in parallel to the owners named in each brief: `copy-chief`, `visual-designer`, `photo-editor`, `video-editor`, `vfx-3d-artist`, `meme-producer`, `voice-producer`, `localization-editor`, `executive-voice-writer`; `producer` keeps the board and manifests).
8. **QA**: platform leads' checklists, then `postpilot360:qa-editor` and `postpilot360:brand-guardian`. Any veto sends the item back to its owner; two failed rounds go to the human.
9. **Queue**: `postpilot360:publishing-manager` submits passing items with `queue_submit` (with `ai_usage`, `rights_ids`, `brief_id`, `manual_steps`).
10. **Hand over**: show the human the batch summary and tell them to run `/postpilot360:pp-review-queue`. List in-app steps and anything they must decide.
11. **Day close later**: at 21:30 write `~/.postpilot/workspace/YYYY-MM-DD/daylog.md` (what shipped, early numbers, issues).

To run this unattended each morning, schedule `claude -p "/postpilot360:pp-daily"` with cron or launchd, or a scheduled task in the Claude app. The run stops at the approval batch by design.
