---
description: "Transcreate an item's captions, titles, subtitles and VO script into Hindi, Kannada, Tamil, Telugu, Hinglish or Gulf Arabic."
argument-hint: "<item id or text> [languages, e.g. hi,kn,ar]"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# Localize

Request: $ARGUMENTS

Use agent `postpilot360:localization-editor` with skill `postpilot360:localization-transcreation`.

1. Load the English copy pack, SRT and VO script; lock glossary terms (brand, products, clients).
2. Draft with `localize_text` / `localize_subtitles` (MCP) or `postpilot localize` if your engine has them; otherwise write the transcreation.
3. Transcreate hooks; keep numbers, claims, ASCI labels and AI disclosures identical.
4. Cultural check; SRT timing and line length; RTL layout for Arabic on designs.
5. Native-speaker review for first-time languages or sensitive posts.
6. `qa_check` per localized caption; hand files to `video-editor`, `voice-producer` and `publishing-manager`.

Drafting only: localized drafts go through QA and the normal approval queue.
