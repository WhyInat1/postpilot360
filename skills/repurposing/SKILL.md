---
name: repurposing
description: Turn one master video into about ten platform-native assets (YouTube master, 3 Shorts, 2 Reels, 1 carousel, 1 LinkedIn video, 1 LinkedIn document, 1 X post, 1 poster), each re-hooked, re-cropped and re-captioned so no two posts are the same file. Use whenever a long-form video, shoot or event recap is finished.
---

# Repurposing

One good shoot can fill a week, but only if every piece is rebuilt for its platform. Instagram makes accounts that mostly repost non-recommendable and says credit lines, watermarks and light crops do not count as transformation ([PetaPixel](https://petapixel.com/2026-04-30/new-instagram-policies-target-reposted-content/)). Facebook allows reuse when you add your own editing, voice-over or commentary, but "simply stitching together clips or adding your watermark does not qualify" ([Meta for Creators](https://creators.facebook.com/blog/combating-unoriginal-content)). YouTube's spam policy bans mass-produced near-identical uploads ([policy 2801973](https://support.google.com/youtube/answer/2801973?hl=en-GB)).

## When to use

After a long-form master is locked, after an event shoot, or when the calendar needs a week of content from one source.

## Inputs

- Master edit and raw footage (inside an allowed media folder).
- Transcript or SRT (`postpilot.media.captions.captions_for(master)`).
- Brief, claims ledger, calendar.

## Steps

1. **Mine the master.** From the transcript and a contact sheet, list moments that stand alone: a reveal, a question answered, a number with stakes, a reaction, a mistake fixed. Each needs its own hook (skill `hook-writing`).
2. **Draw the tree** (default ten assets):

| # | Asset | Source moment | Owner | Change from master |
|---|---|---|---|---|
| 1 | YouTube master | full | youtube-lead, video-editor | Packaging sheet, chapters |
| 2 to 4 | 3 Shorts | three strongest moments | shortform-lead | New 9:16 crop, new hook text, each points to the master |
| 5 to 6 | 2 Reels | reveal + process | shortform-lead | Different cut from the Shorts; Meta Sound Collection music |
| 7 | Instagram carousel | 6 stills | visual-designer | Still frames + text; one idea per slide |
| 8 | LinkedIn native video | process moment, 45 s | linkedin-x-lead | Burned captions, B2B hook, matching text |
| 9 | LinkedIn document | lessons as steps | linkedin-x-lead, visual-designer | PDF, 1080x1350 pages |
| 10 | X post | one striking frame or 10 s clip | linkedin-x-lead | One idea, link in reply |
| 11 | Poster | hero frame | visual-designer | Announcement or "now live" |

3. **Cut the vertical variants**: `video_variants(master, presets=["youtube_short", "instagram_reel", "linkedin_video", "x_video"])`, then trim each to its moment and re-edit (new first frame, new hook text, new caption). Blur-fill vertical is the default; use centre crop when the subject sits in the middle.
4. **Write a new caption for each** (`copy-chief`): different first line, platform rules (hashtag caps, no links on Facebook, link in reply on X).
5. **Stagger the schedule**: Shorts and Reels across the week, not the same hour; the master first on YouTube so Shorts can point to it.
6. **Set `variant_of`** on each draft to the master's asset id, so analytics can roll results up to the shoot.
7. **Duplicate check**: the engine does it. `media_qa(path, platform)` (and every `qa_check` on a draft with media) compares a dHash of the image, or of five keyframes of the video, with everything already published on that platform: an exact repost blocks, a near duplicate warns ([research §5.2](../../docs/research.md)). Repurposing the same master across platforms is fine; on one platform each cut must read as new. Also make sure no two queue items share a file:

```bash
python - <<'EOF'
import hashlib, pathlib
seen = {}
for f in sorted(pathlib.Path("out/0118").glob("*.mp4")):
    h = hashlib.sha256(f.read_bytes()).hexdigest()
    print(("DUPLICATE of " + seen[h]) if h in seen else "ok", f.name)
    seen.setdefault(h, f.name)
EOF
```

## Output format

```yaml
master: 0118-a (youtube long-form, 9:40)
tree:
  - {id: 0118-s1, asset: short, moment: "00:00-00:24 ring wakes", hook: "4 m of steel. Breathing.", owner: shortform-lead, slot: "Tue 16:00"}
  - {id: 0118-s2, asset: short, moment: "03:10-03:40 load-in timelapse", hook: "Empty hall to this in 36 hours", owner: shortform-lead, slot: "Thu 16:00"}
  - {id: 0118-r1, asset: reel, moment: "00:42-01:00 strings separate", hook: "How do 600 strings never touch?", owner: shortform-lead, slot: "Thu 09:00", music_rights: r-91ad33f0}
  - {id: 0118-c1, asset: carousel, frames: [00:05, 02:10, 03:30, 05:12, 06:40, 09:20], owner: visual-designer, slot: "Sat 09:00"}
  - {id: 0118-l1, asset: linkedin_video, moment: "03:10-03:55", hook: "Load-in in 36 hours", owner: linkedin-x-lead, slot: "Wed 16:00"}
  - {id: 0118-x1, asset: x_post, frame: 00:12, owner: linkedin-x-lead, slot: "Tue 09:00", reply_link: master URL}
all_variant_of: 0118-a
duplicate_check: pass
```

## Worked example

A 9:40 build log went out on YouTube on Monday. The first plan re-used the same 30 s vertical crop for the Short, the Reel and the Facebook Reel with the same caption. Rebuilt plan: the Short opens on the ring waking up and ends on "Full build on the channel"; the Reel opens on the strings separating, uses a Meta Sound Collection track, and has a new first caption line; the Facebook Reel is the load-in timelapse with a story-led caption and no link; the LinkedIn video is the 45 s process section with burned captions and a producer-focused hook. Four platforms, four different files, four different first seconds.

## Checks

- [ ] Every asset has its own hook, crop and caption.
- [ ] No two queue items share a file hash; `media_qa` shows no unexplained duplicate on any platform.
- [ ] Music re-cleared per platform (YouTube Audio Library stays on YouTube).
- [ ] `variant_of` set on every derived draft.
- [ ] Only the brand's own footage; client footage only with permission.
- [ ] Schedule staggered; master published first.

## Sources

- `docs/research.md` sections 2.2, 2.3, 5.2 (originality) and 4.4 (editing tools).
