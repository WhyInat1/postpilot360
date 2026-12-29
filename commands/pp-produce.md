---
description: "Take one idea from brief to QA-passed, queued drafts for every target platform."
argument-hint: "<idea id or one-line idea>"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Produce an item

Idea: $ARGUMENTS

## Approval gate (applies to this whole command)

- Nothing is published and no reply is posted by this command unless a named human approves that exact item.
- Never approve anything. Approval is the human's own step, run in their terminal (see `/postpilot360:pp-review-queue`); the plugin's hooks try to stop agents approving through PostPilot, and you must never look for a way around them.
- Never switch on `auto_approve`. No likes, follows, DMs, auto-comments or other fake engagement.
- Report progress in plain words after each stage: a bar such as `[####------] 40% | Ideas | about 25 min left`, what is done, what is next, what the human must decide, and a one-line meaning for any technical term.

1. **Brief** (`postpilot360:creative-director`): one-screen `brief.yaml` plus `brief_create`; claims by ledger id; `ai_usage` expected.
2. **Packaging and plan** with the platform leads: `youtube-lead` (titles, thumbnails, SEO with `search-seo-specialist`), `shortform-lead` (beat sheet), `linkedin-x-lead` (post format).
3. **Make** in parallel: `copy-chief` (copy pack), `visual-designer` and `photo-editor` (stills, carousels, thumbnails), `video-editor` (edit recipe and variants), `vfx-3d-artist` (renders, labelled "Concept render" if unbuilt), `voice-producer` (VO with a licensed engine), `meme-producer` (if a meme fits), `localization-editor` (if languages are planned).
4. **Manifest and rights** (`postpilot360:producer`): every file with sha256, `rights_id`, `ai_usage`, maker.
5. **QA**: platform checklists, `postpilot360:qa-editor`, `postpilot360:brand-guardian`. Fix and repeat until both pass or two rounds fail (then ask the human).
6. **Queue** (`postpilot360:publishing-manager`): `queue_submit` per platform with `ai_usage`, `rights_ids`, `brief_id`, `variant_of`, `manual_steps`.
7. Tell the human the item is waiting in `/postpilot360:pp-review-queue`, with previews and in-app steps.
