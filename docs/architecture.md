# Architecture

PostPilot 360 is a single Python package that runs on your machine. There is no server component and no account with us. State lives in `POSTPILOT_HOME` (default `~/.postpilot`); secrets live in the OS keychain.

## Flow

```
 trends/  seo/  listening/  briefs/          research and planning (read-only)
     \      |       |         /
      v     v       v        v
   content/ (writer, cleaner)  localize/      words
   design/  memes/  media/  vfx/  voice/      visuals, video, audio
                    |
                    v
   queue.submit ──> pending ──(person: queue.approve)──> approved
                      │            │
                      │     qa.qa_check: ai_tells, platform_limits,
                      │     disclosure, rights, brand_voice, links,
                      │     media + duplicate (qa.media_check)
                      │     (block unless override reason; audited)
                      v
               queue.publish: re-hash, path check, rights check,      <── scheduler.run (IG, LinkedIn, X
               Publisher.validate (incl. disclosure), Publisher.publish     at schedule_at; recheck_qa, lock)
                      │
         platforms/<name>.Publisher   or   community.ReplyPublisher (reply items)
                      │
              published | failed ──> audit log
                      │
   analytics/ (per-post metrics, report360,     ──> growth/ (times, experiments,
               90-day median baseline)               calendar, ads plan drafts)
                      │
                      v
   learnings.yaml (learnings.py) ──> read by planning at the next loop

   pipeline.py tracks each content item: idea -> brief -> in_production -> qa ->
   pending_approval -> approved -> scheduled -> published -> measured (sign-off stages
   proven by the queue)
```

The CLI (`cli.py`, `cli_studio.py`) and the MCP server (`mcp_server.py`) are front ends over the same functions. Neither can publish, or post a comment reply, without going through `queue.publish`.

## Modules

