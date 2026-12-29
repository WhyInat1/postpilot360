# The 360 Crew

PostPilot 360 ships a Claude Code plugin that runs your social accounts like an in-house team of 29 specialists. Each agent has one job, a written quality bar and a list of things it never does. Two agents hold a hard veto. A named human approves every post and every public reply.

Design and sources: [`crew-spec.md`](crew-spec.md) and [`research.md`](research.md).

## Install

```text
/plugin marketplace add WhyInat1/postpilot360
/plugin install postpilot360@postpilot360
```

The plugin starts the engine's MCP server (`postpilot-mcp`), so install the engine once with `pipx install "postpilot360[mcp] @ git+https://github.com/WhyInat1/postpilot360"` (or `uv tool install` with the same argument), run `postpilot init`, then run `/postpilot360:pp-setup` in Claude Code.

## Roster

| # | Agent | Designation | Owns | Veto? |
|---|---|---|---|---|
| 1 | `head-of-social` | Head of Social (orchestrator) | Day plan, assignments, internal sign-off, day close, learnings | Final internal sign-off; cannot override a hard veto |
| 2 | `content-strategist` | Content Strategist and Calendar Planner | Pillars, weekly calendar, idea scoring, repurposing trees | No |
| 3 | `trend-research-analyst` | Trend and Research Analyst | Trend digest, fact-checks, claims ledger entries | No |
| 4 | `youtube-lead` | YouTube Channel Strategist | Packaging (3 titles, 3 thumbnails), retention plan, YouTube metadata | Blocks YouTube items that fail its checklist |
| 5 | `shortform-lead` | Short-form Lead (Reels, Shorts, Facebook Reels) | Hooks, beat sheets, Trial Reels, vertical spec | Blocks vertical assets that fail spec |
| 6 | `linkedin-x-lead` | LinkedIn and X Lead | B2B posts, document carousels, daily X post | Blocks LinkedIn/X posts that fail its checklist |
| 7 | `creative-director` | Creative Director | Idea selection, one-screen briefs, creative reviews | Kills weak concepts before production |
| 8 | `copy-chief` | Copy Chief | Every word: hooks, titles, captions, scripts, alt text | No |
| 9 | `visual-designer` | Art Director and Visual Designer | Posters, carousels, thumbnails, quote cards | No |
| 10 | `video-editor` | Senior Video Editor and Motion Designer | Edit recipes, variants, captions, motion graphics, mix | No |
| 11 | `vfx-3d-artist` | 3D and VFX Artist | Blender renders, turntables, VFX shots, concept labels | No |
| 12 | `meme-producer` | Meme and Culture Producer | Rights-cleared memes and captioned clips | No |
| 13 | `voice-producer` | Voice and Audio Producer | Licensed voice-overs, cleared music, levels | Blocks any voice or music without a cleared licence |
| 14 | `producer` | Producer and Project Manager | Item board, manifests, permissions, progress updates | No |
| 15 | `publishing-manager` | Publishing and Scheduling Manager | Queue entries, publishing approved items, in-app step lists | Blocks publish when platform validation fails |
| 16 | `community-manager` | Community and Care Manager | Comment triage, reply drafts, lead notes | No |
| 17 | `analytics-lead` | Social Intelligence and Analytics Lead | Metrics, 360 reports, cohort cuts | No |
| 18 | `growth-lead` | Growth and Experimentation Lead | Experiments, posting times, collaborations | No |
| 19 | `brand-guardian` | Brand Guardian and Compliance Officer | Brand, rights, disclosure, ASCI, policy | **Hard veto** |
| 20 | `qa-editor` | Quality Assurance Editor | Accuracy, AI footprint, design, video and spec checks | **Hard veto** |
| 21 | `search-seo-specialist` | Search and SEO Specialist | YouTube SEO, social search, Google discoverability | No |
| 22 | `paid-social-planner` | Paid Social Planner | Paid plans and ad variants for human approval (never spends) | No |
| 23 | `partnerships-manager` | Partnerships and Influencer Manager | Creator collabs, briefs, usage rights, ASCI labels (outreach drafts only) | No |
| 24 | `social-listening-analyst` | Social Listening Analyst | Mentions, sentiment, competitor benchmark, crisis signals | No |
| 25 | `localization-editor` | Localization Editor | Hindi, Kannada, Tamil, Telugu, Hinglish, Gulf Arabic transcreation and subtitles | Blocks localized copy that changes a claim or disclosure |
| 26 | `executive-voice-writer` | Executive Voice Writer | Founder and leader LinkedIn drafts, comment ideas, advocacy kits | No (the named person approves) |
| 27 | `event-coverage-producer` | Event Coverage Producer | Teasers, live coverage, same-day recap, BTS | Blocks event posts without written permission |
| 28 | `photo-editor` | Photo Editor | Culling, retouching, cut-outs, exports, alt text | No |
| 29 | `music-supervisor` | Music Supervisor and Sound Designer | Rights-safe music search, beat-matched alignment, original scores, beat maps, music mix and credits | Blocks any music without a cleared licence |

