---
name: beat-sync-edit
description: Make an edit and its music move together - land a drop or downbeat on the reveal to the frame, enter on a bar line, loop on bar lines, end on a downbeat before the end card, snap cuts to beats with a beat map, cut montages on the beat, and mix under speech at -14 LUFS.
---

# Beat-sync edit

Viewers feel sync before they notice it: a reveal that lands on the drop reads as intent, a cut half a beat late reads as an accident. This playbook turns the music's grid and the edit's cuts into a short list of frame-accurate changes.

## When to use

- After `music-selection` has picked a track (or the original score).
- When building a montage from selects (event recap, product details, BTS).
- Whenever the cut changes: re-run the analysis, never reuse an old alignment.

## Terms

| Term | Meaning |
|---|---|
| Beat | One pulse of the music. At 120 BPM, a beat every 0.5 s. |
| Bar | A group of beats, four in almost all background music. At 120 BPM a bar is 2.0 s. |
| Downbeat | The first beat of a bar; the strongest place to cut or reveal. |
| Drop | A bar line where the music gets clearly louder (3 dB or more) than the bar before. |
| Climax | The video's reveal: highest motion energy plus the tightest cluster of cuts, snapped to a cut. |
| End card | The final short shot (logo, call to action). The music should resolve on or before it. |
| Frame | One picture. 25 fps = 40 ms, 30 fps = 33 ms. Sync errors are counted in frames. |

## Steps

1. **Analyse both sides.**
   - `music_analyze_video(video)`: cuts, climax, end card, speech regions.
   - `music_analyze_audio(track)`: tempo, beats, downbeats, drops. Beats are placed on the attack of each transient (a few milliseconds of error), not on a 12 ms analysis frame.
2. **Align.** `music_match` (or `postpilot.music.match.align`) chooses the anchor: a drop if the track has one, otherwise the strongest downbeat that lets the music cover the video. It then:
   - shifts the track so the anchor plays exactly at the climax (`error_frames` must be 0 or 1);
   - starts the music on the first bar line at or after the shifted start (a 20 ms fade-in avoids a click);
   - loops on bar lines if the track is short, before the anchor when the music would otherwise start late, after it to reach the end card;
   - ends on the last downbeat at or before the end card, then fades for two beats (or fades into that downbeat if the video ends there).
3. **Beat map.** For each cut, the nearest beat the viewer hears and the frames to move:

| Shift | Action |
|---|---|
| 0 frames | Leave it |
| 1 to 6 frames (within 0.25 s) | Move the cut to the beat; trim the outgoing shot, not the incoming one, so actions stay intact |
| More than 0.25 s | It sits between beats: leave it, or re-time the shot if it matters |

Put the biggest picture changes on downbeats, smaller ones on beats; leave dialogue cuts where the words need them.
4. **Re-analyse after changes.** Moving cuts can move the climax snap. Run step 1 and 2 again on the new cut.
5. **Mix.** `music_mix(video, track_id=..., out_path=out)` lays the aligned music, ducks it 12 dB under speech with 0.25 s ramps, levels the whole mix to -14 LUFS integrated with a peak limiter (true peak stays under -1.5 dBTP), and copies the video stream untouched.
6. **Montage** (selects without a fixed cut): `music_montage(clips, music, beats_per_clip=2, out_path=out)` cuts one clip every N beats from the first downbeat, frame-exact (cut times are rounded to whole frames from the start, so errors never add up). Use 1 beat per clip above 30 cuts/min energy, 2 for 15-30, 4 for slow, premium pieces.
7. **Listen once at full volume and once on a phone speaker.** Check the hit on the reveal, the ducking under every line of VO, and that the last note is not cut.

## Worked example

Locked cut: 10 s, 25 fps, cuts at 2.00, 4.00, 6.00 and 8.00 s, climax 7.25 s, end card 8.00 s. Track: 100 BPM (beat 0.6 s, bar 2.4 s) with a drop at 22.44 s.

1. Offset = 22.44 - 7.25 = 15.19 s: track second 15.19 plays at video 0.00.
2. First bar line at or after 15.19 in the track is 15.24, so the music enters at video 0.05 s with a 20 ms fade.
3. Downbeats the viewer hears: 0.05, 2.45, 4.85, 7.25 s; beats every 0.6 s between them. The drop lands on 7.25 s, error 0 frames.
4. End card at 8.00 s: the last downbeat at or before it is 7.25 s; the music fades over 1.2 s (two beats) into the end card.
5. Beat map at 25 fps:

| Cut | Nearest beat | Shift | Note |
|---|---|---|---|
| 2.00 | 1.85 | -4 f | move 4 frames earlier |
| 4.00 | 4.25 | +6 f | move 6 frames later |
| 6.00 | 6.05 | +1 f | move 1 frame later |
| 8.00 | 7.85 | -4 f | end card while the music fades: leave it |

6. The editor moves the 2.00 and 6.00 cuts, leaves 4.00 (it sits inside a VO line, 3.0-5.0 s), then re-runs the analysis: the climax still snaps to 7.25 s, alignment unchanged.
7. `music_mix` reports ducking `regions` (3.0-5.0 s) and -14.0 LUFS.

## Output format

```yaml
item: 0130-a
alignment: {anchor: drop, anchor_track_s: 22.44, climax_s: 7.25, music_start_s: 0.05, loops: 0,
            end_hit_s: 7.25, fade_out_s: 1.2, error_frames: 0}
beat_map:
  - {cut: 2.00, beat: 1.85, frames: -4, action: moved}
  - {cut: 4.00, beat: 4.25, frames: +6, action: kept (inside VO line)}
  - {cut: 6.00, beat: 6.05, frames: +1, action: moved}
  - {cut: 8.00, beat: 7.85, frames: -4, action: kept (end card)}
mix: {file: out/0130-a_master.mp4, ducking: regions, lufs: -14.0, video_copied: true}
```

## Checks

- `error_frames` is 0 or 1 and the hit sounds on the picture change.
- Music starts on a bar line or under a fade; no click at the start.
- Last downbeat at or before the end card; nothing cut mid-note.
- Every VO line audible over the music (ducked 12 dB or more).
- Integrated loudness -14 LUFS plus or minus 1 LU; true peak at or below -1.5 dBTP.
- Re-analysed after the last cut change.

## Sources

- ffmpeg filters used: `select` scene score and `showinfo`, `signalstats`, `silencedetect`, `volume` expressions, `loudnorm` (measurement), `alimiter`: https://ffmpeg.org/ffmpeg-filters.html
- librosa beat tracking (ISC licence), used when installed: https://librosa.org/doc/latest/generated/librosa.beat.beat_track.html
- YouTube loudness normalisation reference level (-14 LUFS) is widely documented by audio engineers; platforms do not publish a spec, so treat it as a target, not a rule.
