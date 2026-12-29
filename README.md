<p align="center">
  <img src="assets/banner.png" alt="PostPilot 360. Finds what is trending, makes the post and publishes it. Nothing goes live until a person approves it." width="720">
</p>

PostPilot 360 runs a brand's YouTube, Instagram, Facebook, LinkedIn and X from your own computer. It finds what is trending, writes and designs the post, cuts the video for each platform, and publishes through the official APIs. Nothing goes live, not even a reply to a comment, until a named person approves it.

Use it two ways: the `postpilot` command line, or the 360 Crew, a Claude Code plugin with 29 specialist agents, 36 skills and 18 slash commands that runs the daily loop for you.

Built by Craftech 360, Bengaluru. MIT licence. Project site: [whyinat1.github.io/postpilot360](https://whyinat1.github.io/postpilot360/).

## Quick start

You need Python 3.11 or newer and ffmpeg.

```bash
pipx install "postpilot360[mcp] @ git+https://github.com/WhyInat1/postpilot360"
# or: uv tool install "postpilot360[mcp] @ git+https://github.com/WhyInat1/postpilot360"

brew install ffmpeg          # macOS
winget install ffmpeg        # Windows (Linux: your package manager, for example apt install ffmpeg)

postpilot init --media-dir ~/Videos/PostPilot --niche "your niche, your products, your industry"
```

`init` reads your region and timezone from your computer's local timezone and asks you to confirm them.

Then add the 360 Crew to Claude Code:

```text
/plugin marketplace add WhyInat1/postpilot360
/plugin install postpilot360@postpilot360
/postpilot360:pp-setup
```

`pp-setup` checks the engine and your platform connections, and creates your brand kit from `brand-kit.example/`. After that, `/postpilot360:pp-daily` runs the day's loop up to the point where you approve.

Optional extras go inside the brackets (for example `postpilot360[mcp,ai,music]`): `captions` (subtitles), `ai` (Claude-written copy, translation, reply drafts), `design` (pixel-exact posters with Playwright), `voice` (Kokoro voice-overs), `indic` (Indic Parler-TTS voices for Indian languages), `retouch` (background removal), `music` (librosa beat tracking), or `all`.

Text in Indian scripts on posters, memes and video uses Noto Sans for each script, so install those fonts once: on macOS `brew install --cask font-noto-sans-devanagari font-noto-sans-kannada font-noto-sans-tamil` (and the others you need), on Linux `sudo apt install fonts-noto`.

## Why it is safe to run

- **Official APIs only.** No browser automation, no scraping of logged-in pages, no unofficial endpoints. Each platform is reached with your own developer app and your own OAuth consent.
- **Approval is enforced in code.** Every post and every comment reply waits in a local queue as `pending` until a named person approves it. `postpilot queue approve` only runs in an interactive terminal, and refuses when it is started from inside Claude Code. Approval over MCP is off by default. If you turn it on (`mcp_can_approve = true`), each approval also needs a one-time code that only `postpilot queue code <id>` prints, in a real terminal; the code is tied to that item's exact content. The Claude Code plugin adds hooks that stop agents from running approval commands through PostPilot (a speed bump, not a sandbox: keep Bash permission prompts on).
- **Fingerprinted at approval.** When an item is published, PostPilot re-hashes the media file and every field of the post. If anything changed after approval, it refuses. An item can only be published once.
- **Checks before approval.** Each approval first runs a QA check: AI-sounding phrases, platform limits, AI and advertising disclosure, music and footage licences, brand words and links, and, for drafts with media, the file itself (loudness, black or frozen frames, audio and video sync, resolution, image size and contrast, and repeats of media you already posted). Blocking problems stop the approval unless the approver gives a written reason in the terminal, which goes into the audit log.
- **Commercial licences by default.** Voices and models whose licence does not allow commercial use (several Piper voices, XTTS-v2, F5-TTS, BRIA background removal) are refused with the reason. `--allow-noncommercial` exists only for personal, non-business use. CC BY-SA voices are flagged as share-alike with credit required, the same policy as music.
- **A brake for bad days.** `postpilot scheduler pause` stops all timed publishing until you run `resume`, and `postpilot queue hold <id>` keeps an approved item from going out until `unhold`.
- **Secrets stay in your OS keychain.** Tokens and API keys are stored with `keyring` (macOS Keychain, Windows Credential Manager, Secret Service on Linux). They are never written to config files, logs, the queue database or error messages.
- **Audit log.** Every submit, approval, QA override, rejection and publish attempt is recorded in an append-only SQLite table and a JSONL file in `~/.postpilot`.
- **Folder allow-list.** PostPilot only reads media from folders you list in `allowed_media_dirs`. Symlinks are resolved, and anything that points outside those folders is rejected.
- **No telemetry.** Nothing is sent to us. Network calls go only to the platforms, trend sources and model downloads you choose.

The full threat model is in [SECURITY.md](SECURITY.md).

## What it does

PostPilot 360 covers the jobs of a full social media team. Each part works on its own from the terminal or through Claude.

**Research and planning**
- Trend radar: YouTube most-popular and Google Trends daily searches for your region, plus Reddit (optional). Results are merged, de-duplicated and scored against your niche keywords.
- Ideas: turns trends into content ideas with an angle and a reason to post now.
- Keyword research (`postpilot seo`): ranks phrases for a topic from YouTube's most-popular titles, Google Trends and your niche, with YouTube search result counts as a competition signal. Checks a title and description against your keywords, and builds YouTube chapters from subtitles or a transcript.
- Social listening (`postpilot listen`): finds public mentions of your brand and competitors on YouTube, Reddit and any RSS feeds you add (Google Alerts works well), scores sentiment, shows share of voice, and raises a crisis flag when negative mentions spike. It only reads; it never posts or engages.
- Creative briefs (`postpilot brief`): objective, audience, platform, format, hook, key message, call to action, deliverables, deadline and references, saved as JSON.
- Content calendar: plans a week of posts across platforms at good times and exports `.ics` for your calendar app.

**Writing**
- Per-platform titles, descriptions, captions and hashtags, within each platform's limits and hashtag caps (Instagram 5, LinkedIn 3, X 2). Works with plain templates, or with Claude if you add an Anthropic key. A cleaner strips common AI phrasing.
- Brand footer and contact block added to descriptions.
- Translation (`postpilot localize`): rewrites captions and SRT subtitles in Hindi, Kannada, Tamil, Telugu and Arabic so they read naturally, keeping links, handles, hashtags, the brand name and every subtitle timestamp. Needs Claude; without it, it refuses instead of producing a poor translation.

**Design**
- Posters, quote cards, YouTube thumbnails, story frames and carousels (Instagram PNG slides or a LinkedIn PDF), drawn from your brand kit with contrast checks, at each platform's exact size.
- Indian scripts: posters, memes and video text pick the right Noto Sans font for Devanagari, Kannada, Tamil, Telugu, Bengali, Gujarati, Gurmukhi, Malayalam and Odia.
- Photo prep (`postpilot retouch`): auto levels, white balance, sharpening, exact platform crops, optional background removal and alt-text drafts. By default the GPS location is removed and the camera make, model and capture time are kept; `--strip all` removes every EXIF field, `--strip none` keeps everything.
- Carousels follow the API limits: Instagram 2 to 10 slides, LinkedIn PDF documents up to 300 pages.
- Memes on images and videos, with a rights check that refuses well-known copyrighted templates unless you confirm you hold the rights.

**Video and audio**
- Video variants with ffmpeg: YouTube master (optionally upscaled to 4K so YouTube serves a higher bitrate), 9:16 Reels and Shorts with a blurred background or centre crop, square, LinkedIn and X sizes, loudness normalised to -14 LUFS.
- Effects: zoom punch, glitch, film grain, vignette, light leak, animated text, progress bar, end card, speed ramps.
- 3D turntable renders of a model with headless Blender.
- Voice-overs with local text-to-speech (Piper, Kokoro, or Indic Parler-TTS for natural Hindi, Kannada, Tamil and Telugu; ElevenLabs only if you choose it), mixed under the music with automatic ducking. Every voice is checked against a commercial-licence allowlist first (`postpilot voice licences`).
- Media QA (`postpilot qa media`): integrated loudness against -14 LUFS (EBU R128), black and frozen frames, audio and video length mismatch, resolution and aspect per platform, YouTube's 1080p and bitrate floor (blocking when `hd_only = true`), image size and text contrast, and a perceptual-hash check against everything you already published on that platform.
- Captions with faster-whisper, and thumbnail frame selection.

**Publishing and community**
- Large uploads resume after a dropped connection: resumable, chunked uploads on every platform that supports them, within each platform's own limit (YouTube 256 GB, Facebook and LinkedIn large files, Instagram Reels 300 MB, X 512 MB).
- YouTube and Facebook scheduling through their APIs. Instagram, LinkedIn and X cannot schedule through their APIs, so `postpilot scheduler run` (every 5 minutes from launchd or cron) publishes their approved posts at `schedule_at`, through the same gate: fingerprint, a fresh QA check, rights. A lock file stops two runs from overlapping, and posts more than 6 hours late are held for a person instead of going out stale.
- Playlists, custom thumbnails, made-for-kids and altered or synthetic content flags. LinkedIn posts as you or as your company page. X posts can carry a link as a reply under the post.
- Comment inbox (`postpilot comments`): reads comments on YouTube videos, Instagram posts, Facebook Page posts, LinkedIn company page posts and replies to your X posts, sorts them (question, lead, complaint, spam, praise), drafts replies, and queues each reply for approval. Replies are never posted automatically. LinkedIn does not let general apps read comments on personal profile posts, so those are not supported.
- Rights ledger (`postpilot rights`): records licences for music, footage, fonts and meme templates. A post that lists an expired, revoked or missing licence cannot be published.
- AI and ad disclosure: mark how much AI went into a post (`ai_usage`). Realistic AI-made content cannot be published until it is disclosed the way each platform needs. ASCI labels such as "Ad" or "Collaboration" must sit at the start of the post.

**Measuring and growing**
- Per-post analytics for YouTube (views, likes, comments, watch time, shares, subscribers gained), Instagram (reach, views, likes, comments, shares, saves, Reel watch time), Facebook Page videos (views, impressions, reach, watch time, reactions, shares), LinkedIn company page posts (impressions, unique impressions, clicks, likes, comments, shares, video views) and X (impressions, likes, replies, reposts, bookmarks, link clicks, video views), plus account totals. When a permission or API plan is missing, you get the numbers that can be read and a note saying what is missing.
- The 360 report (`postpilot report360`): KPIs, week-over-week change, your 90-day median post as a baseline with outlier flags (posts at 2x or half of the median), top and bottom posts and the best hours to post, as Markdown and HTML.
- Content pipeline (`postpilot pipeline`): every content item moves idea, brief, in production, QA, pending approval, approved, scheduled, published, measured. Moves are validated and logged, and the sign-off stages need proof from the approval queue.
- Learnings (`postpilot learnings`): what worked and what did not, with dates, numbers and evidence links, in `~/.postpilot/learnings.yaml`. Rules without evidence are refused.
- Best posting times from your own history, falling back to regional defaults until you have enough posts.
- A/B experiment log with a proper significance test and a sample-size check, so you do not call a winner too early.
- Paid social plans (`postpilot ads-plan`): objective, audience, budget split per platform, creative variants and UTM-tagged links, as JSON and Markdown for you to review. It never touches an ads account or spends money.

## Music that fits the edit

`postpilot music` finds background music you are allowed to use, fits it to your video, and mixes it in. The beat tracker and the original score work on a base install; the `music` extra adds librosa for finer beat tracking.

**Where the music comes from**
- Your own library: tracks you downloaded from the YouTube Audio Library, Pixabay Music or a paid catalogue. Save a small `track.licence.toml` file next to each track (title, licence, which platforms, whether credit is needed) and run `postpilot music import <folder>`. Each track gets a record in the rights ledger.
- Openverse, the open-licence search engine run by WordPress (music from Jamendo, Freesound, Wikimedia Commons and others). Only licences that allow business use and editing are kept: CC0, Public Domain Mark, CC BY and CC BY-SA. Non-commercial (NC) and no-changes (ND) tracks are always refused. CC BY-SA is never picked on its own, because a video that uses BY-SA music must itself be shared under BY-SA.
- An original score that PostPilot writes for your video: soft chords, a pulse at a tempo that suits your cutting speed, a build into the reveal, a hit on it and a chime on the end card. Nobody else owns it, so there is nothing to credit and nothing for Content ID to claim. It is the safe default when nothing licensed fits.

**How it fits the music to the video**
- Reads the video: every cut, cuts per minute, how busy each half second looks, the reveal (climax), the end card, and where people speak.
- Reads the music: tempo, beats, bars and drops.
- Scores each track on tempo against your cutting speed, energy against the picture, mood against your brief ("premium, cinematic, tech, uplifting") and length, and tells you why it picked one.
- Lines the music up so a drop or the first beat of a bar lands exactly on the reveal (within one frame), starts on a bar, loops cleanly if the track is short, and finishes on a beat before the end card.
- Gives the editor a beat map: each cut, the nearest beat and how many frames to move it.
- Mixes it in: the music dips under speech, the whole mix is set to -14 LUFS (the level YouTube and Instagram play at), and the picture is copied untouched.
- `postpilot music montage` cuts a set of clips on the beat for you.

**Credits and claims**
- CC BY tracks need a credit line; `postpilot music credit <id>` prints it, and it is added to the post description for you. The track's rights record goes into the post, so the approval gate checks it before publishing.
- Pixabay's licence allows free business use without credit, but some Pixabay tracks are registered in YouTube Content ID by their authors, so a claim can still appear. Keep the licence certificate Pixabay gives for those tracks. If a claim comes, open YouTube Studio, go to Content, open the video's Copyright details and choose Dispute, with the reason that you have a licence, and paste the certificate. There is no Pixabay music API, so Pixabay tracks are always imported by hand.
- Openverse allows only a few anonymous searches a day. For more, register a free Openverse app and store its client id and secret with `postpilot connect openverse`. Your library and the original score need no network at all.

## The 360 Crew

The plugin gives Claude Code 29 specialist agents, each with one job, a written quality bar and a list of things it never does:

| Group | Agents |
|---|---|
| Plan | Head of Social, Content Strategist, Trend Analyst, Search and SEO, Social Listening |
| Make | Creative Director, Copy Chief, Visual Designer, Photo Editor, Video Editor, 3D and VFX, Meme Producer, Voice Producer, Music Supervisor, Localization Editor, Executive Voice Writer, Event Coverage |
| Ship and reply | Producer, Publishing Manager, Community Manager, Partnerships Manager, Paid Social Planner, YouTube Lead, Short-form Lead, LinkedIn and X Lead |
| Measure and guard | Analytics Lead, Growth Lead, Brand Guardian (hard veto), QA Editor (hard veto) |

They work through 36 skills (hook writing, YouTube SEO, beat-sync editing, rights clearance, crisis response and more) and 18 slash commands such as `/postpilot360:pp-daily`, `/postpilot360:pp-produce`, `/postpilot360:pp-review-queue` and `/postpilot360:pp-report`. The roster, the daily loop and every command are in [docs/crew.md](docs/crew.md); the full specification and its sources are in [docs/crew-spec.md](docs/crew-spec.md) and [docs/research.md](docs/research.md).

## Using the command line

`init` creates `~/.postpilot/config.toml` (change the location with `POSTPILOT_HOME`). Change settings with `postpilot config show` and `postpilot config set <key> <value>`, or open the file to set your brand footer, contact block and default privacy per platform.

Connect a platform. Each guide in [docs/platforms/](docs/platforms/) explains how to create the developer app first.

```bash
postpilot connect youtube --client-secret ~/Downloads/client_secret.json
#   add --enable-comments to reply to comments (or --enable-playlists for playlists)
postpilot connect linkedin --organization urn:li:organization:12345   # omit to post as yourself
postpilot status
```

API keys for the optional services are typed in without being shown on screen and saved to your OS keychain:

```bash
postpilot connect anthropic        # Claude: richer copy, translation, reply drafts, alt text
postpilot connect youtube-trends   # a YouTube Data API key for trend and keyword research
postpilot connect reddit           # your Reddit app's client id and secret
postpilot connect openverse        # more Openverse music searches per day
postpilot connect elevenlabs       # only if you want ElevenLabs voices
```

Your first post:

```bash
postpilot trends                                   # what is trending now
postpilot ideas                                    # ideas for your niche
postpilot variants ~/Videos/PostPilot/launch.mp4   # cut platform versions
postpilot draft ~/Videos/PostPilot/launch.mp4 -p youtube,instagram \
    --notes "Launch film for the new range" --submit
postpilot queue ls
postpilot queue approve 1 --by "Your Name"         # shows the post and its QA report, asks to confirm
postpilot queue publish 1
```

Already wrote the post yourself? Queue it directly: `postpilot queue submit linkedin --text "..." --media still.jpg --schedule 2027-01-14T16:00`.

Scheduled posts on Instagram, LinkedIn and X: set `schedule_at` on the draft (or `--schedule`), approve it as usual, and let the scheduler publish it at that time.

```bash
postpilot scheduler due                 # what is due, upcoming or missed
postpilot scheduler install             # macOS: shows the launchd agent it would write
postpilot scheduler install --yes       # writes ~/Library/LaunchAgents/com.postpilot360.scheduler.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.postpilot360.scheduler.plist
```

On Linux, `postpilot scheduler install` prints a cron line to add with `crontab -e`; nothing is written for you. `postpilot queue publish <id> --now` publishes a scheduled item early on purpose. Your computer must be awake and logged in for the scheduler to run (the keychain must be unlocked).

When something goes wrong:

```bash
postpilot scheduler pause               # nothing goes out on a timer until you resume
postpilot queue hold 7                  # keep one approved item back (queue unhold 7 to release)
postpilot queue reject 7                # make sure an item can never be published
postpilot queue recover 7               # check an item stuck in "publishing" against the platform
postpilot scheduler resume
```

YouTube and Facebook items scheduled through their APIs sit on the platform's side; unschedule those in YouTube Studio or Meta Business Suite.

If the QA report blocks an item, fix the draft and submit it again. If you have a good reason to go ahead (for example, quoting a client word for word), approve with `--override "the reason"`; the reason is written to the audit log.

A few more things you can do:

```bash
postpilot seo keywords "product launch video"       # keyword ideas
postpilot seo chapters talk.srt                     # chapters for the description
postpilot design thumbnail "BUILT IN 36 HOURS" --image frame.jpg --out thumb.png
postpilot retouch stall.jpg --size instagram_portrait --out stall-ig.jpg --alt   # drops GPS, keeps camera info
postpilot meme image --source team.jpg --top "Load-in day" --bottom "Show day" --rights own --out meme.jpg
postpilot qa media reel.mp4 -p instagram            # loudness, black frames, sync, size, duplicates
postpilot voice say "नमस्ते" --voice hi --backend indic_parler --out vo.wav
postpilot vfx apply launch.mp4 -e "zoom_punch:at=1.5" -e progress_bar --out launch-fx.mp4
postpilot localize srt talk.srt -l hi -l kn
postpilot comments fetch -p youtube                 # then: postpilot comments reply ...
postpilot listen --days 7
postpilot analytics --days 28                       # per-post numbers for the last four weeks
postpilot growth times -p instagram                 # best slots from your own history
postpilot pipeline board                            # every content item by stage
postpilot learnings ls --for shortform-lead
postpilot report360
postpilot ads-plan --objective leads --budget 100000 --days 30 --url https://example.com --hook "See it move."
```

Every file you give PostPilot, and every file it writes, must be inside one of your `allowed_media_dirs`. Reports, plans and briefs go to `~/.postpilot`.

## Use it from Claude (MCP)

The `postpilot-mcp` command starts an MCP server over stdio. The Claude Code plugin registers it for you. To add it by hand:

Claude Desktop, in `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "postpilot360": {
      "command": "postpilot-mcp",
      "env": { "POSTPILOT_HOME": "/Users/you/.postpilot" }
    }
  }
}
```

Claude Code:

```bash
claude mcp add postpilot360 -- postpilot-mcp
```

Tools (45):

| Area | Tools |
|---|---|
| Research and planning | `trends_scan`, `trends_ideas`, `seo_keywords`, `listening_scan`, `brief_create`, `calendar_plan` |
| Writing | `video_draft`, `localize_text`, `localize_subtitles` |
| Design | `design_render`, `photo_retouch`, `meme_create` |
| Video and voice | `video_variants`, `vfx_apply`, `voice_synthesize` |
| Music | `music_search`, `music_fetch`, `music_import`, `music_library`, `music_analyze_video`, `music_analyze_audio`, `music_match`, `music_score`, `music_mix`, `music_credit`, `music_montage` |
| Queue and QA | `queue_list`, `queue_submit`, `queue_approve`, `queue_publish`, `queue_reject`, `qa_check`, `media_qa`, `scheduler_due` |
| Pipeline and learnings | `pipeline_status`, `learnings_list`, `learnings_add` |
| Community | `comments_fetch`, `comment_reply_draft` |
| Measuring | `analytics_summary`, `report360_build`, `growth_suggest_times`, `growth_experiment_analyze`, `ads_plan_draft`, `platform_status` |

How approval works with Claude: Claude can research, draft, design, submit items and queue replies, but it cannot approve them. `queue_publish` only accepts items a person approved. With the default `mcp_can_approve = false`, `queue_approve` refuses and points to the terminal command. If you set `mcp_can_approve = true`, the tool also needs the one-time code from `postpilot queue code <id>`, which only works in a real terminal, so a model cannot approve through PostPilot's own tools. These checks are not a sandbox: an assistant that can run any shell command as you could still work around them, so keep Claude Code's Bash permission prompts on. QA overrides are never possible over MCP; only a person can override, in a terminal.

## Platform approval rules

Each platform decides what an API app may do. PostPilot cannot get around these rules, and you should plan for them before relying on automated publishing.

| Platform | What you need before posting through the API | Guide |
|---|---|---|
| YouTube | A Google Cloud project with the YouTube Data API enabled and an OAuth client. Videos uploaded from an unverified API project are locked to private until the project passes Google's API compliance audit. Replying to comments needs the `youtube.force-ssl` scope (`--enable-comments`). Each keyword or listening search costs 100 of your 10,000 daily quota units. | [docs/platforms/youtube.md](docs/platforms/youtube.md) |
| Instagram | An Instagram professional account linked to a Facebook Page, and a Meta app. Publishing for anyone other than the app's own testers needs Meta App Review for `instagram_content_publish`. Reading and replying to comments needs `instagram_manage_comments`; per-post insights need `instagram_manage_insights`. | [docs/platforms/instagram-facebook.md](docs/platforms/instagram-facebook.md) |
| Facebook | A Facebook Page and a Meta app. Posting to Pages for real users needs App Review for `pages_manage_posts` (and related Page permissions). | [docs/platforms/instagram-facebook.md](docs/platforms/instagram-facebook.md) |
| LinkedIn | A LinkedIn developer app. Personal posts need the `w_member_social` permission (Share on LinkedIn product). Posting as a company page needs the Community Management API (`w_organization_social`, plus `r_organization_social` and `r_organization_admin` for comments and page statistics), which LinkedIn approves case by case. | [docs/platforms/linkedin.md](docs/platforms/linkedin.md) |
| X | A developer account with paid API access. X bills writes from prepaid credits, so every post has a small cost. | [docs/platforms/x.md](docs/platforms/x.md) |

Official references: [YouTube videos.insert](https://developers.google.com/youtube/v3/docs/videos/insert), [YouTube API audit](https://support.google.com/youtube/answer/7300965), [Instagram content publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing), [Meta App Review](https://developers.facebook.com/docs/app-review), [LinkedIn Posts API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api), [X API pricing](https://docs.x.com/x-api/getting-started/pricing).

## Configuration

`~/.postpilot/config.toml` holds preferences only. Read and change it with `postpilot config show` and `postpilot config set <key> <value>`. Main keys:

| Key | Default | Meaning |
|---|---|---|
| `allowed_media_dirs` | `["~/.postpilot/media"]` | Folders PostPilot may read media from |
| `output_dir` | first allowed folder + `/postpilot-out` | Where video variants are written |
| `niche_keywords` | set by `init --niche` | Used to score trends and write hashtags |
| `brand_name`, `brand_footer`, `contact_block` | empty | Added to descriptions |
| `default_privacy.<platform>` | YouTube `private`, others `public` | Used when a draft does not set it |
| `auto_approve.<platform>` | `false` | Skip the human approval step for a platform (see the warning below) |
| `mcp_can_approve` | `false` | Allow `queue_approve` over MCP; each approval still needs a one-time code from `postpilot queue code <id>` |
| `[brand_kit]` | not set | Colours, fonts, logo and handle for designs, plus `banned_words`, `competitors`, `confidential_terms`, `require_full_name` and `max_emojis` for the QA check |
| `listening_terms`, `listening_feeds` | empty | What `postpilot listen` searches for, and RSS feeds to read (for example Google Alerts) |
| `anthropic_model` | Claude Sonnet | Model used when an Anthropic key is stored |
| `graph_api_version`, `linkedin_version` | `v26.0`, `202605` | API versions sent to Meta and LinkedIn |
| `region`, `timezone` | detected from your computer's timezone, confirmed at `init` | Trend region and scheduling timezone |
| `media_qa` | `true` | Run the media checks (loudness, frames, sync, size, contrast, duplicates) in every QA check |
| `hd_only` | `false` | YouTube: block uploads under 1080p or far under YouTube's recommended bitrate (otherwise a warning) |

The brand kit can also live in `~/.postpilot/brand.toml`. It is read first; every key set in the `[brand_kit]` table of `config.toml` then overrides it, key by key. The QA word lists are read from `config.toml` only. A brand kit looks like this:

```toml
[brand_kit]
name = "Your Brand"              # with require_full_name, the QA check asks for this full name
handle = "@yourbrand"
accent = "#E4572E"
heading_font = "Inter"
banned_words = ["cheap", "guaranteed"]
competitors = ["@rivalstudio"]
confidential_terms = ["<internal project name>"]
max_emojis = 2
```

A warning about `auto_approve`: when it is on for a platform, anything submitted for that platform (including drafts Claude writes) is approved by the config file and can be published without anyone reading it. Comment replies always need a person. Leave it off unless you accept that.

## Downloads on first use

Some optional features download a model the first time you use them. Nothing is downloaded until then.

| Feature | What is downloaded | Where | Licence |
|---|---|---|---|
| Captions (`captions` extra) | The faster-whisper model you pick (default `small`, about 0.5 GB; `large-v3` is about 3 GB) from Hugging Face | `~/.cache/huggingface` | Whisper weights: MIT |
| Background removal (`retouch` extra) | The rembg model you pick (default `u2net`, about 170 MB) from the rembg GitHub releases | `~/.u2net` | U^2-Net and IS-Net: Apache-2.0; BiRefNet: MIT. BRIA models are refused because their licence does not allow commercial use. |
| Kokoro voices (`voice` extra) | Kokoro-82M weights from Hugging Face | `~/.cache/huggingface` | Apache-2.0 |
| Indic Parler-TTS (`indic` extra) | ai4bharat/indic-parler-tts (about 3.8 GB) and the flan-t5-large tokenizer from Hugging Face, pinned to reviewed commits. The model is gated: accept its terms on Hugging Face and run `hf auth login` once. | `~/.cache/huggingface` | Apache-2.0 |
| Piper voices | Only the `.onnx` voices you download into `~/.postpilot/voices` | `~/.postpilot/voices` | Per voice: only voices on the commercial allowlist are used; CC BY-SA voices are flagged as share-alike with credit required; declare your own in `~/.postpilot/voice_licences.toml` |
| Pixel-exact design (`design` extra) | A Chromium build, when you run `playwright install chromium` | Playwright cache | Chromium: BSD-3-Clause and others |

To work offline later, run each feature once while connected. Captions can then be run with `local_files_only` so no network call is made.

## Third-party licences

PostPilot 360 itself is MIT. What it installs or calls keeps its own licence:

| Part | What | Licence |
|---|---|---|
| Core dependencies | httpx, pydantic, typer, rich, keyring, PyYAML, tomli, tomli-w | BSD-3-Clause, MIT |
| | google-api-python-client, google-auth, google-auth-oauthlib | Apache-2.0 |
| | feedparser | BSD-2-Clause |
| | Pillow | MIT-CMU (HPND) |
| | numpy | BSD-3-Clause |
| `mcp` extra | mcp (Model Context Protocol SDK) | MIT |
| `captions` extra | faster-whisper (with CTranslate2) | MIT |
| `ai` extra | anthropic | MIT |
| `design` extra | playwright | Apache-2.0 |
| `voice` extra | kokoro; soundfile | Apache-2.0; BSD-3-Clause |
| `retouch` extra | rembg | MIT |
| `indic` extra | parler-tts; soundfile | Apache-2.0; BSD-3-Clause |
| `music` extra | librosa | ISC |
| External programs (not bundled) | ffmpeg and ffprobe | LGPL-2.1+ or GPL, depending on your build |
| | Blender | GPL |
| | Piper text-to-speech | GPL-3.0; runs only as a separate binary you install |
| Fonts you install (not bundled) | Noto Sans for Indian scripts | SIL OFL 1.1 |
| Model weights (downloaded on first use) | See [Downloads on first use](#downloads-on-first-use) | Commercial-use licences only; non-commercial weights are refused |
| Project site fonts | Inter, in `docs/fonts/` | SIL OFL 1.1 ([docs/fonts/OFL.txt](docs/fonts/OFL.txt)) |

**Why `blender_scripts/` is GPL.** The scripts in `src/postpilot/vfx/blender_scripts/` run inside Blender and import its Python API (`bpy`), which is GPL, so they are licensed GPL-3.0-or-later (see the LICENSE file in that folder). The rest of PostPilot only starts Blender and Piper as separate programs and exchanges files with them, so it stays MIT. If you redistribute PostPilot, ship that folder under the GPL and the rest under MIT.

## Project layout

```
src/postpilot/
  config.py        settings, brand kit and the media folder allow-list
  queue.py         approval queue, QA gate, publish gate, audit log
  approval.py      terminal-only approval checks and MCP approval codes
  disclosure.py    AI and ASCI disclosure rules
  cli.py           the postpilot command (cli_studio.py adds the creative and team commands,
                   cli_ops.py the pipeline, learnings, media QA and scheduler commands)
  pipeline.py      content item life cycle (idea to measured), validated and logged
  learnings.py     learnings.yaml: what worked and what did not, with evidence
  scheduler.py     publishes approved Instagram, LinkedIn and X posts at schedule_at
  mcp_server.py    MCP tools for Claude
  secrets.py       keychain storage
  platforms/       one publisher per platform
  trends/          trend sources and the radar
  seo/             keyword research, copy check, chapters
  listening/       brand and competitor mentions (read-only)
  content/         copy writer and cleaner
  localize/        caption and subtitle translation
  briefs/          creative briefs
  design/          posters, thumbnails, carousels, brand kit, photo retouching
  memes/           meme captions with a rights check
  media/           probe, presets, transcode, captions, thumbnails, SRT
  music/           music search, analysis, matching, original scores, mixing (11 MCP tools)
  vfx/             ffmpeg effects and Blender hooks (blender_scripts/ is GPL-3.0)
  voice/           text-to-speech, the voice licence allowlist, voice-over mixing
  qa/              the pre-approval checklist and media QA (loudness, frames, duplicates)
  rights/          licence ledger
  community/       comment inbox and reply drafts
  analytics/       per-post and account numbers, the 360 report
  growth/          posting times, experiments, calendar, paid social plans
agents/, skills/, commands/   the 360 Crew plugin for Claude Code
brand-kit.example/            the brand kit the crew reads, with placeholders
docs/                         guides, crew spec, research and the project site
```

See [docs/architecture.md](docs/architecture.md) for how the parts fit together.

## Development

```bash
pip install -e ".[dev,mcp]"
ruff check src tests
pytest -q
bandit -q -r src
python scripts/check_docs_tools.py    # every tool named in the docs exists in the code
```

Tests run offline; all network calls are mocked. See [CONTRIBUTING.md](CONTRIBUTING.md) and the [changelog](CHANGELOG.md).

## Roadmap

- TikTok and Threads, once their official publishing APIs suit a self-hosted tool
- A local web page for reviewing the queue with video previews
- C2PA content credentials kept through photo and video edits
- Multi-user approval (two approvers for brand accounts)

## Security

Please report vulnerabilities privately. See [SECURITY.md](SECURITY.md).

## Licence

MIT. Copyright 2026 Craftech 360. See [LICENSE](LICENSE). The Blender scripts in `src/postpilot/vfx/blender_scripts/` are GPL-3.0-or-later, as explained under [Third-party licences](#third-party-licences).
