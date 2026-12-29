---
name: disclosure-check
description: Decide and apply the right disclosure for every item - set ai_usage (none, assistive, synthetic_unrealistic, synthetic_realistic), map it to the YouTube synthetic-media flag, the Instagram/Facebook AI label step, caption notes on LinkedIn and X, "concept render" labels, India SGI rules, and ASCI labels with on-screen durations for paid, collaboration and employee content.
---

# Disclosure check

Disclosure is cheap and non-disclosure is expensive. YouTube says disclosure alone does not limit reach, while consistent non-disclosure can bring a forced label, removal or YPP suspension ([YouTube Help 14328491](https://support.google.com/youtube/answer/14328491?hl=en-IN)). From 2 December 2026, unlabelled realistic AI posts on Instagram lose recommendation eligibility ([TechCrunch](https://techcrunch.com/2026/12/02/instagram-cracks-down-on-undisclosed-realistic-ai-generated-content/)).

## When to use

On every item before QA sign-off, and on every reply that includes media.

## Inputs

- `asset_manifest.json` (each asset's `ai_usage`, maker, source).
- Brief (paid, collaboration, employee, client-funded?).
- Draft per platform.

## Steps

1. **Set `ai_usage` for each asset**, then take the highest for the draft:

| Value | Means | Examples |
|---|---|---|
| `none` | No AI in the asset | Camera footage, own photos, human design |
| `assistive` | AI helped production but did not create realistic depictions | Scripts, captions, titles, ideas, upscaling, noise repair, own-voice VO clone |
| `synthetic_unrealistic` | AI-made or AI-altered but clearly not real | Stylised animation, abstract visuals, obvious fantasy |
| `synthetic_realistic` | Could be mistaken for real | AI person, another person's synthetic voice, AI footage of a real place or event, render composited into real venue footage, AI music as the main focus |

   This follows YouTube's lists of what needs and does not need disclosure (same help article).
2. **Map to each platform** for `synthetic_realistic`:

| Platform | Required | How |
|---|---|---|
| YouTube | `contains_synthetic_media=true` | Draft field; the API sets `status.containsSyntheticMedia` |
| Instagram | AI info label + caption note | Label is an in-app step (`manual_steps`); note in text |
| Facebook | AI info label + caption note | Same; Pages posting AI-generated people need the "AI-generated Page" label |
| LinkedIn | Caption note | "AI-generated visual" or "Made with AI." |
| X | Caption note | Same |

3. **Apply it** with the engine, before submitting (it changes the fingerprint):

```bash
python - <<'EOF'
from postpilot.disclosure import apply_disclosure, disclosure_problems, asci_problems
from postpilot.models import PostDraft
d = PostDraft(platform="instagram", text="Concept: the ring in a night market.", ai_usage="synthetic_realistic")
d = apply_disclosure(d)               # adds caption note and the Meta 'AI info' manual step
print(disclosure_problems(d), d.manual_steps)
EOF
```

4. **Concept renders**: anything not built carries "Concept render" on screen for the full duration and in the first caption line, whatever its `ai_usage`.
5. **Provenance**: keep C2PA and camera metadata on real footage so Instagram can show "Captured with a camera"; never strip AI metadata. Meta's label detection reads C2PA and IPTC ([TechCrunch, July 2024](https://techcrunch.com/2024/07/01/meta-changes-its-label-from-made-with-ai-to-ai-info-to-indicate-use-of-ai-in-photos)).
6. **India SGI rules** (IT Rules amendment, notified 10 February 2026, in force 20 February 2026): platforms must label synthetically generated information and ask users to declare it. When a platform asks, declare truthfully. Routine edits, subtitles and translation that do not change meaning are excluded ([Chambers summary](https://chambers.com/articles/who-must-label-ai-content-in-india-it-rules-2026)).
7. **ASCI labels** when there is a material connection: money, free or discounted products, gifts, trips, barters, awards, family or employment ties ([ASCI guidelines](https://www.ascionline.in/social/wp-content/uploads/2025/04/ASCI-Influencer-Guidelines.pdf)):
   - Labels: Ad, Advertisement, Sponsored, Collaboration, Partnership, Employee, Free gift, Affiliate.
   - Upfront: in the title or the first part of the caption, never at the end, behind "more" or among hashtags. The engine's `asci_problems(draft)` checks the first 150 characters.
   - Image or video-only posts: superimpose the label on the visual.
   - On-screen duration: up to 15 s video, at least 3 s; 15 s to 2 min, one third of the length; 2 min or longer, the whole section where the brand is mentioned.
   - Instagram "Paid partnership" and YouTube "Includes paid promotion" are in-app steps.
   - Employees posting about the brand use "Employee"; an AI presenter must say viewers are not talking to a real person.
8. **Record** the disclosure section in `qa_report.json`.

## Output format

```json
{"check": "disclosure", "item": "0120-c", "ai_usage": "synthetic_realistic",
 "youtube": {"contains_synthetic_media": true},
 "instagram": {"caption_note": "Made with AI.", "manual_steps": ["Turn on the 'AI info' label in the app (Advanced settings) before or right after posting."]},
 "linkedin": {"caption_note": "AI-generated visual"},
 "concept_render_label": "on screen 00:00-00:12; first caption line",
 "asci": {"label": "Collaboration", "position": "caption start + on-screen 00:00-00:05 (15 s video)"},
 "result": "pass"}
```

## Checks

- [ ] Every asset has an `ai_usage`; the draft carries the highest.
- [ ] `synthetic_realistic` drafts pass `disclosure_problems` with no output.
- [ ] Concept renders labelled on screen and in caption.
- [ ] ASCI label upfront and on screen for the required duration; `asci_problems` empty.
- [ ] In-app steps listed in `manual_steps`.
- [ ] Provenance metadata intact.

## Sources

- `docs/research.md` sections 5.3 (AI disclosure) and 5.6 (ASCI).
