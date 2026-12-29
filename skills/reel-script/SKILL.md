---
name: reel-script
description: Write a beat sheet for an Instagram Reel, YouTube Short or Facebook Reel - length band, first-frame plan, on-screen text per beat, VO lines, loop ending and caption plan with timecodes. Use before editing any vertical video.
---

# Reel and Short script

Vertical video is judged in the first second. Instagram's 2026 guide asks for a text-overlay hook that "stops someone mid-scroll", captions even when overlays exist, and content that is "original and engaging from the first second" ([Social Media Today](https://www.socialmediatoday.com/news/instagram-shares-reels-creation-tips-in-new-guide/)). The three signals Instagram ranks on most are watch time, likes and sends ([Social Samosa](https://www.socialsamosa.com/news-2/instagram-reveals-key-factors-for-boosting-reach-8646916)).

## When to use

Before `video-editor` cuts any 9:16 asset: a new Reel, a Short, a Facebook Reel, or a vertical cut from a long-form master.

## Inputs

- Brief and chosen hooks (skill `hook-writing`).
- Footage list with timecodes, or the master edit.
- Claims ledger; brand voice; `learnings.yaml`.

## Steps

1. **Pick the length band** from the content, not from habit:

| Band | Use for | Example |
|---|---|---|
| 3 to 15 s | Reveals, transitions, one striking motion | Ring wakes up, loops |
| 15 to 60 s | How-to, one process | Pre-wiring a segment |
| 60 s to 3 min | Story with a turn | Load-in day in five beats |

   Shorts can run to 3 minutes ([YouTube Help](https://support.google.com/youtube/answer/15424877)). Shorter is not automatically better; cut to the length the story earns.

2. **Plan frame one.** The subject is on screen at 0.0 s. No logo sting, no black frame, no "hey guys". If the best shot is at 00:14 of the raw clip, the Reel starts there.

3. **Write the hook text** (3 to 7 words) and place it inside the safe zone: on a 1080x1920 frame keep key text out of the top 250 px and bottom 340 px, where the app draws its interface (the engine's story templates use the same margins).

4. **Write beats** with timecodes. Each beat has one visual, at most one line of on-screen text, and the VO line if there is one. Plan English VO at about 2.3 words per second, then adjust to the TTS preview.

5. **Plan the payoff early.** The promise in the hook must be visibly delivered before the halfway point of a 15 to 60 s Reel.

6. **Plan a loop ending** for clips under 15 s: the last frame matches the first so a replay feels continuous. For longer cuts, end on the strongest frame, not a logo card; a 1 to 2 s end card is fine on YouTube Shorts.

7. **Plan captions.** Burn captions for any speech (`postpilot.media.captions.captions_for(video, burn=True)`); 1 or 2 lines, 42 characters per line or fewer, high contrast, never over the moving subject.

8. **Plan sound.** Silent, music-led edits travel across languages; YouTube's 2025 India review found dialogue-free "silent storytelling" formats spread widely ([Social Samosa](https://www.socialsamosa.com/industry-updates/77gen-z-india-watched-dubbed-content-10892203)). Music only from the Meta Sound Collection inside Meta apps, the YouTube Audio Library on YouTube, or a cross-platform licence.

9. **Write the caption plan** per platform: Instagram up to 5 hashtags; Facebook no links, up to 5 hashtags; Shorts title under 100 characters.

10. **Mark the Trial Reel** if this is a new format (skill `growth-experiments`).

## Output format

```markdown
# Beat sheet 0114-a (Instagram Reel + YouTube Short), 18 s, loop
| time | visual | on-screen text | VO | note |
| 00.0-02.4 | Ring at full motion, low angle, crew member left for scale | 4 m of steel. Breathing. | none | hook, result_first |
| 02.4-06.0 | Slow push-in on strings separating | | none | zoom_punch at 02.4 |
| 06.0-11.0 | Timelapse: empty hall to ring (2 s ramp) | Empty hall to this in 36 hours | none | C-0017; speed_ramp x2 |
| 11.0-16.0 | Visitor walks under the ring, looks up | | none | reaction |
| 16.0-18.0 | Ring returns to opening pose | | none | loop to 00.0 |
Sound: Meta Sound Collection track <id> (IG/FB); YouTube Audio Library track <id> (Shorts)
Captions: none needed (no speech); alt text in copy pack
Trial Reel: no (format proven, L-2027-01-03)
```

## Worked example: turning a weak opening around

Draft opened with the studio logo (1.5 s) then a wide, static hall shot. Fixes: cut the logo; move the 00:14 raw shot of the ring in motion to 0.0 s; replace "Our latest work at the expo" with "4 m of steel. Breathing."; move the timelapse to the middle so the transformation pays off the hook at 06.0. The loop ending replaced an end card.

## Checks

- [ ] Length band chosen with a reason.
- [ ] Subject visible at 0.0 s; hook text visible at 0.0 s inside the safe zone.
- [ ] Payoff before the halfway point.
- [ ] Every beat has a timecode; VO timed at about 2.3 words per second.
- [ ] Captions planned for all speech.
- [ ] Music source named with its licence; no trending commercial tracks on a business account.
- [ ] Each repurposed vertical cut has its own hook and crop.
- [ ] No bait in on-screen text or caption.

## Sources

- `docs/research.md` sections 2.2 (Instagram signals, Trial Reels), 2.3 (Facebook Reels), 3.3 (retention), 4.7 (music).
- Facebook Reels best practices (vertical 9:16, hook, no recycled Reels): [Meta for Creators](https://creators.facebook.com/reels-best-practices-tips-tricks).
- Shorts views vs engaged views: [TechCrunch](https://techcrunch.com/2025/03/26/youtube-is-changing-how-youtube-shorts-views-are-counted).
