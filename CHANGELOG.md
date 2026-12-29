# Changelog

All notable changes to PostPilot 360 are listed here. The project follows [Semantic Versioning](https://semver.org/); until 1.0, minor versions may change behaviour.

## 0.1.0 (2026-12-30)

First public release.

### Engine and command line

- Publishing to YouTube, Instagram, Facebook, LinkedIn and X through their official APIs only, with resumable, chunked uploads where the platform supports them.
- Approval queue in SQLite with an append-only audit log. Every post and every comment reply needs a named person's approval. Approval runs only in an interactive terminal and refuses inside Claude Code. MCP approval is off by default and, when turned on, needs a one-time code from `postpilot queue code <id>`.
- Fingerprint check at publish time: a change to the media or any field after approval stops the upload. Each item publishes once.
- QA check before approval: AI-sounding phrases, platform limits and hashtag caps, AI and ASCI disclosure, licences, brand words, links, and media checks (loudness, black and frozen frames, sync, size, contrast, duplicates of published media).
- Scheduler for Instagram, LinkedIn and X (`postpilot scheduler run` from launchd or cron), with a lock file, a fresh QA check, a 6-hour staleness hold, and `pause` and `resume`. Items can be held (`queue hold` and `unhold`), recovered after an interrupted publish (`queue recover`) and queued from your own text (`queue submit`).
- Trend radar, idea generation, keyword research, social listening (read-only), creative briefs, content calendar with `.ics` export.
- Copy writer with an AI-phrase cleaner; translation of captions and subtitles into Hindi, Kannada, Tamil, Telugu and Arabic (needs Claude).
- Posters, thumbnails, quote cards, story frames and carousels from a brand kit, with Noto Sans picked per Indian script; photo retouching that removes GPS by default; memes with a rights check.
- Video variants per platform, ffmpeg effects, Blender turntables, captions with faster-whisper.
- Voice-overs with Piper, Kokoro, Indic Parler-TTS or ElevenLabs, behind a commercial-licence allowlist; CC BY-SA voices are flagged as share-alike with credit required.
- Music: library import, Openverse search limited to commercial licences, original scores, beat-matched alignment to the edit's climax and end card, ducked -14 LUFS mix, beat maps and credit lines. The beat tracker and scores work on a base install.
- Rights ledger that blocks publishing on missing, expired or revoked licences.
- Per-post analytics for all five platforms, the 360 report with a 90-day median baseline, posting-time suggestions, A/B tests with a significance check, a learnings file that requires evidence, and paid social plans that never touch an ads account.
- `postpilot config show` and `set`; region and timezone detected from the computer and confirmed at `init`.
- MCP server with 45 tools (34 core, 11 music).

### The 360 Crew (Claude Code plugin)

- 29 agents in four groups (plan, make, ship and reply, measure and guard), with hard vetoes for the Brand Guardian and QA Editor.
- 36 skills and 18 slash commands, including the daily loop (`pp-daily`), the weekly loop, production, repurposing, review queue, reports, music and crisis response.
- Plugin hooks that stop agents from running approval commands.
- Example brand kit with placeholders.

### Known limits

- YouTube locks uploads from unaudited API projects to private until Google's audit passes.
- LinkedIn does not let general apps read comments on personal profile posts.
- C2PA content credentials are not kept through Pillow or ffmpeg edits.
- TikTok and Threads are not supported yet.
