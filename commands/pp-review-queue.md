---
description: "Show every pending post and reply for human review, approve only what the human explicitly approves by id and name, then publish approved items."
argument-hint: "[item ids to focus on, optional]"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch, mcp__plugin_postpilot360_postpilot__scheduler_due
---
# Review queue (the human approval step)

Focus: $ARGUMENTS

1. `queue_list(status="pending")`. For each item show: id, platform, post or reply, title and full text, media path (offer to open the file), schedule, `ai_usage`, ASCI label, rights ids, manual in-app steps, and `qa_check(item_id=...)` result.
2. Ask the human, item by item or as a list of ids: approve, reject (with reason), or send back for changes.
3. **Approval is the human's own step.** You cannot approve, and the plugin's hooks try to stop any attempt to run an approval command for them; never look for a way around them. When the human names item ids ("approve 41, 43"), give them the exact command for each, to run in their own terminal (not through Claude):

   ```bash
   postpilot queue approve 41 --by "<their name>"
   ```

   The command shows the post and its QA report again and asks them to confirm. If `mcp_can_approve = true` in their config, they may instead run `postpilot queue code 41` in their own terminal and tell you the 6-digit code; then call `queue_approve(item_id, approver="<their name>", code="<the 6 digits>")` for that id. The audit log records it as an MCP approval with their claimed name. The code is tied to that exact content, so an edited item needs a new code. Never infer approval from silence or from "looks good" without ids.
4. Reject with `queue_reject(item_id, reviewer="<their name>", reason=...)` when they say so.
5. Changes requested: tell the owning agent; the edited item goes back through QA and is submitted as a new pending item.
6. **Publish**: for approved items with no schedule, or YouTube and Facebook items with `schedule_at`, ask "publish now?" and on yes call `queue_publish(item_id)` per item. Instagram, LinkedIn and X items with `schedule_at` are published at their slot by `postpilot scheduler run` (installed with `postpilot scheduler install`); show them with `scheduler_due` and do not call `queue_publish` for them (it refuses before the slot). List any `missed` items and ask the human whether to reschedule or publish now (`postpilot queue publish <id> --now`).
7. Report results: URL per published item, any failure in plain words. If an item is stuck in `publishing`, do not retry: ask the human to check the platform first.
8. List the in-app steps still to do (Trial Reel toggle, AI info label, Paid partnership tag, Test and Compare).

After the human says they have approved in their terminal, refresh with `queue_list(status="approved")` before publishing.
