---
name: carousel-design
description: Plan and render a carousel - Instagram (up to 10 JPEG slides at 1080x1350) or LinkedIn document (PDF pages at 1080x1350) - with one idea per slide, a hook on slide 1, a summary on the last slide, alt text for every slide and the brand kit applied.
---

# Carousel design

Carousels suit process stories and lists: each swipe is a small commitment, and a good first slide earns it. On LinkedIn, document (PDF) posts are the strongest format in Buffer's data ([Buffer](https://buffer.com/resources/linkedin-algorithm/)); on Instagram the Content Publishing API allows up to 10 items per carousel and JPEG only for images ([Meta docs](https://developers.facebook.com/docs/instagram-platform/content-publishing/)).

## When to use

- A process with 4 to 9 steps (build, load-in, testing).
- A list of lessons or mistakes.
- A before/after story told in stills.
- The LinkedIn document slot in the weekly calendar.

## Inputs

- Brief and copy pack (hook, body points).
- Real frames or photos with rights records.
- Brand kit (`[brand_kit]` table in `~/.postpilot/config.toml`).

## Steps

1. **Outline on paper first**: one sentence per slide. If a slide needs two sentences to make sense, split it. Count: 5 to 8 slides is the usual sweet spot; never more than 10 for Instagram.
2. **Slide 1 is the hook** (skill `hook-writing`). It must work as a single post if no one swipes.
3. **Middle slides**: one idea each; a short title (up to about 8 words) and an optional body line. Use real photos where they prove the point.
4. **Last slide**: the summary or the single takeaway, plus a plain next step ("Full build log on our YouTube"). No "share this with a friend".
5. **Render** with the engine:

```bash
python - <<'EOF'
from postpilot.design.carousel import CarouselSlide, render_carousel
slides = [
    CarouselSlide(title="Empty hall, 9 am", background_image="frames/hall_empty.jpg"),
    CarouselSlide(title="Segments arrive pre-wired", body="Every loom labelled by segment and colour."),
    CarouselSlide(title="Ring assembled by 2 pm", background_image="frames/ring_frame.jpg"),
    CarouselSlide(title="Motion test, 6 pm", body="One person owns the test sheet."),
    CarouselSlide(title="Doors open, day 2", background_image="frames/visitors.jpg"),
    CarouselSlide(title="36 hours, start to show", body="Full build log on our YouTube."),
]
render_carousel(slides, "out/carousel_ig", platform="instagram", handle="@brand")   # slide_01.png ...
render_carousel(slides, "out/deck.pdf", platform="linkedin", handle="@brand")       # one PDF
EOF
```

   The renderer applies the brand colours and fonts, numbers the slides, and lints each one (placeholder text, contrast, size). Instagram needs JPEG: convert the PNGs (`Image.open(p).convert("RGB").save(p.with_suffix(".jpg"), quality=92)`).
6. **Text over photos**: the renderer puts a dark scrim under text on photo backgrounds; check contrast still reads 4.5:1 or better for body text (`postpilot.design.brand.contrast_ratio`).
7. **Phone check**: view each slide at 360 px wide. Body text should still be readable; if not, cut words, do not shrink type.
8. **Alt text** for every slide: what is shown, in one or two plain sentences, written by `copy-chief`.
9. **Rights**: every photo has a ledger id (`postpilot.rights.ledger.record(...)`).
10. **Hallmark tells**: no small label above every heading, no tracked all-caps labels used as decoration, no single coloured word as the only idea of a headline ([Nutlope/hallmark](https://github.com/Nutlope/hallmark)).

## Output format

```markdown
# Carousel 0114-b (LinkedIn document + Instagram)
| # | title | body | image | alt text | rights |
| 1 | Empty hall, 9 am | | hall_empty.jpg | Empty expo hall with a bare concrete floor and rigging points overhead. | r-3c1d9a20 |
| 2 | Segments arrive pre-wired | Every loom labelled by segment and colour. | | Text slide. | n/a |
...
Files: out/deck.pdf (6 pages), out/carousel_ig/slide_01.jpg ... slide_06.jpg
```

## Worked example

A 12-slide draft about "everything we learned at the expo" was cut to 7: slides 4, 5 and 6 repeated one point (planning), and slides 10 to 12 were a sales pitch. The new slide 1 read "Most expo builds fail at load-in, not on show day" (a problem-aware hook for producers), and the last slide gave one takeaway instead of a list of services.

## Checks

- [ ] Slide 1 works alone as a post.
- [ ] One idea per slide; 2 to 10 slides for Instagram (the engine refuses more: the Graph API publishes at most 10); LinkedIn PDF up to 300 pages, ideally under 15.
- [ ] Exact sizes: 1080x1350 per slide or page.
- [ ] Instagram files are JPEG.
- [ ] Contrast 4.5:1 for body text, 3:1 for large display text.
- [ ] Readable at 360 px wide.
- [ ] Alt text for every slide.
- [ ] Every photo has a rights record; no other brands' logos without written permission.
- [ ] No bait on the last slide.

## Sources

- `docs/research.md` sections 2.2 (Instagram API facts), 2.4 (LinkedIn), 4.1 (design tools and Hallmark).
- WCAG 2.1 contrast minimum (AA): [W3C](https://www.w3.org/WAI/WCAG21/Understanding/contrast-minimum.html).
