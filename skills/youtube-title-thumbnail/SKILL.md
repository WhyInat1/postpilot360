---
name: youtube-title-thumbnail
description: Package a YouTube video before it is scripted - three title angles, three thumbnail concepts from real frames, a 160 px legibility check, and a Test and Compare setup sheet for YouTube Studio. Use for every long-form video and for Shorts covers.
---

# YouTube title and thumbnail packaging

Packaging decides whether the right viewers click; the video decides whether they stay. YouTube's Test and Compare picks the winner on watch time, not click-through rate ([Search Engine Journal](https://www.searchenginejournal.com/youtube-title-a-b-testing-rolls-out-globally-to-creators/562571/); [YouTube Help](https://support.google.com/youtube/answer/16391400)), so a package that over-promises loses even if it gets clicks.

## When to use

- Before the script of every long-form video (packaging first, as in the MrBeast production memo: every video starts with the title and thumbnail, [notes](https://simonwillison.net/2024/Sep/15/how-to-succeed-in-mrbeast-production/)).
- Before a Shorts upload, to choose the cover frame.
- When a published video's CTR or average view duration sits well below the channel's own 90-day median.

## Inputs

- Brief (audience, awareness level, single message).
- Footage or a rough cut; at least 20 candidate frames.
- Claims ledger for any number in the title.
- Channel baseline from `analytics-lead` (CTR from the Reporting API, average view duration).

## Steps

1. **Write the promise in one sentence**: what will the viewer get by the end? Every title and thumbnail must point to this promise.
2. **Write three title angles**, not three wordings. Angles that work for an experiential studio:
   - Result: "We Built a 4 m Ring That Breathes"
   - Question: "How 600 LED Strings Move Without Touching"
   - Transformation: "Empty Hall to Moving Sculpture in 36 Hours"
   - Insider: "What Goes Wrong at Expo Load-in (and How We Fixed It)"
3. **Title rules**: 100 characters or fewer (Data API limit); main keyword in the first 40 characters; no all-caps words except acronyms; no claim the video does not prove; numbers only from the ledger.
4. **Pick frames for three thumbnail concepts** from the real footage. Use `postpilot.media.thumbnails.make_thumbnail(video, out, time_s=...)` to grab sharp frames, or let it pick the sharpest of 12 samples. YouTube's own guidance: show the finished result rather than the process, faces engage, keep composition simple, and make it read small and large ([YouTube blog](https://blog.youtube/news-and-events/thumbnails-your-videos-billboard-on?hl=en)).
5. **Make the three concepts differ in composition**, not only colour:
   - A: subject large, person for scale, 0 to 3 words.
   - B: extreme close-up of the mechanism, no words.
   - C: split before/after.
6. **Build them** with `visual-designer`: `postpilot.design.poster.make_thumbnail(headline, out_path, image=frame)` at 1280x720. The template keeps text clear of the bottom-right corner where YouTube draws the duration.
7. **160 px test**: downscale each thumbnail to 160 px wide and look at it next to the title.

```bash
python - <<'EOF'
from PIL import Image
for name in ["thumb_a.jpg", "thumb_b.jpg", "thumb_c.jpg"]:
    im = Image.open(name); im.thumbnail((160, 90)); im.save(name.replace(".jpg", "_160.png"))
EOF
```

   Can you tell what the video is about in one second? If not, cut words or simplify the frame.
8. **Spec check**: 16:9, at least 1280x720 (YouTube's minimum is 640 px wide), JPEG or PNG, under 2 MB ([YouTube Help 72431](https://support.google.com/youtube/answer/72431?hl=en)). Custom thumbnails need a verified channel.
9. **Pair titles and thumbnails** so each pair tells one story without repeating words: the thumbnail shows, the title tells.
10. **Write the Test and Compare sheet** for the human (Studio only, desktop, long-form, up to 3 variants, runs up to 2 weeks).
11. **After the test**, record the result in `experiments.json` through `growth-lead` and add a learning if the same angle wins twice.

## Output format

```markdown
# Packaging sheet: 0118-a
Promise: "See how a 4 m kinetic ring is built and moves, start to finish."
| pair | title (chars) | thumbnail | first frame that pays it off |
| A | We Built a 4 m Ring That Breathes (34) | thumb_a.jpg: ring mid-motion, crew member for scale, no text | 00:00 |
| B | How 600 LED Strings Move Without Touching (41) | thumb_b.jpg: strings close-up, no text | 00:42 |
| C | Empty Hall to Moving Sculpture in 36 Hours (42) | thumb_c.jpg: split before/after, "36 H" | 00:05 (C-0017) |
160 px test: A pass, B pass, C pass (text "36 H" readable).
Test and Compare: titles + thumbnails, 3 variants, start on publish day, winner by watch time.
```

## Description template (first 150 characters carry the value)

```text
How we built and tuned a 4 m kinetic ring for an auto expo, from empty hall to show day.

00:00 The ring in motion
00:42 How the strings stay apart
03:10 Load-in, hour by hour
06:30 Show day

<contact block from config>
<disclosure line if ai_usage is synthetic_realistic>
```

Chapters: the first at 00:00, at least three, each at least 10 seconds long.

## Checks

- [ ] Three angles, each a different idea.
- [ ] Every title 100 characters or fewer, keyword in the first 40, paid off in the video.
- [ ] Three thumbnails that differ in composition; each readable at 160 px.
- [ ] Each thumbnail is 1280x720 or larger, 16:9, under 2 MB, from real frames or marked "concept render".
- [ ] Description value in the first 150 characters; chapters for videos over 3 minutes.
- [ ] `contains_synthetic_media=true` if any realistic synthetic content appears.
- [ ] Test and Compare sheet handed to the human.

## Sources

- `docs/research.md` section 2.1 (YouTube signals, Test and Compare, thumbnails, Reporting API for CTR) and section 3.4 (limits).
- Paddy Galloway on packaging and "familiar but unexpected": [Colin and Samir](https://www.colinandsamir.com/resources/the-new-rules-of-youtube-from-paddy-galloway).
- YouTube spam and deceptive practices policy (misleading titles and thumbnails): [policy 2801973](https://support.google.com/youtube/answer/2801973?hl=en-GB).
