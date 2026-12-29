---
name: meme-making
description: Turn a trend or an inside joke from the brand's world into a meme or short captioned clip using only rights-cleared templates (brand-owned footage, bundled CC0 templates, public domain, licensed stock), with a rights record and a tone check. Use whenever a meme, reaction image or captioned clip is planned.
---

# Meme making

Memes earn sends, and sends are the signal Instagram weighs most for reach beyond followers ([Search Engine Journal](https://www.searchenginejournal.com/instagram-algorithm-shift-why-sends-matter-more-than-ever/521389/)). They also carry the most rights risk of any format: the popular templates are photos and film stills that someone owns.

## When to use

- A trend in the digest fits the audience's daily life (for an experiential studio: load-in calls, client changes, show-day nerves, build crews).
- A culture slot in the calendar.
- Never for tragedies, accidents, communal or political events, or another brand's crisis.

## Inputs

- Trend digest row with source and risk rating.
- Brand voice and no-go topics.
- Template library with ledger ids: `~/.postpilot/media/library/memes/`.

## Steps

1. **Find the true thing.** A meme lands when the audience thinks "that is us". Write the observation in one plain sentence first: "Clients always ask for one more change during the walkthrough."
2. **Choose the template source**, in this order:
   1. Brand-owned photo or clip: the team's own footage; anyone recognisable has signed a model release.
   2. Bundled CC0 templates from the engine: `spotlight`, `versus`, `four_panel`, `sunrise` (original artwork, CC0-1.0).
   3. Public-domain or CC0 images with a recorded source URL.
   4. Licensed stock with the licence ID stored.
3. **Reject famous templates.** Film and TV stills, celebrity photos, sports broadcast frames and well-known meme photos are owned. In *Griner v. King* (8th Cir. 2024) a campaign's use of the "Success Kid" photo was held not to be fair use ([Plagiarism Today](https://www.plagiarismtoday.com/2024/06/11/success-kid-copyright-fair-use-and-memes/); [US Copyright Office summary](https://www.copyright.gov/fair-use/summaries/Griner-v-King-104-F-4th-1-8th-Cir-2024.pdf)). India's fair dealing rules have no specific parody or satire exception ([Asia IP](https://asiaiplaw.com/sector/copyright/memes-fair-dealing-and-limitations-on-indias-listed-exceptions)). The engine refuses names it recognises (`matches_known_template`) and any template with `Rights.UNKNOWN`.
4. **Write the caption**: setup on top, turn at the bottom; under 12 words total; readable in under 3 seconds.
5. **Make it**:

```bash
python - <<'EOF'
from postpilot.memes.meme import caption_image, caption_video, Rights
caption_image("out/walkthrough.jpg", top="Install done. Client walkthrough.", bottom="\"Can it be a bit more... blue?\"",
              template="versus", rights=Rights.CC0)
caption_video("library/crew_sleeping_roadcase.mp4", "out/loadin.mp4", top="4 am load-in", bottom="Doors at 10",
              rights=Rights.OWN, confirm_rights=True)
EOF
```

6. **File the rights record**: `postpilot.rights.ledger.record(asset, licence, kind="meme", source_url=..., consent_doc=...)`; put the id in the draft's `rights_ids`.
7. **Tone check** with `brand-guardian` if the meme touches a person, place, belief, community or brand. Punch up or at the situation, never down at people.
8. **Phone check** at 360 px wide.

## Output format

```json
{
  "item": "0116-m",
  "observation": "Clients ask for one more change during the walkthrough.",
  "template": {"source": "bundled", "name": "versus", "licence": "CC0-1.0"},
  "caption": {"top": "Install done. Client walkthrough.", "bottom": "\"Can it be a bit more... blue?\""},
  "file": "out/walkthrough.jpg",
  "rights_ids": ["r-5e0f1b77"],
  "tone_check": "pass: targets the situation, no client named",
  "ai_usage": "none"
}
```

## Worked example

Trend: a film dialogue going viral in India this week. Tempting move: caption a still from the film. Rejected: film still, owned by the studio. Alternative: recreate the joke's structure with the team's own photo of the crew staring at a 14-page change list, captioned in the same rhythm, without quoting the dialogue. Same recognition, no rights risk.

## Checks

- [ ] Template source is owned, bundled CC0, public domain with URL, or licensed with ID.
- [ ] Model release on file for every recognisable person.
- [ ] No film or TV stills, celebrity photos, sports broadcast frames, other brands' logos.
- [ ] Caption under 12 words, readable at 360 px.
- [ ] Tone check logged where needed.
- [ ] Ledger id in `rights_ids`.
- [ ] No tragedy, communal, religious or political content.

## Sources

- `docs/research.md` sections 4.6 (memes and rights) and 2.2 (sends per reach).
- Instagram originality rules (reposted content not recommended): [PetaPixel](https://petapixel.com/2026-04-30/new-instagram-policies-target-reposted-content/).