| Module | Role |
|---|---|
| `models.py` | Shared types: `Platform`, `AIUsage`, `PostDraft`, `PublishResult`, `MediaInfo`, `TrendItem`, `TopicIdea`. `PostDraft.fingerprint()` hashes every field that changes what goes live plus the media and thumbnail bytes. Fields added after 0.1 (`ai_usage`, `rights_ids`, `asci_label`, `reply_link`, `manual_steps`) are hashed only when set, so older drafts keep their fingerprints; `brief_id` and `variant_of` are bookkeeping and not hashed. `PostDraft.item_type` is `post` or `reply` (from `extra`). |
| `config.py` | `Settings` loaded from `config.toml` (`extra="forbid"`, including the optional `[brand_kit]` table), `get_settings()` (cached), `init_config()`, and `assert_allowed()` for the folder allow-list. |
| `secrets.py` | Keychain storage and `redact()` for error text. |
| `disclosure.py` | AI disclosure rules per platform (YouTube flag; caption note; Meta "AI info" manual step) and ASCI label placement. Used by every publisher's `validate()` and by QA. |
| `queue.py` | SQLite approval queue, QA gate, rights check, publish gate and append-only audit log. |
| `approval.py` | Keeps approval in human hands: the CLI refuses to approve without an interactive terminal or from inside Claude Code, and MCP approval (off by default) needs a one-time code that `postpilot queue code <id>` prints, tied to the item's fingerprint. |
| `qa/checklist.py` | `qa_check(draft) -> QAReport` with pass/warn/block per check. Reads text, config, the local rights ledger and (for drafts with media) the media file. |
| `qa/media_check.py` | Media QA: one ffmpeg pass for EBU R128 loudness (`ebur128`), `blackdetect` and `freezedetect`; A/V stream lengths; resolution and aspect per platform; YouTube 1080p and bitrate floor (`hd_only` makes them blocking); image size, aspect and WCAG contrast; dHash of the image or five keyframes compared with the `media_hashes` table (filled by `queue.publish`). Exact repost = block, near duplicate = warn. |
| `pipeline.py` | Content item life cycle with validated transitions, stored in `pipeline_items` and the append-only `pipeline_transitions` table in `queue.db`, each move also audited. `approved`, `scheduled` and `published` need the linked queue items to be in that state; `sync_from_queue()` moves items forward. |
| `learnings.py` | `learnings.yaml` loader and writer: rule, outcome (worked, did_not_work, mixed), status (keep, test, drop), evidence (required), evidence links, crew ids, platforms, dates. |
| `scheduler.py` | Publishes approved Instagram, LinkedIn and X items whose `schedule_at` has passed, through `queue.publish(require_approved=True, recheck_qa=True)`, under an exclusive lock on `scheduler.lock`. Items more than 6 hours late are held and audited as `scheduler_missed`. `install()` writes a launchd agent (macOS, with `--yes`) or returns a cron line. |
| `rights/ledger.py` | JSON ledger of licences (`POSTPILOT_HOME/rights.json`): record, check per platform, revoke, audit. |
| `briefs/brief.py` | `Brief` model saved as `POSTPILOT_HOME/briefs/<id>.json`. |
| `platforms/` | `Publisher` implementations for YouTube, Instagram, Facebook, LinkedIn and X, and `registry.get_publisher()`. |
| `community/comments.py` | Comment fetch (YouTube `commentThreads.list`, Instagram `/{media}/comments`, Facebook `/{post}/comments`, LinkedIn `/rest/socialActions/{post}/comments` for organization posts, X recent search on `conversation_id`), triage, reply drafts, and `ReplyPublisher` (YouTube `comments.insert`, Instagram `/{comment}/replies`, Facebook `/{comment}/comments`, LinkedIn nested comment as the organization, X `POST /2/tweets` with `reply`) used only by `queue.publish`. LinkedIn personal profile comments are unsupported (the API does not allow them). |
| `trends/` | YouTube, Google Trends and Reddit sources, merged and scored by `radar.scan()`; `radar.trends_ideas()`. |
| `seo/keywords.py` | Keyword candidates and scores from YouTube most-popular, Google Trends, niche and `search.list` counts; `check_copy()`; chapters from SRT or transcripts. |
| `listening/scan.py` | Public mentions from YouTube search, Reddit search and RSS feeds; lexicon sentiment (optional Claude); crisis flag; Markdown report. Read-only. |
| `content/` | `writer.drafts_from_video()` / `drafts_from_idea()`; `cleaner` removes AI phrasing and enforces length limits; `llm` wraps the optional Anthropic client. |
| `localize/translate.py` | Caption and SRT transcreation (hi, kn, ta, te, ar) through Claude with protected links, handles, hashtags and brand names; SRT timing untouched. |
| `design/` | Brand kit, contrast checks, poster, quote, thumbnail, story and carousel renderers (Playwright or Pillow), and `retouch` for photo prep, crops, background removal and alt text. |
| `memes/` | Meme captions on images and video with a rights check. |
| `media/` | `probe` (ffprobe), `presets`, `transcode.video_variants()`, `captions`, `thumbnails`, `srt` (parse and write). |
| `vfx/` | ffmpeg effect presets (`PRESETS`, `make_effect`, `parse_effect_spec`), speed ramps, and headless Blender. Blender-side scripts live in `vfx/blender_scripts/` under GPL-3.0-or-later and are run as a separate process. |
| `voice/` | Text-to-speech backends (Piper, Kokoro, Indic Parler-TTS, ElevenLabs on request), the licence allowlist in `voice/licences.py` checked by `synthesize()` before any audio is made (`allow_noncommercial=True` for personal use only), and voice-over mixing with ducking. |
| `analytics/` | Account totals (`summary.collect_summary()`; Facebook, LinkedIn and X are summed from per-post numbers), per-post fetchers for all five platforms (`youtube`, `instagram`, `facebook`, `linkedin`, `x`), and `report360` (`collect_post_metrics()`, `build_360()`, week over week plus a 90-day median baseline with outlier flags, Markdown/HTML output). Fetchers that take `notes` report missing permissions or API plans instead of failing. |
| `growth/` | Posting-time suggestions, A/B experiment log, weekly calendar (JSON/ICS), and `ads_plan` (draft-only paid social plans with UTM links). |
| `cli.py`, `cli_studio.py`, `cli_ops.py` | Typer app. Core: `init`, `connect`, `status`, `trends`, `ideas`, `draft`, `variants`, `queue ...`, `analytics`. Studio: `design`, `retouch`, `voice`, `vfx`, `meme`, `seo`, `listen`, `localize`, `brief`, `rights`, `comments`, `report360`, `growth`, `ads-plan`. Ops: `pipeline`, `learnings`, `qa media`, `scheduler`. |
| `mcp_server.py` | MCP tools over the same functions; works with the `mcp` SDK v1 (`FastMCP`) and v2 (`MCPServer`). Every file path is checked against the allow-list. |

Optional modules are imported lazily. If one is missing or broken, the commands that need it print a short message and the rest keep working.

