---
name: accessibility-check
description: Make every post usable by more people - alt text for images and carousel slides, accurate captions and subtitles on video, colour contrast, readable text size at phone width, no information carried by colour alone, plain language, and careful use of flashing effects. Use on every item before QA sign-off.
---

# Accessibility check

Accessible posts reach more people: viewers watching on mute, screen-reader users, people with low vision or colour blindness, and readers in a second language. The checks are cheap; most come from WCAG 2.1 principles applied to social content.

## When to use

Every item, as part of QA (skill `qa-checklist`), and on every template change.

## Inputs

- All images, carousel slides, videos, SRT files and captions in the item.

## Steps

1. **Alt text** for every image and slide ([WCAG 1.1.1 Non-text content](https://www.w3.org/WAI/WCAG21/Understanding/non-text-content.html)):
   - Describe what matters in the image, in one or two plain sentences.
   - Include visible text if it carries meaning ("Slide 3: Ring assembled by 2 pm").
   - Do not start with "Image of"; do not stuff keywords; mention people's actions, not guesses about identity.
   - Instagram: "More options", then "Write alt text"; LinkedIn and X: alt text field on upload; YouTube: describe key visuals in the description where they carry meaning.
2. **Captions** on every video with speech ([WCAG 1.2.2 Captions, prerecorded](https://www.w3.org/WAI/WCAG21/Understanding/captions-prerecorded.html)):
   - Generate with `postpilot.media.captions.captions_for(video)`, then correct by ear: names, numbers, technical terms.
   - Burn in for vertical video; upload SRT files on YouTube (and regional SRTs from `localization-editor`).
   - Include meaningful sounds in brackets when they matter ("[motors hum]").
3. **Contrast**: 4.5:1 for normal text, 3:1 for large text ([WCAG 1.4.3](https://www.w3.org/WAI/WCAG21/Understanding/contrast-minimum.html)); check with `postpilot.design.brand.contrast_ratio(fg, bg)` against the colour actually under the text, including photos.
4. **Size at phone width**: view every image at 360 px wide; body text must be readable without zooming. Cut words before shrinking type.
5. **Colour is not the only signal** ([WCAG 1.4.1](https://www.w3.org/WAI/WCAG21/Understanding/use-of-color.html)): charts and before/after slides also use labels or shapes.
6. **Flashing**: no content that flashes more than three times in one second ([WCAG 2.3.1](https://www.w3.org/WAI/WCAG21/Understanding/three-flashes-or-below-threshold.html)). Glitch and strobe effects (`vfx_apply` `glitch`) stay short and below that rate; LED and strobe footage from events gets checked.
7. **Plain language**: short sentences; explain jargon once; avoid all-caps paragraphs (harder to read and read letter by letter by some screen readers).
8. **Hashtags**: CamelCase multi-word hashtags (#KineticInstallation) so screen readers can say them.
9. **Emoji**: at most a few, never as bullets in a list read aloud, never replacing words.
10. **Record** results in the QA report.

## Output format

```json
{"check": "accessibility", "item": "0114-b",
 "alt_text": {"slides": 6, "missing": 0, "sample": "Slide 1: Empty expo hall with a bare concrete floor and rigging points overhead."},
 "captions": {"speech": false, "srt": "n/a", "sound_tags": "n/a"},
 "contrast_min": 5.8,
 "phone_360px": "pass",
 "colour_only": "pass (before/after labelled)",
 "flashing": "pass (glitch 0.4 s, 2 flashes)",
 "hashtags_camelcase": "pass",
 "result": "pass"}
```

## Worked example

A carousel used red for "before" and green for "after" with no labels, white text on a bright sky photo (contrast 2.1:1) and alt text "image1.jpg". Fixes: add "Before" and "After" labels; move text onto the darker half of the photo with the renderer's scrim (contrast 6.2:1); write real alt text for each slide. Same design, readable by more people.

## Common mistakes

| Mistake | Why it fails | Fix |
|---|---|---|
| Alt text "image1.jpg" or blank | Screen readers read nothing useful | Describe the content in one or two sentences |
| Alt text repeats the caption | Adds nothing for screen-reader users | Describe what is seen, not what the caption says |
| Auto-captions left unchecked | Names and numbers come out wrong | Correct by ear before burn-in |
| White text on a bright photo | Contrast below 4.5:1 | Use the renderer's scrim or move text to a darker area |
| Strobe footage from an LED show cut fast | Can exceed three flashes per second | Slow the cut or use a still for that moment |
| Colour-coded chart with no labels | Colour-blind viewers lose the meaning | Add labels or patterns |

## Checks

- [ ] Alt text on every image and slide, written for a person.
- [ ] Captions on every video with speech, corrected by ear; SRT uploaded where supported.
- [ ] Contrast 4.5:1 body, 3:1 large.
- [ ] Readable at 360 px wide.
- [ ] No meaning carried by colour alone.
- [ ] No more than three flashes per second.
- [ ] CamelCase hashtags; emoji not used as words or bullets.

## Sources

- W3C WCAG 2.1 understanding documents linked above.
- `docs/research.md` sections 3.3 (captions always on for Reels) and 4.1 (Hallmark floor includes contrast).
