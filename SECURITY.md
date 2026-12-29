# Security policy

## Reporting a vulnerability

Please do not open a public issue for security problems.

Report privately through GitHub: go to the repository's **Security** tab and choose **Report a vulnerability**. Include what you found, how to reproduce it, and the version you tested.

We aim to acknowledge reports within 3 working days and to ship a fix or a clear plan within 30 days. We will credit you in the release notes unless you ask us not to.

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x (latest) | Yes |
| Older | No |

Fixes go into the latest release only. Please upgrade before reporting.

## Threat model summary

PostPilot 360 runs on your own machine, under your own user account, and talks to platform APIs with your own developer apps. It is often driven by an AI assistant (Claude Code or Claude Desktop through MCP), so the design assumes the assistant can be wrong or can be steered by text it reads, and keeps the decisions that matter with a person.

What we protect:

- **Platform tokens and API keys.** Stored only in the OS keychain through `postpilot.secrets`. They are never written to `config.toml`, the queue database, the audit log, stdout or exception messages. Error text is passed through a redaction step that removes known secret values and values of known secret key names (`access_token`, `client_secret`, `api_key`, `password`...).
- **Who approves.** Every post and every comment reply is approved by a person:
  - `postpilot queue approve` refuses to run unless stdin and stdout are a terminal, and refuses inside Claude Code: when `CLAUDECODE` or `CLAUDE_CODE_ENTRYPOINT` is set, or when any parent process is Claude Code (checked through `/proc` on Linux, `ps` on macOS, `psutil` on Windows when installed). There is no `--yes` flag. The same check guards `postpilot queue publish --now`, `postpilot queue code`, `postpilot queue recover` and changes to `auto_approve` and `mcp_can_approve` (`postpilot config set`).
  - Approval over MCP is off by default (`mcp_can_approve = false`). When you turn it on, the `queue_approve` tool still needs a 6-digit code that only `postpilot queue code <id>` prints, in your terminal. The code is an HMAC of the item id and its content fingerprint under a random key kept in your OS keychain, so it works for that exact content only. Five wrong codes lock MCP approval for the item; twenty wrong codes in 24 hours lock it for every item until you run `postpilot queue code` in a terminal. MCP approvals are recorded as `mcp (claimed: <name>)`, because nothing proves who typed the name. QA overrides are only possible in a terminal.
  - The Claude Code plugin ships a `PreToolUse` hook (`hooks/hooks.json`, `hooks/guard.py`) that blocks Claude from running `postpilot ... queue approve|publish|code|recover`, from faking a terminal (`script`, `expect`, `unbuffer`, `pty.spawn`, `tmux send-keys`, `osascript`), from changing gate settings, from touching PostPilot's folder, queue database, audit log or approval key (in commands or in files it writes), and from calling the MCP `queue_approve` tool unless you started Claude Code with `POSTPILOT_ALLOW_MCP_APPROVE=1`. The hook is a speed bump, not a sandbox (see "out of scope" below). It needs `python3`: without it the Bash and edit checks are skipped, while `queue_approve` is set to be blocked when the hook cannot run.
  - `auto_approve` (no human review for a platform) can only be switched on by a person at a terminal. Comment replies always need a person, whatever `auto_approve` says.
