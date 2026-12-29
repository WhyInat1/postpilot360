---
name: qa-checklist
description: Run the full pre-approval quality checklist on an item in order - copy, claims, AI footprint, design, video, platform specs, disclosure and rights hand-off - with evidence for every line, and return pass or veto with a fix list. The QA Editor's standard procedure before anything reaches the human approval queue.
---

# QA checklist

The last internal gate before a human sees the item. Every line gets pass, fail or n/a with evidence; a single fail on a blocking line is a veto. Target: under 20 minutes per item.

## When to use

Every item, after the platform lead's checklist and before `head-of-social` sign-off. Again after every rework round.

## Inputs

- Item folder: `brief.yaml`, `copy_pack.json`, `asset_manifest.json`, all media, draft JSON per platform.
- Claims ledger, brand kit, pronunciation list.

## Steps (in this order)

### 1. Automated draft checks

```bash
python - <<'EOF'
from postpilot.models import PostDraft
from postpilot.qa.checklist import qa_check
for plat in ["youtube", "instagram", "linkedin"]:
    d = PostDraft.model_validate_json(open(f"draft_{plat}.json").read())
    print(qa_check(d).to_text())
EOF
```

`qa_check` covers `ai_tells`, `platform_limits`, `disclosure`, `rights`, `brand_voice` and `links`, and for drafts with media also `media` (loudness, black and frozen frames, A/V length, resolution and aspect, YouTube 1080p and bitrate floor, image size, text contrast) and `duplicate` (perceptual hash against media already published on that platform). Any `block` is a fail.

### 2. Copy read (by a human-style read, not only lint)

- Spelling and grammar in every field.
- Brand, client, place and product names against the brand kit and pronunciation list.
- Every number and named client mapped to a ledger id (skill `fact-check`).
- AI footprint: stock phrases, rule-of-three padding, "It's not just X, it's Y", heavy em dashes, emoji spam, generic openers. Write a rhythm note for every caption over 300 characters.
- Hashtag caps: Instagram 5, Facebook 5, LinkedIn 3, X 2 (`postpilot.content.hashtags.extract`).
- No bait, no fake urgency.

### 3. Design (each image)

- Exact size; JPEG for Instagram.
- Contrast 4.5:1 body, 3:1 large text (`media_qa(path, platform, text_color=..., background_color=...)` or `postpilot.design.brand.contrast_ratio`).
- Safe zones; nothing lost at the 4:5 crop or under the YouTube duration stamp.
- Hallmark tells absent ([Nutlope/hallmark](https://github.com/Nutlope/hallmark)).
- Open at 360 px wide: readable.

### 4. Video (each file)

```bash
postpilot qa media "<allowed media folder>/2027-01-14_0114-a_instagram_reel.mp4" -p instagram
python - <<'EOF'
from postpilot.media.probe import probe
from postpilot.media.presets import check_media
f = "<allowed media folder>/2027-01-14_0114-a_instagram_reel.mp4"
info = probe(f)
print(info.width, info.height, info.duration_s, info.fps, check_media(info, "instagram_reel"))
EOF
```

`postpilot qa media` (MCP `media_qa`) runs EBU R128 loudness, `blackdetect` and `freezedetect` in one ffmpeg pass and compares the file with everything already published on the platform.

- First second shows the subject; no black frames at the start.
- Captions present for speech and checked against audio; word error rate under 5%.
- Loudness -14 LUFS (the engine warns outside +/- 2 LU; the house target is +/- 1 LU); true peak at or below -1 dBTP.
- No near-duplicate warning left unexplained; an exact repost is blocked unless the human overrides it with a reason.
- A/V sync within 40 ms at a hard sync point.
- Length within the platform band; `check_media` empty.
- "Concept render" visible for the full clip on renders of unbuilt work.

### 5. Platform checklist confirmation

Confirm the platform lead's checklist ran and passed (`youtube-lead`, `shortform-lead`, `linkedin-x-lead`).

### 6. Hand-off lines

- `ai_usage` set on every draft; disclosure applied (skill `disclosure-check`).
- `rights_ids` present for every asset (skill `rights-clearance`). Gaps go to `brand-guardian`.

### 7. Verdict

Pass only when every blocking line passes. Otherwise veto with a fix list: line, evidence, exact change, owner.

## Output format (quality section of `qa_report.json`)

```json
{"agent": "qa-editor", "item": "0114-a", "round": 1, "verdict": "veto",
 "checks": [
  {"line": "1 automated", "result": "pass", "evidence": "qa_check: PASS x3"},
  {"line": "2 names", "result": "fail", "evidence": "caption_instagram line 2: venue misspelt", "fix": "use spelling from pronunciation.toml", "owner": "copy-chief"},
  {"line": "4 loudness", "result": "fail", "evidence": "input_i -17.8 LUFS", "fix": "re-run variant with loudnorm", "owner": "video-editor"},
  {"line": "4 black frames", "result": "pass", "evidence": "no black_start"}
 ],
 "minutes_spent": 16}
```

## Checks on the checker

- [ ] Every line has pass, fail or n/a with evidence; no silent passes.
- [ ] Every fix names the owner and the exact change.
- [ ] You opened every file; nothing passed on someone's word.
- [ ] You listed fixes and did not rewrite the maker's work.

## Sources

- `docs/crew-spec.md` section 4.20 (QA editor) and section 10 (global never-do list).
- `docs/research.md` sections 3.4 (limits), 4.1 (Hallmark), 4.3 (captions), 5.3 (disclosure).
