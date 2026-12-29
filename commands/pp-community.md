---
description: "Run a comment sweep: fetch and triage comments, log leads, draft replies into the approval queue."
argument-hint: "[platform or post id, optional]"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Community sweep

Scope: $ARGUMENTS

## Approval gate (applies to this whole command)

- Nothing is published and no reply is posted by this command unless a named human approves that exact item.
- Never approve anything. Approval is the human's own step, run in their terminal (see `/postpilot360:pp-review-queue`); the plugin's hooks try to stop agents approving through PostPilot, and you must never look for a way around them.
- Never switch on `auto_approve`. No likes, follows, DMs, auto-comments or other fake engagement.
- Report progress in plain words after each stage: a bar such as `[####------] 40% | Ideas | about 25 min left`, what is done, what is next, what the human must decide, and a one-line meaning for any technical term.

1. Agent `postpilot360:community-manager`, skills `postpilot360:community-reply` and `postpilot360:lead-handoff`.
2. `comments_fetch(platform, post_id, limit)` for YouTube and Instagram; ask the human to paste Facebook, LinkedIn and X comments.
3. Triage: lead, question, praise, complaint, spam, abuse, crisis. Crisis stops the sweep and runs `postpilot360:crisis-response`.
4. Draft specific replies; queue YouTube and Instagram replies with `comment_reply_draft(...)` (they stay `pending`); give paste-ready drafts for other platforms.
5. Lead notes for the sales contact; recurring questions to `content-strategist`.
6. Tell the human how many replies wait in `/postpilot360:pp-review-queue`.
