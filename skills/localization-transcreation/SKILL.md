---
name: localization-transcreation
description: Adapt captions, hooks, titles, on-screen text, subtitles and VO scripts into Hindi, Kannada, Tamil, Telugu, Hinglish and Gulf Arabic by transcreation - same meaning, claims and disclosures, native phrasing - with a glossary, cultural checks, SRT timing and native-speaker review.
---

# Localization by transcreation

Transcreation keeps the intent and the facts and rewrites the words so a native reader feels it was written for them. Literal translation of a hook usually kills it. India's audience is multilingual: 77% of Gen Z viewers watched translated content in YouTube's 2025 India review ([Social Samosa](https://www.socialsamosa.com/industry-updates/77gen-z-india-watched-dubbed-content-10892203)), and multi-language audio brought creators over 25% of watch time from other-language views ([Business Today](https://www.businesstoday.in/technology/news/story/youtube-launches-multi-language-audio-for-millions-of-creators-extending-global-reach-with-auto-dubbing-493458-2025-09-11)).

## When to use

- Explainers and case studies for north and south Indian audiences.
- Gulf campaigns (Arabic captions or subtitles; English often stays primary for B2B).
- Event coverage in a regional city.
- Any localized ad (with `paid-social-planner`).

## Inputs

- Final English copy pack, SRT, VO script, brief, claims ledger.
- Glossary `~/.postpilot/brand/glossary.yaml` and pronunciation list.

## Steps

1. **Decide the language mix** per platform and audience: full localization (captions, subtitles, VO), subtitles only, or Hinglish caption with English video. Silent, music-led edits travel across languages without any change.
2. **Lock the glossary**: brand name, product and installation names, and client names stay in official spelling; decide transliteration for technical terms ("kinetic" often stays in English inside Hindi copy).
3. **Draft** with `localize_text` / `localize_subtitles` (MCP) or `postpilot localize` when your engine has them; otherwise write the draft yourself.
4. **Transcreate hooks**: keep the hook pattern (result first, question, before/after) and rewrite the words. Example: English "4 m of steel. Breathing." becomes Hindi "4 मीटर का स्टील, जो साँस लेता है।" (a literal "4 मीटर स्टील। साँस लेते हुए।" reads broken).
5. **Keep facts identical**: numbers, units, dates, ledger claims, ASCI labels and AI disclosure notes. Convert units only if the audience expects it, and keep the ledger figure.
6. **Cultural check**:
   - Festivals and religious references: use only when the brand has a real connection; never for humour.
   - Colours, gestures and imagery with regional meaning.
   - Gulf: modest imagery norms, Friday and Ramadan timing, right-to-left layout for Arabic text, Arabic numerals or Eastern Arabic numerals as the audience expects.
   - Regional sensitivities between states and languages: never rank or compare.
7. **Subtitles**: re-time per language from the English SRT; at most 2 lines; about 42 characters per line for Latin script; keep reading speed comfortable (house ceiling about 17 characters per second); no line under 1 s on screen; line breaks at natural phrase boundaries; Indic scripts need fonts with full conjunct support when burned in.
8. **VO scripts**: shorten lines to fit the timing (Hindi and Tamil often run longer than English); hand to `voice-producer` for Indic Parler-TTS or a human voice.
9. **Hashtags and keywords**: regional hashtags only where people actually use them; keep caps.
10. **Native review**: a fluent speaker reads every public line in a new language or any sensitive post; record the reviewer.
11. **QA**: `qa_check(platform, text)`; burn-in preview at phone size.

## Output format

```yaml
item: 0118-a
languages:
  hi:
    youtube_title: "4 मीटर की काइनेटिक इंस्टॉलेशन, 36 घंटे में तैयार"
    caption_ig: "4 मीटर का स्टील, जो साँस लेता है। 36 घंटे में खाली हॉल से यह तक।"
    srt: subs/0118-a.hi.srt
    reviewer: "<name>, native Hindi speaker"
    glossary_terms_kept: [brand name, "kinetic installation" in title]
  ar:
    caption_ig: "<Arabic caption>"
    layout: rtl
    reviewer: "<name>"
claims_unchanged: [C-0017]
disclosure_unchanged: true
```

## Worked example

English Reel caption: "Empty hall at 9 am. This by 9 pm next day." A literal Hindi translation kept the clock times but lost the rhythm and read like a schedule. Transcreated Hindi: "सुबह 9 बजे खाली हॉल। अगले दिन रात 9 बजे तक यह।" kept both times (they match claim C-0017), the two-beat rhythm and the before/after pattern. For the Gulf version, the caption stayed in English with Arabic subtitles on the video, because the B2B audience reads English, and the subtitles let Arabic-first viewers follow.

## Common mistakes

- Translating idioms word for word ("game day" means nothing in Kannada); rewrite the idea.
- Translating the brand name or a product name; keep the glossary.
- Shipping burned Hindi subtitles in a font without conjunct support; letters break apart.

## Checks

- [ ] Brand, product and client names in official spelling in every language.
- [ ] Numbers, claims, labels and disclosures identical to the source.
- [ ] Hooks transcreated, not literal.
- [ ] Cultural check done; nothing religious or communal used for reach or humour.
- [ ] SRT timing and line length within the house limits; fonts render the script correctly.
- [ ] Native-speaker review logged where required.

## Sources

- `docs/research.md` sections 2.1 (multi-language audio), 3.6 (India language notes), 4.2 (Indic TTS).
- India IT Rules SGI exclusion for translation and subtitles that do not change meaning: [Chambers summary](https://chambers.com/articles/who-must-label-ai-content-in-india-it-rules-2026).
