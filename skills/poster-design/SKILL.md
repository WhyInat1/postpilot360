---
name: poster-design
description: Make a single-canvas social visual - poster, quote card, story frame or announcement - at the exact platform size with the brand kit, then check it against the Hallmark floor and tells, contrast, safe zones and rights before export.
---

# Poster design

A social poster has one job: say one thing clearly at phone size, in the brand's look. The engine renders HTML/CSS templates with Playwright (or Pillow when no browser is installed) at exact sizes and refuses designs with placeholder copy, failed contrast or the wrong size. This skill covers the decisions the engine cannot make.

## When to use

Event announcements, quote cards, "now live" covers, story frames, LinkedIn single images, X images and YouTube community posts.

## Inputs

- Brief and copy pack (headline, subline, CTA).
- Photos or frames with rights records, or none (type-only poster).
- Brand kit, the `[brand_kit]` table in `~/.postpilot/config.toml` (fallback `~/.postpilot/brand.toml`): `primary`, `secondary`, `accent`, `background`, `text`, `heading_font`, `body_font`, `logo_path`.

## Steps

1. **Pick the size** for the platform with `postpilot.design.poster.size_for(platform, fmt)`:

| Platform and format | Size key | Pixels |
|---|---|---|
| Instagram feed | `instagram_portrait` | 1080x1350 |
| Instagram or Facebook story | `instagram_story` / `facebook_story` | 1080x1920 |
| Facebook feed | `facebook_post` | 1080x1350 |
| LinkedIn feed | `linkedin_portrait` | 1080x1350 |
| X | `x_landscape` | 1600x900 |
| YouTube community | `youtube_community` | 1080x1080 |

2. **Write one headline**, 2 to 8 words. If the poster needs more, it is a carousel.
3. **Choose the image.** Real photos of the brand's own work beat stock. A render of unbuilt work carries "Concept render" on the image. Every image gets a ledger id.
4. **Render**:

```bash
python - <<'EOF'
from postpilot.design.poster import make_poster, make_quote_card, make_story_frame, size_for
make_poster("Doors open Friday", "out/poster_ig.jpg", subline="Hall 3, stand 14",
            cta="See the build log", size=size_for("instagram", "feed"),
            background_image="frames/ring_dusk.jpg")
make_quote_card("We plan the load-in before we plan the look.", "Head of Production, <brand>",
                "out/quote_li.png", size=size_for("linkedin", "square"))
make_story_frame("Live now on YouTube", "out/story.png", platform="instagram", cta="Link in profile")
EOF
```

   `make_quote_card` refuses a quote with no author. Quotes come from real people who approved the wording.
5. **Hallmark floor** (never ships; [Nutlope/hallmark](https://github.com/Nutlope/hallmark)):
   - Contrast at least 4.5:1 for body text and 3:1 for large display text (WCAG AA), measured against the colour actually under the text, including photo areas.
   - No invented facts, numbers or quotes.
   - Nothing important cut off on a phone: check the 4:5 crop for feed and the safe zones for stories (top 250 px, bottom 340 px of 1080x1920).
6. **Hallmark tells** (read as machine-made; remove them):
   - A small label above every heading.
   - Tracked all-caps labels used as decoration.
   - One coloured word in a headline as the only idea.
   House additions: no gradient blobs or stock 3D shapes that mean nothing, and no more than two typefaces (the brand kit allows exactly two).
7. **Phone check**: open the file scaled to 360 px wide. Headline readable in one glance; subline readable without zooming.
8. **Export**: JPEG for Instagram (the API accepts JPEG only for images); PNG is fine elsewhere. Keep files under about 8 MB.
9. **Metadata**: do not strip C2PA or camera metadata from real photos in the composition.

## Output format

```json
{
  "item": "0120-p",
  "template": "poster",
  "size": "instagram_portrait",
  "file": "out/poster_ig.jpg",
  "text": {"headline": "Doors open Friday", "subline": "Hall 3, stand 14", "cta": "See the build log"},
  "images": [{"path": "frames/ring_dusk.jpg", "rights_id": "r-7a91c3e2"}],
  "contrast": {"headline": 11.2, "subline": 7.9},
  "checks": {"hallmark_floor": "pass", "hallmark_tells": "pass", "phone_360px": "pass"},
  "ai_usage": "none"
}
```

## Worked example

Draft: "INTRODUCING" in tracked caps above "The Future of Experiential", the word "Future" in orange, a stock gradient background, four lines of body copy. Fixes: drop the "INTRODUCING" label (tell); replace the headline with the specific news, "Doors open Friday"; use a real dusk photo of the installation; move the four lines into the caption; keep orange only for the CTA pill. Contrast rose from 3.1:1 to 7.9:1 on the subline.

## Checks

- [ ] Exact size for the platform.
- [ ] One headline, 2 to 8 words.
- [ ] Contrast 4.5:1 body, 3:1 large, measured on the real background.
- [ ] Safe zones respected; nothing lost at the 4:5 crop.
- [ ] No Hallmark tells; two typefaces at most.
- [ ] Every image has a ledger id; renders say "Concept render".
- [ ] JPEG for Instagram.
- [ ] Readable at 360 px wide.

## Sources

- `docs/research.md` section 4.1 (design tools, Hallmark) and 5.3 (provenance metadata, AI labels).
- Instagram Content Publishing (JPEG only): [Meta docs](https://developers.facebook.com/docs/instagram-platform/content-publishing/).
- WCAG 2.1 contrast minimum: [W3C](https://www.w3.org/WAI/WCAG21/Understanding/contrast-minimum.html).
