---
description: "Search-optimise a video or post: keywords by intent, title, description, tags, chapters, end screen, playlists, alt text and social search wording."
argument-hint: "<item id, video path or topic>"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__platform_status, mcp__plugin_postpilot360_postpilot__queue_list, mcp__plugin_postpilot360_postpilot__trends_scan, mcp__plugin_postpilot360_postpilot__trends_ideas, mcp__plugin_postpilot360_postpilot__analytics_summary, mcp__plugin_postpilot360_postpilot__qa_check, mcp__plugin_postpilot360_postpilot__growth_suggest_times, mcp__plugin_postpilot360_postpilot__growth_experiment_analyze, mcp__plugin_postpilot360_postpilot__comments_fetch
---
# SEO

Target: $ARGUMENTS

Use agent `postpilot360:search-seo-specialist` with skills `postpilot360:youtube-seo` and `postpilot360:social-search-keywords`.

1. Keywords: `seo_keywords` (MCP) or `postpilot seo` if your engine has them; otherwise `trends_scan(niche_only=true)` plus web research on how buyers phrase the question.
2. YouTube: primary keyword in the first 40 characters of the title and first 150 of the description, chapters (00:00, three or more, 10 s or longer), tags within 500 characters, captions, end screen (videos 25 s or longer), playlist.
3. Instagram, Facebook, LinkedIn: keyword in caption opening, on-screen text, alt text; hashtag caps.
4. `qa_check` on the result; hand the SEO sheet to `youtube-lead` and `copy-chief`.

Read-only command: it queues nothing.
