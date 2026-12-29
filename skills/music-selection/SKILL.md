---
name: music-selection
description: Choose background music a brand can prove it may use - search the licensed library and Openverse (CC0, PDM, CC BY, CC BY-SA only), score candidates against the edit's pacing, energy and mood, pass the licence gate, record rights and credit lines, flag Content ID risk, or fall back to PostPilot's original score.
---

# Music selection

The right track does two jobs: it makes the edit feel deliberate, and it survives a licence question from a client, a platform or a Content ID claim. Pick for both, in that order of proof: licence first, fit second.

## When to use

Every video item that carries music, after the edit is locked (or at least the climax and end card are fixed), and again whenever the cut changes length by more than one bar.

## Inputs

- Brief mood words, target platforms, whether it is a paid ad or a client's channel.
- The locked edit inside an allowed media folder.
- The music library (`postpilot music library`) and the rights ledger.

## Where music may come from

| Source | Licence | Use on | Credit | Content ID risk | How it enters PostPilot |
|---|---|---|---|---|---|
| Original score (`music_score`) | Owned by the brand | Every platform | None | None | Generated, recorded in the ledger automatically |
| Openverse: CC0, Public Domain Mark | No conditions | Every platform | Courtesy only | Low | `music_search` then `music_fetch` |
| Openverse: CC BY | Credit the author | Every platform | Required, every platform | Low to medium (Jamendo artists sometimes register elsewhere) | `music_search` then `music_fetch` |
| Openverse: CC BY-SA | Credit, and the video must be shared under BY-SA too (CC 4.0 section 1(a): synching music to moving images is always an adaptation) | Only with brand-guardian sign-off | Required | Low to medium | Same, never picked automatically |
| YouTube Audio Library | YouTube's Audio Library terms | YouTube only (crew rule) | Only for tracks marked "attribution required" | Low on YouTube | Download in YouTube Studio, sidecar, `postpilot music import` |
| Pixabay Music | Pixabay Content License: free commercial use, no credit needed ([summary](https://pixabay.com/service/license-summary/)) | Every platform | Not required | Medium: some tracks are registered in Content ID by their authors (shield icon on the track page) | Download by hand (there is no Pixabay music API), keep the licence certificate, sidecar, import |
| Paid libraries (Artlist, Epidemic, Musicbed) | The subscription's terms, per platform and per channel | As licensed | Per licence | Clearable through the provider's whitelist | Sidecar with `platforms` and `expires`, import |
| Refused | CC BY-NC, BY-ND, BY-NC-SA, BY-NC-ND, Sampling+, "personal use", ripped or trending commercial songs, AI music models with non-commercial weights | Nowhere | - | - | The engine refuses them |

Openverse warns that it cannot guarantee licence data, so open the landing page of every Openverse pick and check that the licence there matches before you use it ([Openverse API docs](https://api.openverse.org/v1/), [terms](https://docs.openverse.org/terms_of_service.html)).

## Steps

1. **Mood words.** Reduce the brief to three or four words the tags will contain: "premium, cinematic, tech, uplifting". The matcher also understands common synonyms (cinematic covers epic, film, trailer, orchestral; tech covers electronic, synth, futuristic; uplifting covers inspiring, positive, motivational; premium covers elegant, minimal, luxury, piano).
2. **Read the edit.** `music_analyze_video(video)` returns cut times, cuts per minute, average shot length, energy per 0.5 s, the climax and the end card. Check the climax against the editor's intent; override it with `climax=` when the reveal is elsewhere.
3. **Search.** `music_search(brief, length="short")` for reels (under 30 s), `"medium"` for 30 s to 2 min, `"long"` beyond. Library tracks come first. Anonymous Openverse use allows only a few searches a day; if you hit the limit, register a free Openverse app and store its client id and secret under `openverse` with `postpilot.secrets`, or work from the library and the score.
4. **Fetch the shortlist** (three to five Openverse tracks) with `music_fetch(id)`. Each fetch downloads into the media folder (size-capped) and writes the rights record.
5. **Match.** `music_match(video, brief, platform)` scores each analysed track:

| Part | Weight | What it measures |
|---|---|---|
| Tempo vs pacing | 30% | BPM against the band for the cut rate; half or double time counts at 90% |
| Energy | 25% | Correlation of the video's motion energy with the track's loudness once aligned |
| Mood | 25% | Share of brief words found in tags, genres and title |
| Duration | 20% | Covers the video once aligned, or loops on bar lines |

Tempo bands by cut rate: under 6 cuts/min 60-90 BPM; 6-15 80-110; 15-30 100-128; 30-60 118-140; above 60 128-160.

6. **Licence gate.** Anything with a problem is refused and listed with the reason (non-commercial, missing ledger record, wrong platform, revoked or expired licence). CC BY-SA passes with a sign-off flag but is not picked automatically. Known Content ID registration lowers the score by 10% and is reported.
7. **Decide.** Accept the top pick only if it scores 0.45 or more and you agree with its reasons after listening to the climax. Otherwise generate the original score: `music_score(video_path=video, brief=..., out_path=...)`.
8. **Credit and rights.** `music_credit(track_id, platform)` returns the credit line and `rights_id`. Put the credit line at the end of every platform's description (X gets the short form) and the id in `rights_ids` of each `queue_submit`.
9. **Content ID note.** For Pixabay tracks marked as registered, and for anything from an unknown source, add the dispute step to `manual_steps`: YouTube Studio > Content > the video > Copyright > Dispute, reason "I have a licence", with the licence certificate text and the track page URL ([YouTube Help: dispute a Content ID claim](https://support.google.com/youtube/answer/2797454)). A rejected dispute can lead to a strike, so dispute only when the licence clearly covers the use.

## Worked example

Brief: a 10 s reveal of a kinetic installation for YouTube Shorts and Instagram Reels, mood "premium, cinematic, tech, uplifting".

1. `music_analyze_video` reports cuts at 2.00, 4.00, 6.00 and 8.00 s, 24 cuts/min ("brisk"), average shot 2.0 s, climax 7.25 s, end card at 8.00 s, speech 3.0-5.0 s.
2. Tempo band for 24 cuts/min is 100-128 BPM.
3. The library has a Pixabay track at 118 BPM tagged "corporate, inspiring" (registered in Content ID) and a YouTube Audio Library track tagged "cinematic, electronic". Openverse adds a CC BY Jamendo track at 100 BPM tagged "epic, electronic, inspiring" and a CC BY-SA track tagged with all four words.
4. `music_match(..., platform="instagram")`:
   - YouTube Audio Library track: refused, licensed for YouTube only.
   - CC BY-SA track: best mood score but flagged for sign-off and skipped.
   - Jamendo CC BY: tempo 1.00, energy 0.71, mood 0.75 (cinematic, tech, uplifting), duration 1.00, total about 0.86. Its drop at 22.4 s lands on the climax at 7.25 s; music enters on a bar line at 0.05 s and ends on a downbeat at 7.25 s with a 1.2 s fade (two beats) into the end card.
   - Pixabay track: total about 0.66 after the Content ID penalty.
5. Pick the Jamendo track. Open its landing page: CC BY 4.0 confirmed. Credit line in both descriptions: `Music: "<title>" by <artist> is licensed under CC BY 4.0.`; rights id in `rights_ids`; risk note "Low to medium" in the item notes.
6. Had the Jamendo track not been there, the Pixabay track would have scored 0.66 and needed its certificate in `consent_doc` plus the dispute step; for a client channel, use the original score instead.

## Output format

```yaml
item: 0130-a
music:
  track_id: ov-8c2e...
  title: "<title>"
  licence: CC BY 4.0
  landing_page: https://www.jamendo.com/track/...
  checked_on: 2027-01-30
  rights_id: r-3fa91c0d
  credit_line: 'Music: "<title>" by <artist> is licensed under CC BY 4.0.'
  content_id: "Low to medium: ..."
  score: 0.86
  reasons: [tempo 1.00, energy 0.71, mood 0.75, duration 1.00]
  alignment: {anchor: drop, track_time: 22.44, climax: 7.25, music_start: 0.05, end_hit: 7.25, error_frames: 0}
  fallback: original score not needed
```

## Checks

- Landing page opened and licence matches.
- Rights id present in every platform version of the draft.
- Credit line present where the licence needs it.
- No CC BY-SA without brand-guardian sign-off; no NC or ND anywhere.
- Content ID risk recorded; dispute step present for registered tracks.

## Sources

- Openverse API reference and authentication: https://api.openverse.org/v1/
- Creative Commons BY 4.0 legal code, section 1(a) on synching: https://creativecommons.org/licenses/by/4.0/legalcode.en
- Pixabay licence summary: https://pixabay.com/service/license-summary/
- YouTube Help, dispute a Content ID claim: https://support.google.com/youtube/answer/2797454
- librosa (ISC licence), used for beat tracking when installed: https://github.com/librosa/librosa