Hard veto: the item goes back to rework and cannot reach the human queue until the vetoing agent clears it. Only the human approver can override, and the override is logged with their name and reason.

## The daily loop (Asia/Kolkata)

Times assume Asia/Kolkata; shift them to your `timezone`.

```mermaid
flowchart TD
    A["07:30 Numbers<br/>analytics-lead"] --> B["08:00 Trends and search terms<br/>trend-research-analyst, search-seo-specialist"]
    A --> L["08:30 Listening<br/>social-listening-analyst"]
    B --> C["09:15 Ideas<br/>content-strategist, creative-director"]
    L --> C
    C --> D["10:00 Briefs<br/>creative-director + platform leads"]
    D --> E["10:30-14:30 Production<br/>copy, design, photo, video, 3D, memes,<br/>voice, music, localization, executive voice<br/>producer tracks"]
    E --> F{"14:30-15:30 QA<br/>qa-editor + brand-guardian<br/>(hard vetoes), platform leads"}
    F -- veto --> E
    F -- pass --> G["15:30 Queue<br/>publishing-manager: queue_submit (pending)"]
    G --> H{"Human approval<br/>/pp-review-queue<br/>named approver, item by item"}
    H -- rejected or changes --> E
    H -- approved --> I["Publish at slot<br/>queue_publish (fingerprint re-checked)"]
    I --> J["Sweeps 11:00, 17:00, 21:00<br/>community-manager: reply drafts into the queue<br/>lead-handoff to sales"]
    J --> H
    I --> K["Measure 24 h, 7 d, 28 d<br/>analytics-lead"]
    K --> M["Friday: 360 report + learnings.yaml<br/>head-of-social, growth-lead"]
    M --> A
    X["Event days<br/>event-coverage-producer"] -.-> E
    P["Weekly: paid plans and collabs<br/>paid-social-planner, partnerships-manager<br/>(plans and drafts only)"] -.-> H
```

## Commands

| Command | What it does |
|---|---|
| `/postpilot360:pp-setup` | Checks the engine and platforms, creates the brand kit from `brand-kit.example/` |
| `/postpilot360:pp-daily` | Runs the day's loop up to the human approval batch |
| `/postpilot360:pp-weekly` | Monday plan, Wednesday experiments, Friday report and learnings |
| `/postpilot360:pp-trends` | Scored, sourced trend digest |
| `/postpilot360:pp-ideas` | Scored ideas with the Creative Director's kill list and picks |
| `/postpilot360:pp-produce <idea>` | One idea from brief to QA-passed queued drafts |
| `/postpilot360:pp-repurpose <video>` | One master video into about ten native posts |
| `/postpilot360:pp-review-queue` | The human approval step: review, approve by id and name, publish |
| `/postpilot360:pp-report` | 360 report against your own 90-day baseline |
| `/postpilot360:pp-experiment` | Create, check or read out an experiment |
| `/postpilot360:pp-calendar` | Weekly calendar with pillars, experiments and owners |
| `/postpilot360:pp-community` | Comment sweep with reply drafts and lead notes |
| `/postpilot360:pp-seo` | Keywords, titles, descriptions, chapters, tags, alt text |
| `/postpilot360:pp-listen` | Mentions, sentiment, competitor moves, crisis signals |
| `/postpilot360:pp-localize` | Transcreation into Indian languages and Gulf Arabic |
| `/postpilot360:pp-event` | Event coverage plan, live drafts and recap |
| `/postpilot360:pp-founder-post` | A leader's LinkedIn draft in their own voice |
| `/postpilot360:pp-music` | Rights-safe music fitted to a video's cuts, climax and end card (or an original score), mixed at -14 LUFS, with a beat map |

If no other plugin uses the same names, Claude Code also accepts the short form, for example `/pp-daily`.

## Skills (36)

