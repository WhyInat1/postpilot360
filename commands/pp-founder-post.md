---
description: "Draft a LinkedIn post or comment ideas for a founder or leader in their own voice, for them to approve and post."
argument-hint: "<person> <story, memo or topic>"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Founder or leader post

Request: $ARGUMENTS

Use agent `postpilot360:executive-voice-writer` with skill `postpilot360:founder-linkedin`.

1. Load or build the voice profile `~/.postpilot/brand/voices/<person>.md` (ask for 10 past posts or messages if it does not exist).
2. Pick one real story from what the person shared; no invented anecdotes.
3. Draft the post (hook and payoff in two lines, one concrete detail, real closing question or statement), mark guessed lines, add comment ideas if asked.
4. `qa_check(platform="linkedin", text=...)`; `brand-guardian` review if it mentions clients, competitors or sensitive topics.
5. Hand the draft to the person. They approve the exact words and post from their own account (or approve it in `/postpilot360:pp-review-queue` if their LinkedIn app is connected).

Nothing is posted or commented under a person's name without their approval of the exact text.