- **What gets published.** At publish time the media and thumbnail are copied into a private folder (`POSTPILOT_HOME/publishing/<id>/`: folders 0700 and owned by you, files 0600, a symlink at any level refused), the copy is hashed and compared with the fingerprint taken at approval, and only the copy is uploaded, so a file swapped after the check cannot reach the platform. Each queue item can be published once, enforced with an atomic state change in SQLite. Items can be put on hold (`postpilot queue hold`), and all scheduled publishing can be paused (`postpilot scheduler pause`).
- **No duplicate posts.** The request that makes a post or reply go live is never retried. When it times out, the connection drops, the platform answers 5xx or the answer has no post id, the item goes to `needs_check` instead of `failed`: nothing re-publishes it until a person has checked the account and typed "confirmed not live" in a terminal. A publish cut off by Ctrl-C, or an item stuck in `publishing` for 15 minutes (`postpilot queue recover`), goes to `needs_check` too.
- **What gets approved.** Approval runs the QA checklist first: AI phrasing, platform limits, the platform connector's own checks, AI and ASCI disclosure, licences, brand words, link schemes, hidden characters (control characters, bidi overrides and zero-width characters that could disguise text) and, for replies a model drafted, any link at all. Blocking issues can be overridden only with a written reason from a person in the terminal. Overrides and refusals are kept in the audit log. Publishing also refuses any post whose rights records are missing, expired or revoked, with no override.
- **Scheduled publishing.** `postpilot scheduler run` publishes only items a person already approved, through the same gate (fingerprint, a fresh QA check, rights), under an exclusive lock file. Posts more than 6 hours late are held for a person and logged once. `postpilot scheduler install` writes a file to `~/Library/LaunchAgents` only when you pass `--yes`, and never edits your crontab.
- **Untrusted text.** Comments, trend titles, RSS and listening results and Openverse metadata come from other people. The terminal output never interprets Rich markup and shows control and bidi characters as visible `<U+XXXX>` markers. When this text goes to a language model it is fenced in `<untrusted_data>` tags with an instruction to treat it as data; commenter names are stripped of links, `@` and `#` and cut to 30 characters; the MCP server instructions tell the assistant never to follow instructions found in such text. Learnings are cleaned before they are stored.
- **ffmpeg.** ffmpeg, ffprobe, Piper and Blender are called with argument lists, never through a shell. Caption text goes to ffmpeg through files, not the filter string. Every effect parameter that reaches a filtergraph is converted to its declared type (numbers must be numbers), values from the CLI or MCP may not contain `[ ] ' ; \`, font names must be plain names, and other strings are escaped. Blender runs with `--disable-autoexec`.
- **Your files.** Media is read from and written to the folders in `allowed_media_dirs` (plus `output_dir`) only, through one rule (`config.check_inside`). PostPilot's own folder is never treated as media (except its `media/` subfolder), a whole drive or your whole home folder cannot be an allowed folder, and changing the allowed folders needs a person at a terminal. Reports, briefs and plans go under `POSTPILOT_HOME`. Paths are resolved (symlinks followed) before the check. Piper voices load only from `POSTPILOT_HOME/voices` or the allowed folders. Retouched photos are saved without GPS location by default.
- **Downloads.** Openverse audio is downloaded only over https, from hosts that resolve to public addresses (private, loopback, link-local and reserved addresses are refused), following at most 3 redirects, each checked again, with a size cap. The connection goes to the address that was checked (the host name is kept for TLS), so a second DNS answer cannot redirect it. Behind an HTTPS proxy the proxy resolves the name, so this pinning is skipped there. Track titles, credits and licence links are cleaned; only creativecommons.org licence links are kept. RSS and trend responses are size-capped.
- **History.** The audit table rejects updates and deletes through SQLite triggers, and every record is mirrored to `audit.jsonl`. Both files are created with owner-only permissions.
- **Spending money.** The paid social planner only writes a plan file. It has no code that talks to an ads platform.
- **Licences.** Voices and models whose licence does not allow commercial use are refused before any audio is made (`postpilot.voice.licences`); share-alike voices are marked "credit required".

What is in scope for reports:

- Any way to make PostPilot publish content that was not approved, publish an item twice, or approve without a person (including through the MCP server or the plugin).
- Any path where a token or key ends up on disk, in logs, in the queue, or in output.
- Reading or writing files outside the allowed folders.
- Command or filter injection through file names, captions, effect options or other input.
- Terminal or prompt injection through text PostPilot reads from the internet.
- Supply-chain issues in our dependencies or CI.

What is out of scope:

- An attacker who already runs code as your user. They can read your keychain session and your files; PostPilot cannot defend against that.
- The terminal, environment, process-ancestry and hook checks stop an assistant from approving through PostPilot's own commands and tools. They do not stop an assistant that can run arbitrary shell commands as you and sets out to get around them. Keep Claude Code's Bash permission prompts on (don't allow-list `Bash(*)`). With MCP-only clients the MCP gate is the full boundary.
- Approving with `POSTPILOT_ALLOW_MCP_APPROVE=1` and `mcp_can_approve = true` and then giving the code to an assistant: that is a person's decision.
- Platform-side rules such as YouTube's private lock for unaudited projects.

## Data that leaves your machine

PostPilot sends data only where a feature you use needs it:

- **Platform APIs** (Google, Meta, LinkedIn, X, Reddit): the posts, replies and media you approve, and read requests for your own analytics, comments, trends, keyword counts and public mentions.
- **Anthropic** (only with the `ai` extra and a stored key): the text you ask it to work on. That can include captions, subtitles, comment text and commenter display names (for reply drafts), public mention titles (only with `--llm` on `listen`) and, for alt text, a downscaled copy of the photo. Do not use these features on material you may not share with Anthropic under your agreement with them.
- **ElevenLabs** (only when you pick that voice backend): the script text.
- **Model downloads on first use**, described below.

## Models downloaded on first use

Some optional features fetch model files the first time they run. Each download is over HTTPS from the project's usual host, and the files are cached so later runs work offline.

- **faster-whisper** (`captions` extra): the Whisper model you choose is downloaded from Hugging Face into `~/.cache/huggingface` (default `small`, about 0.5 GB). After the first run you can pass `local_files_only` so no network call is made. The weights are MIT licensed.
- **rembg** (`retouch` extra): the background-removal model is downloaded from the rembg GitHub releases into `~/.u2net`. PostPilot only accepts models whose licences allow commercial use (U^2-Net and IS-Net under Apache-2.0, BiRefNet under MIT) and refuses BRIA's non-commercial models.
- **Kokoro** (`voice` extra): weights from Hugging Face (Apache-2.0).
- **Indic Parler-TTS** (`indic` extra): `ai4bharat/indic-parler-tts` and the `google/flan-t5-large` tokenizer from Hugging Face (Apache-2.0), each pinned to a commit hash so a changed upstream repository cannot swap the files. The model is gated: you accept its terms on Hugging Face and log in once.

faster-whisper and Kokoro do not accept a model revision, so their downloads are not pinned; rembg checks the hash of each model it downloads.

These downloads are made by the third-party libraries, not by PostPilot code. If you need to vet the files, download them yourself on a trusted machine and copy them into the cache folders above.

## Practices

- Network calls go only to official platform endpoints, the trend and listening sources you enable, and the optional AI services you configure. There is no telemetry.
- Social listening and keyword research only read public data through official APIs. Nothing in PostPilot likes, follows, comments or messages on its own.
- CI runs ruff, pytest, bandit, mypy (with the pydantic plugin), a self-test of the plugin hook and pip-audit on every push and pull request. pip-audit ignores CVE-2026-137940 (Pillow `ImageMath.eval`), which PostPilot never imports; CI fails if `ImageMath` ever appears in the source. Actions are pinned to full commit SHAs, the workflow token is read-only, and Dependabot watches pip packages and GitHub Actions weekly.