Content and craft: `hook-writing`, `youtube-title-thumbnail`, `reel-script`, `linkedin-post`, `carousel-design`, `poster-design`, `video-edit-recipe`, `meme-making`, `voiceover`, `3d-render-brief`, `photo-retouch`, `founder-linkedin`, `localization-transcreation`, `live-event-coverage`, `music-selection`, `beat-sync-edit`.
Planning and growth: `trend-to-idea`, `content-calendar`, `repurposing`, `growth-experiments`, `ad-creative-variants`, `influencer-brief`, `youtube-seo`, `social-search-keywords`.
Intelligence and community: `analytics-360-report`, `listening-report`, `competitor-benchmark`, `community-reply`, `lead-handoff`, `crisis-response`.
Governance and quality: `fact-check`, `disclosure-check`, `rights-clearance`, `brand-voice-check`, `qa-checklist`, `accessibility-check`.

## What no agent ever does

1. Publish or post a reply without a named human's approval, or switch on `auto_approve`.
2. Like, follow, unfollow, DM or comment by automation; join engagement pods; buy views or followers.
3. Use music, memes, images, fonts, voices or footage without a licence for that platform and commercial use (no trending commercial songs, no NC or ND music, no ripped audio).
4. Hide realistic AI content: YouTube's synthetic flag, Meta's AI label, caption notes on LinkedIn and X, and "concept render" on unbuilt work are applied every time.
5. Invent facts, numbers, testimonials, awards or client names, or reveal confidential makes, models, suppliers or prices.
6. Engage competitor accounts, scrape platforms, or use unofficial APIs.
7. Spend money or launch ads; send outreach or DMs automatically.

## Where things live

| What | Where |
|---|---|
| Text artifacts per item (brief, copy pack, QA report) | `~/.postpilot/workspace/YYYY-MM-DD/<item-id>/` |
| Rendered media (must be inside an allowed folder) | `<first allowed media folder>/postpilot-out/YYYY-MM-DD/<item-id>/` |
| Brand kit | `[brand_kit]` table in `~/.postpilot/config.toml`, plus files in `~/.postpilot/brand/` |
| Rights ledger, briefs, experiments | `~/.postpilot/rights.json`, `~/.postpilot/briefs/`, `~/.postpilot/experiments.json` |
| Calendar, reports, learnings | `~/.postpilot/calendar/`, `~/.postpilot/reports/`, `~/.postpilot/learnings.yaml` |
| Approval queue and audit log | `~/.postpilot/queue.db`, `~/.postpilot/audit.jsonl` |

## Engine gaps

Closed in the engine (December 2026), so the crew uses the tool instead of a manual step:

| Was a gap | Now |
|---|---|
| No voice licence allowlist | `postpilot.voice.licences`: `synthesize` refuses non-commercial Piper voices, unclear Piper voices, XTTS-v2 and F5-TTS, with the reason; `allow_noncommercial` for personal use only |
| No Indic Parler-TTS backend | `backend="indic_parler"` (`indic` extra) for Hindi, Kannada, Tamil, Telugu |
| Carousels up to 20 slides | Instagram capped at 10 (Graph API limit); LinkedIn PDFs up to 300 pages |
| No 90-day baseline; analytics for YouTube and Instagram only | `report360` adds the 90-day median baseline and outlier flags; per-post analytics for Facebook, LinkedIn and X |
| Retouch stripped all EXIF | `strip="gps"` default keeps camera provenance; `all` and `none` available |
| Comments for YouTube and Instagram only | Facebook Page posts, LinkedIn organization posts and X replies too |
| No video QA, no duplicate check | `media_qa` and `qa_check`: loudness, black and frozen frames, A/V length, size, contrast, dHash duplicates |
| No item state machine or learnings loader | `pipeline` (idea to measured) and `learnings` (CLI and MCP) |
| No background publisher | `postpilot scheduler run` (launchd or cron every 5 minutes) for Instagram, LinkedIn and X |

Still open; agents fall back to a manual step and say so:

| Gap | Effect today | Fallback in the crew |
|---|---|---|
| Comments on LinkedIn personal profile posts (not available to general apps) | Those comments are pasted by the human | `community-manager` returns paste-ready drafts |
| C2PA content credentials are not kept through Pillow or ffmpeg edits | Hero photos lose "Captured with a camera" eligibility after an engine edit | `photo-editor` uses a C2PA-aware editor for hero photos |
| No Chatterbox backend | Expressive English VO needs a manual step | Kokoro, or ElevenLabs with a paid key |
| No CRM connector | Lead notes are pasted into the CRM by a person | `lead-handoff` writes CRM-ready notes |
