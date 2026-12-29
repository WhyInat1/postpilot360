---
name: photo-retouch
description: Prepare stills of installations, products, events and people for social - cull, correct exposure and colour, clean distractions, remove backgrounds for product cut-outs, crop to exact platform sizes, blur confidential details and faces without consent, keep provenance metadata, export correctly and write alt text - within honest documentary limits.
---

# Photo retouch

Good retouching makes a photo look like the moment did, not like something that never happened. The line matters more now: Instagram marks lightly edited camera photos as "Captured with a camera" using provenance metadata, and requires disclosure of realistic AI content that "could be mistaken for an authentic photo" from 2 December 2026 ([TechCrunch](https://techcrunch.com/2026/12/02/instagram-cracks-down-on-undisclosed-realistic-ai-generated-content/)).

## When to use

Every still that goes into a post, carousel, poster or thumbnail; event photo batches; product cut-outs.

## Inputs

- Raw photos or frame grabs inside an allowed media folder; brief; release forms; brand kit.

## Steps

1. **Cull**: pick the frames that tell the story; reject soft focus, blown highlights, closed eyes, awkward crops. Keep 1.5 to 2 times the number of slots so designers have a choice.
2. **Correct, globally first**: orientation (respect EXIF), exposure, white balance, contrast, saturation, straighten horizons and verticals (installations look wrong when tilted).
3. **Clean, locally**: dust, stray cable ties, tape marks, exit-sign glare, a coffee cup on the plinth. Allowed: removing temporary clutter that was not part of the work.
4. **Do not change what happened**: no adding or removing structures, people, crowds or screens on documentary images; no compositing a render into a real venue without labelling it (that becomes synthetic content, skill `disclosure-check`).
5. **Confidential and consent**: blur or remove supplier logos on parts, controller screens, price sheets, other brands' logos without permission, and faces of people who did not consent where they are prominent.
6. **Background removal** for product or object cut-outs: rembg (MIT) or the engine's `photo_retouch`. Only for objects the brand owns or has permission to show; check edges at 100%.
7. **Grade** to the campaign look; keep skin tones natural and brand colours accurate.
8. **Crop and export**:

| Use | Size | Format |
|---|---|---|
| Instagram feed / carousel | 1080x1350 | JPEG (API accepts JPEG only for images) |
| Stories | 1080x1920 | JPEG |
| LinkedIn link image / single | 1200x627 or 1080x1350 | JPEG or PNG |
| YouTube thumbnail base | 1280x720, under 2 MB | JPEG |
| X | 1600x900 | JPEG or PNG |

9. **Run the edit** with `photo_retouch(src_path, size=..., remove_background=..., alt_text=True, out_path=...)` (MCP) or `postpilot retouch`. Metadata is set with `strip`: `"gps"` (default) removes the location and keeps camera make, model, lens, exposure and capture time; `"all"` removes every EXIF field; `"none"` keeps everything (archive copies only). The manual path below is only needed for edits the engine does not make:

```bash
python - <<'EOF'
from PIL import Image, ImageEnhance, ImageOps
src = Image.open("raw/IMG_0412.jpg")
exif = src.info.get("exif", b"")
im = ImageOps.exif_transpose(src)
im = ImageEnhance.Brightness(im).enhance(1.05)
im = ImageEnhance.Color(im).enhance(1.04)
im = ImageOps.fit(im, (1080, 1350), method=Image.LANCZOS, centering=(0.5, 0.45))
im.convert("RGB").save("out/ring_ig.jpg", quality=92, exif=exif)    # keep camera metadata
EOF
```

10. **Metadata**: always remove GPS location (it can reveal a client site or a home). The engine's default `strip="gps"` keeps camera provenance. Neither the engine nor Pillow keeps C2PA manifests, so for documentary hero photos where Instagram's "Captured with a camera" label matters, use an editor that does and record which tool was used. Run `media_qa(path, platform)` on each export for size, aspect, contrast and duplicates. Never remove AI metadata from generated images.
11. **Alt text and rights**: write alt text (skill `accessibility-check`) and file each image in the ledger (`kind="image"`, `consent_doc` for people).
12. **Edit note**: list what was changed, so QA and brand-guardian can confirm it stayed documentary.

## Output format

```yaml
file: out/ring_ig.jpg
source: raw/IMG_0412.jpg
size: [1080, 1350]
edits: [exposure +0.3, white balance 5200K, straightened 1.2 deg, removed tape mark on plinth, blurred controller screen]
documentary: true
metadata: "GPS removed; camera EXIF kept (photo_retouch strip=gps); C2PA not preserved"
alt_text: "A 4 m ring of hanging LED strings in a slow wave above visitors at an expo stand."
rights_id: r-3c1d9a20
ai_usage: none
```

## Checks

- [ ] Global corrections natural; verticals straight.
- [ ] Only temporary clutter removed; nothing that changes what happened.
- [ ] Confidential details and non-consenting faces handled.
- [ ] Exact size and format for the platform.
- [ ] GPS removed; camera and C2PA handling noted in the edit note.
- [ ] Alt text written; ledger id filed; edit note complete.
- [ ] Any generative fill or AI expansion recorded in `ai_usage` and disclosed, or not used on documentary images.

## Sources

- `docs/research.md` sections 4.1 (Pillow, rembg), 5.3 (provenance and AI labels).
- Meta "AI info" labels rely on C2PA and IPTC metadata: [TechCrunch](https://techcrunch.com/2024/07/01/meta-changes-its-label-from-made-with-ai-to-ai-info-to-indicate-use-of-ai-in-photos).
