---
name: video-edit-recipe
description: Write and execute an edit recipe for a video item - selects, structure, effects, captions, music, voice-over, loudness and a variant matrix per platform - using the PostPilot media and VFX engine (ffmpeg), then verify each render.
---

# Video edit recipe

An edit recipe is a written plan for a cut that another editor could follow and get the same result. It keeps edits reproducible, lets QA check against intent, and makes variants cheap.

## When to use

Every video item, before the first cut, and again whenever a variant is added.

## Inputs

- Brief, beat sheet (skill `reel-script`) or long-form retention plan.
- Footage inside an allowed media folder; VO files; music and SFX with ledger ids; 3D renders.

## Steps

1. **Probe the sources**: `postpilot.media.probe.probe(path)` gives width, height, duration, fps and codecs. Note anything odd (variable frame rate, 8-bit log footage, mono audio).
2. **Selects**: list each usable shot with in/out timecodes. Use PySceneDetect (BSD-3) for shot boundaries and auto-editor (Unlicense) to strip silence from talking heads when installed ([research §4.4](../../docs/research.md)). Otherwise build a contact sheet with ffmpeg and pick by eye.
3. **Structure**:
   - Long-form: promise paid off inside 30 s; beats for minutes 1 to 3, 3 to 6 and 6 to end; chapters ([MrBeast memo notes](https://simonwillison.net/2024/Sep/15/how-to-succeed-in-mrbeast-production/)).
   - Vertical: follow the beat sheet; subject at 0.0 s; loop or strong last frame.
4. **Effects** from the engine (`postpilot.vfx.effects`):

| Effect | Call | Use |
|---|---|---|
| Kinetic text | `kinetic_text(text, start, end, position="lower")` | Hook text, labels, "Concept render" |
| Zoom punch | `zoom_punch(at, duration=0.3, strength=1.12)` | Emphasis on a beat |
| Glitch | `glitch(at, duration=0.4)` | Transition, sparingly |
| Light leak | `light_leak(opacity=0.3)` | Warmth on dusk shots |
| Film grain, vignette | `film_grain(10)`, `vignette()` | Finish |
| Progress bar | `progress_bar()` | Long how-to Reels |
| End card | `end_card(headline, subline, seconds=3)` | YouTube and LinkedIn only |
| Speed ramp | `speed_ramp(src, dst, start, end, factor)` | Timelapse inside a real-time shot |

5. **Captions**: `postpilot.media.captions.captions_for(video, burn=True, language="en")` writes an SRT and a burned copy. Read every line against the audio; fix brand, client and place names from the pronunciation list. Target word error rate under 5%.
6. **Voice-over**: `postpilot.voice.tts.mix_voiceover(video, voice, out, voice_delay_s, duck=True)` ducks music under speech and keeps the video stream untouched.
7. **Loudness**: -14 LUFS integrated, true peak at or below -1 dBTP. The variant cutter normalises audio; confirm with `postpilot.media.probe.measure_loudness(path)` (look at `input_i` and `input_tp`).
8. **Variants** with `video_variants` (MCP) or `postpilot.media.transcode.video_variants`. Presets: `youtube_master`, `youtube_4k` (lanczos upscale so YouTube serves a higher bitrate), `youtube_short`, `instagram_reel`, `vertical` (blur-fill by default, or centre crop), `square`, `facebook_feed`, `linkedin_video`, `x_video`.
9. **Re-edit each variant**: a new hook, crop and caption per platform. Same file everywhere is what Instagram and Facebook demote as unoriginal ([PetaPixel](https://petapixel.com/2026-04-30/new-instagram-policies-target-reposted-content/); [Meta for Creators](https://creators.facebook.com/blog/combating-unoriginal-content)).
10. **Verify every render** (step list in Checks) and record results in the recipe.

## Output format (`edit_recipe.yaml`)

```yaml
item: 0114-a
sources:
  - {file: raw/A001_C014.mp4, in: "00:00:14.2", out: "00:00:17.0", note: ring full motion}
  - {file: raw/A001_C022.mp4, in: "00:01:02.0", out: "00:01:08.0", note: strings push-in}
  - {file: raw/timelapse_hall.mp4, in: "0", out: "end", ramp: {start: 0, end: 10, factor: 4.0}}
effects:
  - kinetic_text: {text: "4 m of steel. Breathing.", start: 0.0, end: 2.4}
  - zoom_punch: {at: 2.4}
captions: none (no speech)
music: {rights_id: r-91ad33f0, source: "Meta Sound Collection", platforms: [instagram, facebook]}
music_youtube: {rights_id: r-0b7e1d55, source: "YouTube Audio Library", platforms: [youtube]}
loudness: {target_lufs: -14, true_peak_dbtp: -1}
variants:
  - {preset: instagram_reel, hook: "4 m of steel. Breathing.", length_s: 18}
  - {preset: youtube_short, hook: "How a 4 m ring moves this softly", length_s: 24}
  - {preset: linkedin_video, hook: "Load-in in 36 hours", length_s: 45, captions: burned}
verify:
  instagram_reel: {duration_s: 18.03, lufs: -14.2, tp: -1.3, blackdetect: none, check_media: []}
```

## Checks

- [ ] Duration within 0.1 s of plan; A/V offset under 40 ms (play the clap or a hard sound sync point).
- [ ] No black frames in the first second: `ffmpeg -hide_banner -i out.mp4 -vf blackdetect=d=0.1:pix_th=0.10 -an -f null -`.
- [ ] Loudness -14 LUFS plus or minus 1 LU; true peak at or below -1 dBTP.
- [ ] Captions checked by ear; names spelled correctly.
- [ ] `postpilot.media.presets.check_media(probe(path), preset)` returns an empty list for each variant.
- [ ] Every music, SFX and footage source has a ledger id valid for that platform.
- [ ] Renders of unbuilt work carry "Concept render" for their full duration.
- [ ] No controller screens, part labels or supplier names readable on screen.

## Sources

- `docs/research.md` sections 3.3 (retention), 4.3 (captions), 4.4 (editing tools and licences), 4.7 (music), 5.2 (originality).
- YouTube Audio Library licence (YouTube-only use): [YouTube Help 3376882](https://support.google.com/youtube/answer/3376882?hl=en).
