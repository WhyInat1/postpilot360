---
name: voiceover
description: Produce a voice-over - time the script to the edit, choose a TTS backend by language and licence (piper, kokoro, indic_parler, elevenlabs with a paid key), apply the pronunciation list, synthesize, clean, level and mix under the video, and file the rights record.
---

# Voice-over

A voice-over must sound clear, say every name right, fit the cut, and carry a licence that allows commercial use on every target platform. Several popular open voices fail the last test.

## When to use

Explainers, case-study narration, Hindi or Kannada versions of an English edit, and any vertical cut where on-screen text alone cannot carry the idea.

## Inputs

- VO lines from `script.md` with target timecodes.
- `~/.postpilot/brand/pronunciation.toml` (brand, client, place and product names).
- Brief tone (warm, matter-of-fact, energetic).

## Steps

1. **Time the script.** Plan English VO at about 2.3 words per second (planning figure; adjust after the first preview). A 15 s beat holds about 34 words. Cut words rather than speed up the voice.
2. **Write for the ear.** Spell numbers and names the way they should be spoken ("thirty six hours", "four metre ring"). Short sentences. One breath per line.
3. **Choose the engine** by language and licence ([research §4.2](../../docs/research.md)):

| Language | Default | Licence | Notes |
|---|---|---|---|
| English | Kokoro-82M ([HF](https://huggingface.co/hexgrad/Kokoro-82M)) | Apache-2.0 code and weights | Good default; voices like `af_heart`, `am_michael` |
| English, commercial Piper voice | Piper (`piper` backend, external binary) | Engine GPL-3.0, run as a separate program; each voice has its own licence | Only voices on the commercial allowlist (`postpilot voice licences`) |
| Hindi, Kannada, Tamil, Telugu, Marathi, Bengali and more | Indic Parler-TTS ([HF](https://huggingface.co/ai4bharat/indic-parler-tts)) | Apache-2.0, gated | 21 languages, 69 voices; accept terms on HF first |
| Hindi (drafts only) | Kokoro Hindi voices | Apache-2.0 | Graded C in Kokoro's own table; check by ear |
| Any | ElevenLabs | Paid plans include a commercial licence ([help](https://elevenlabs.io/docs/help-center/legal/can-i-publish-the-content-i-generate-on-the-platform)) | Off by default; key in the OS keychain |

4. **Blocked for brand content**: Piper voices whose model card says non-commercial (Hindi `pratham` and `priyamvada` and `en_US/ryan` are CC BY-NC-SA 4.0; `en_GB/alan` is "Not licensed for commercial use", [voice cards](https://huggingface.co/rhasspy/piper-voices)); Coqui XTTS-v2 (Coqui Public Model License, non-commercial, [HF](https://huggingface.co/coqui/XTTS-v2)); F5-TTS weights (CC-BY-NC-4.0, [HF](https://huggingface.co/SWivid/F5-TTS)); ElevenLabs free plan. The engine enforces this list: `synthesize` (and `voice_synthesize` over MCP) refuses these voices and any Piper voice not on the commercial allowlist, and says which licence blocked it. See the full list with `postpilot voice licences`. `allow_noncommercial=True` exists only for the user's personal, non-business use. A voice you own is declared in `~/.postpilot/voice_licences.toml` with its licence and source.
5. **Synthesize**:

```bash
python - <<'EOF'
from postpilot.voice.tts import synthesize, get_backend
print("available:", get_backend("auto").name)
synthesize("Four metres of steel. Ready in thirty six hours.", voice="af_heart",
           out_path="out/vo_en_beat1.wav", backend="kokoro")
# Hindi, Kannada, Tamil, Telugu: Indic Parler-TTS (pip install 'postpilot360[indic]')
synthesize("चार मीटर स्टील, छत्तीस घंटे में तैयार।", voice="hi:Rohit",
           out_path="out/vo_hi_beat1.wav", backend="indic_parler")
EOF
```

Indic Parler-TTS voices: a language code (`hi`, `kn`, `ta`, `te`), `lang:Speaker` (`kn:Anu`, `te:Prakash`), a speaker name, or a full description of the voice and recording.

6. **Listen to the whole file** against the pronunciation list. Fix mispronunciations by respelling the word in the script, not by hoping.
7. **Check timing**: each line within 5% of its planned length (`postpilot.media.probe.probe(path).duration_s`).
8. **Mix**: `postpilot.voice.tts.mix_voiceover(video, voice, out, voice_delay_s=0.4, duck=True)` ducks the music bed under speech and keeps the video untouched.
9. **Level**: -14 LUFS integrated, true peak at or below -1 dBTP; confirm with `media_qa(path, platform)` (or `postpilot qa media`), which also flags an audio track longer or shorter than the video.
10. **File the rights record** with `postpilot.rights.ledger.record(..., kind="voice")`: engine, model licence, voice id, source URL.
11. **Disclosure**: synthetic narration in the brand's own neutral voice is production help. An AI voice presented as a real, named person, or a clone of anyone other than the consenting owner, is realistic synthetic media: set `ai_usage="synthetic_realistic"` and disclose ([YouTube Help 14328491](https://support.google.com/youtube/answer/14328491?hl=en-IN)). An AI presenter is a virtual influencer under ASCI and must say so ([ASCI guidelines](https://www.ascionline.in/social/wp-content/uploads/2025/04/ASCI-Influencer-Guidelines.pdf)).

## Output format

```yaml
item: 0118-a
lines:
  - {beat: 1, text: "Four metres of steel. Ready in thirty six hours.", planned_s: 3.5, actual_s: 3.4, file: out/vo_en_beat1.wav}
  - {beat: 2, text: "Every segment arrives pre-wired.", planned_s: 2.0, actual_s: 2.1, file: out/vo_en_beat2.wav}
engine: kokoro
voice: af_heart
licence: Apache-2.0
rights_id: r-2b8c40aa
pronunciation_checked: true
mix: {file: out/ring_master_vo.mp4, lufs: -14.1, true_peak: -1.2}
ai_usage: assistive
```

## Worked example: Hindi version

English master narrated with Kokoro. For the Hindi track: translate with a native speaker's review; keep the brand name in its official spelling; synthesize with Indic Parler-TTS (a calm male Hindi voice); re-time lines because Hindi runs longer, and trim words rather than speed up; upload as an additional audio track in YouTube Studio (multi-language audio, rolled out widely in September 2025, [Business Today](https://www.businesstoday.in/technology/news/story/youtube-launches-multi-language-audio-for-millions-of-creators-extending-global-reach-with-auto-dubbing-493458-2025-09-11)).

## Checks

- [ ] Engine and voice on the allowed list (`synthesize` did not refuse it; never `allow_noncommercial` for brand content).
- [ ] Every name pronounced correctly (full listen).
- [ ] Each line within 5% of plan.
- [ ] -14 LUFS plus or minus 1 LU, true peak at or below -1 dBTP.
- [ ] Rights record with engine, licence and voice id.
- [ ] Consent document on file for any cloned voice (owner only).
- [ ] `ai_usage` set and disclosure applied where realistic.

## Sources

- `docs/research.md` sections 4.2 (TTS licences), 5.3 (AI disclosure), 5.6 (ASCI virtual influencers).
