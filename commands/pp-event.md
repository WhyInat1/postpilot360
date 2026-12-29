---
description: "Plan or run social coverage for an event: permissions, coverage plan, shot list, teasers, live drafts, same-day recap and BTS."
argument-hint: "<event name and dates> [plan | live | recap]"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Event coverage

Event: $ARGUMENTS

## Approval gate (applies to this whole command)

- Nothing is published and no reply is posted by this command unless a named human approves that exact item.
- Never approve anything. Approval is the human's own step, run in their terminal (see `/postpilot360:pp-review-queue`); the plugin's hooks try to stop agents approving through PostPilot, and you must never look for a way around them.
- Never switch on `auto_approve`. No likes, follows, DMs, auto-comments or other fake engagement.
- Report progress in plain words after each stage: a bar such as `[####------] 40% | Ideas | about 25 min left`, what is done, what is next, what the human must decide, and a one-line meaning for any technical term.

Use agent `postpilot360:event-coverage-producer` with skill `postpilot360:live-event-coverage`.

- **plan** (T-14 to T-1): permissions in writing (client, venue, organiser, embargo), coverage plan by phase, shot list, crew roles, named approver on the day, teaser posts into the calendar.
- **live**: quick vertical cuts (`video_variants`), story frames (`design_render(kind="story", ..., out_path=...)`), drafts queued with `video_draft(..., submit=true)`; every live post goes through `qa_check` and a named human's approval.
- **recap**: recap Reel or Short and LinkedIn post queued within 24 h; stills to `photo-editor`; BTS and case-study long-form planned; footage logged with rights and consents.

Numbers (visitors, footfall) only from organiser or client sources in the claims ledger.
