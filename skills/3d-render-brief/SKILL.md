---
name: 3d-render-brief
description: Brief and produce a 3D render or VFX shot - scene, model, camera path, duration, resolution, materials, lighting, a 25% preview before the full render, and the "concept render" label rule for anything not yet built. Uses Blender headless (turntable or scripted scene) through the PostPilot VFX engine.
---

# 3D render brief

Renders explain what footage cannot: how a mechanism moves inside, how an installation will sit in a venue, how a product spins. They also invite the worst kind of mistake on social: a render mistaken for a real build. Every brief carries the label rule.

## When to use

- A concept that is not built yet (pitch, teaser, "what if").
- A mechanism explainer (cutaway, exploded view, slow motion of a part).
- Product spins and turntables for carousels and Reels.
- Shots that would be unsafe or impossible to film.

## Inputs

- Brief and the single message.
- CAD or mesh files from the brand (`.blend`, `.glb`, `.gltf`, `.obj`, `.fbx`, `.stl`, `.ply`).
- Reference footage of real motion (speeds, ranges) if the thing exists.
- Brand colours and the client-approved finish.

## Steps

1. **Write the brief** (format below). One shot per brief. State whether the subject exists: `built: true | false`.
2. **Pick the method**:

| Need | Method | Engine call |
|---|---|---|
| Object turntable | Blender turntable | `postpilot.vfx.blender.turntable(model, out_dir, frames, width, height, fps, engine, samples)` |
| Scripted scene (camera path, mechanism motion) | Blender with your script | `postpilot.vfx.blender.run_scene(out_dir, blend_file=..., script=..., script_args=[...], render_animation=True)` |
| Web turntable or isometric explainer | three.js page captured frame by frame | Playwright capture (`vfx-3d-artist` builds the page) |
| Punch-ins, ramps, glitch on real footage | FFmpeg VFX | `postpilot.vfx.effects.apply_effects(...)`, `speed_ramp(...)` |

   Blender is GPL. Its output is yours to use commercially, but any `bpy` script you publish must be GPL-compatible, so scripts live in `blender_scripts/` with a GPL-3.0 licence and the MIT engine only launches Blender as a separate process ([blender.org licence](https://www.blender.org/about/license/)).
3. **Camera**: one move per shot (orbit, push-in, crane, or locked off). Slow beats fast for mechanisms; 6 to 10 s per orbit for a turntable.
4. **Lighting**: three-point (key, fill, rim) is the engine's turntable default; match the venue's colour temperature for in-situ shots.
5. **Materials**: brand colours and real finishes. No invented logos on parts; generic motors and drives, never a supplier's branded part.
6. **Preview at 25%** resolution and low samples:

```bash
python - <<'EOF'
from postpilot.vfx.blender import turntable
turntable("models/ring_v3.glb", "out/0114-c/preview", frames=60, width=480, height=270, samples=16)
EOF
```

   Send the preview to `creative-director`. No full render without approval.
7. **Full render**: 1920x1080 or 1080x1920, 25 or 30 fps, samples 64 or more; `engine="CYCLES"` for glass and metal. Log render time against the day plan.
8. **Label**: if `built: false`, burn "Concept render" for the whole clip with `kinetic_text("Concept render", 0, duration, position="upper", size_ratio=0.035)`, and say so in the caption.
9. **ai_usage**: a pure Blender render of the brand's own CAD is `none` or `synthetic_unrealistic` depending on realism; any generative step (image-to-3D, AI textures, AI video) that produces realistic output is `synthetic_realistic` and triggers disclosure ([YouTube Help 14328491](https://support.google.com/youtube/answer/14328491?hl=en-IN); [research §5.3](../../docs/research.md)).
10. **Check motion**: no interpenetrating parts; speeds within the real mechanism's range; cables and supports present where the real build has them.

## Output format (`render_brief.yaml`)

```yaml
item: 0114-c
shot: "Ring segment cutaway, slow orbit"
built: true
model: models/ring_segment_v3.glb       # rights_id: r-44d0e1a9 (own CAD)
method: blender_turntable
camera: {move: orbit, seconds: 8, elevation_deg: 20, distance: 2.8}
resolution: {preview: [480, 270], final: [1920, 1080]}
fps: 30
engine: {preview: BLENDER_EEVEE_NEXT, final: CYCLES}
samples: {preview: 16, final: 96}
materials: ["brushed aluminium", "brand primary #111111 powder coat"]
label: none                             # "Concept render" when built is false
ai_usage: none
preview_approved_by: creative-director
render_minutes: 42
```

## Worked example

Pitch teaser for an installation that does not exist yet. Brief says `built: false`. The team renders the ring in a generic expo hall (no real venue branding), burns "Concept render" top-left for all 12 s, writes "Concept render of a design in development" as the first caption line, sets `ai_usage: synthetic_unrealistic` (stylised hall, no real people), and the YouTube upload keeps `contains_synthetic_media=false` because nothing realistic depicts a real place or event. Had the team composited the ring into real footage of a named venue, it would become realistic altered footage of a real place: `synthetic_realistic`, YouTube flag on, Meta AI label step listed.

## Checks

- [ ] `built` stated; "Concept render" on screen for the full clip when false.
- [ ] Preview approved before the full render.
- [ ] Final at least 1920x1080 (or vertical equivalent), 25 or 30 fps, no fireflies or flicker.
- [ ] Physically plausible motion; no parts passing through each other.
- [ ] No supplier logos, part numbers or confidential mechanisms visible.
- [ ] Model, textures and HDRIs have ledger ids; no non-commercial or territory-limited licences (for example Hunyuan3D-2).
- [ ] `ai_usage` set correctly.

## Sources

- `docs/research.md` sections 4.5 (3D tools and licences) and 5.3 (AI disclosure).
- Meta labelling of realistic AI content from 2 December 2026: [TechCrunch](https://techcrunch.com/2026/12/02/instagram-cracks-down-on-undisclosed-realistic-ai-generated-content/).
