---
description: "Turn one finished video into about ten platform-native posts, each re-hooked, re-cropped and re-captioned."
argument-hint: "<path to master video inside an allowed media folder>"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Repurpose a master video

Master: $ARGUMENTS

## Approval gate (applies to this whole command)

- Nothing is published and no reply is posted by this command unless a named human approves that exact item.
- Never approve anything. Approval is the human's own step, run in their terminal (see `/postpilot360:pp-review-queue`); the plugin's hooks try to stop agents approving through PostPilot, and you must never look for a way around them.
- Never switch on `auto_approve`. No likes, follows, DMs, auto-comments or other fake engagement.
- Report progress in plain words after each stage: a bar such as `[####------] 40% | Ideas | about 25 min left`, what is done, what is next, what the human must decide, and a one-line meaning for any technical term.

1. Skill `postpilot360:repurposing`: mine the master (transcript with `postpilot.media.captions`, contact sheet) for standalone moments.
2. Draw the tree: YouTube master, 3 Shorts, 2 Reels, 1 carousel, 1 LinkedIn video, 1 LinkedIn document, 1 X post, 1 poster (adjust to connected platforms from `platform_status`).
3. `video_variants(master, presets=[...])`, then `video-editor` and `shortform-lead` re-edit each cut with its own first frame and hook; `copy-chief` writes new captions; `visual-designer` makes stills and the carousel.
4. Hash check: no two outputs share a file hash.
5. QA by `qa-editor` and `brand-guardian`; `publishing-manager` queues each with `variant_of` set to the master id.
6. Show the human the tree with slots and tell them to review in `/postpilot360:pp-review-queue`.