## The publish gate

States: `pending`, `approved`, `rejected`, `publishing`, `published`, `failed`.

1. `submit(draft)` resolves the media and thumbnail paths, checks they are inside an allowed folder, computes the fingerprint and stores the item as `pending`. Identical content already queued for the same platform is refused unless `allow_duplicate` is set. If `auto_approve` is on for the platform, the item is stored as `approved` and the audit log records that the config approved it.
2. `approve(id, approver, override_reason=None)` needs a non-empty name. It runs the QA checklist, re-computes the fingerprint and refuses if the media changed since submission. Blocking QA issues refuse the approval unless a reason is given; the override and the skipped issues are written to the audit log as `qa_override`. A `failed` item can be approved again for a retry. Comment replies are never auto-approved.
3. `reject(id, by, reason)` closes an item for good.
4. `publish(id)`:
   - refuses `published` and `publishing` items;
   - accepts only `approved` items (or `pending` ones when `auto_approve` is on and the caller did not ask for `require_approved`; the MCP tool always asks);
   - moves the item to `publishing` with a conditional `UPDATE ... WHERE status = ?`, so two processes cannot both start it;
   - refuses Instagram, LinkedIn and X items whose `schedule_at` is still in the future (the scheduler publishes them at their slot) unless `allow_early` is set (CLI `--now`);
   - with `recheck_qa` (always set by the scheduler) runs the QA checklist again and refuses on blocking issues unless the approval was a recorded QA override;
   - re-checks the folder allow-list and the fingerprint, refuses if any `rights_ids` record is missing, expired, revoked or not cleared for the platform, then asks the publisher to `validate()` the draft against the probed media (this includes the AI disclosure rules);
   - calls `Publisher.publish()` (or `ReplyPublisher.publish()` for reply items) and stores the `PublishResult` as `published` or `failed`;
   - after a successful post with media, stores the file's SHA-256 and perceptual hashes in `media_hashes` for later duplicate checks.

Every step appends to the `audit_log` table and to `audit.jsonl`. Refusals are written in their own transaction, so they stay in the table even though the refused change is rolled back. The table has triggers that abort any `UPDATE` or `DELETE`. Free-text fields (error messages, reasons) are redacted before they are written. The database, the JSONL file and the config file are created with mode `0600`, and `POSTPILOT_HOME` with `0700`.

If the process dies during an upload the item stays in `publishing`. It is not retried automatically, because the platform may already have the post. Check the platform, then reject the item or submit it again.

## Files in POSTPILOT_HOME

| File | Contents |
|---|---|
| `config.toml` | Settings. No secrets. |
| `queue.db` | Queue items, the audit table, published media hashes and the content pipeline (SQLite, WAL mode). |
| `audit.jsonl` | One JSON object per audit event. |
| `media/` | Default allowed media folder. |
| `rights.json` | Rights ledger (mode 0600). |
| `briefs/` | Creative briefs, one JSON file each. |
| `experiments.json` | A/B experiment log. |
| `reports/` | `report360.md/.html` and `listening.md`. |
| `ads/` | Paid social plan drafts (`.json` and `.md`). |
| `learnings.yaml` | What worked and what did not, with evidence (mode 0600). |
| `voice_licences.toml` | Optional: licences you declare for your own voices. |
| `voices/` | Piper `.onnx` voices. |
| `scheduler.lock` | Held by a running `postpilot scheduler run`. |
| `logs/` | launchd output from the scheduler. |

## Network

Only official endpoints: Google APIs (`www.googleapis.com`, `oauth2.googleapis.com` for YouTube Data and Analytics), `graph.facebook.com`, `graph-video.facebook.com` and `rupload.facebook.com`, `api.linkedin.com`, `api.x.com`, the Google Trends RSS feed (`trends.google.com`), Reddit's OAuth API (`www.reddit.com/api/v1/access_token`, `oauth.reddit.com`) if enabled, RSS feeds you list in `listening_feeds`, the Anthropic API if you install the `ai` extra and store a key, and ElevenLabs only when chosen as the voice backend. Optional libraries download their models on first use (faster-whisper, Kokoro and Indic Parler-TTS from Hugging Face, the last pinned to reviewed commits; rembg from its GitHub releases). Media QA, the pipeline, learnings and the scheduler make no network calls of their own (the scheduler calls the platform publishers). The paid social planner makes no network calls at all. HTTP calls use explicit timeouts and back off on 429 and 5xx responses.
