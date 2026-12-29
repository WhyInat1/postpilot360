---
name: rights-clearance
description: Confirm that every asset in an item (footage, photos, music, sound effects, voices, fonts, meme templates, 3D models) has a licence that covers commercial use on each target platform, record it in the PostPilot rights ledger, and confirm client publication permission. Use before QA, before submitting to the queue, and in the monthly rights audit.
---

# Rights clearance

Every asset needs a licence that covers this brand, commercial use and each platform it will appear on. The queue refuses to publish a draft whose `rights_ids` point to records that are revoked, expired, non-commercial or limited to other platforms.

## When to use

- When any maker adds an asset to an item.
- Before QA and before `queue_submit`.
- First working day of each month (audit).

## Inputs

- `asset_manifest.json` for the item.
- Licence documents, stock receipts, model releases, client permission emails.
- `~/.postpilot/brand/permissions.yaml` (which client projects are cleared for publishing, and any conditions such as "no client name" or "after launch date").

## Steps

1. **List every asset** in the manifest, including the ones people forget: background music, sound effects, fonts in designs, stock textures and HDRIs in renders, meme templates, B-roll from a teammate's phone, the client's logo on a stand.
2. **Find the licence** for each and check it against this table:

| Asset | Cleared when | Not cleared |
|---|---|---|
| Own footage and photos | Shot by the team; model release for recognisable people; client permission for client installations | Footage the client marked confidential; agency NDA footage |
| Music | YouTube Audio Library (YouTube only, [help](https://support.google.com/youtube/answer/3376882?hl=en)); Meta Sound Collection (inside Meta apps); paid licence naming the platforms | Trending commercial tracks on a business account ([Epidemic Sound guide](https://www.epidemicsound.com/blog/brands-using-music-on-social-media/)); MusicGen output (CC-BY-NC weights) |
| Voices | Kokoro, Indic Parler-TTS, allowlisted Piper voices, ElevenLabs paid; owner's own cloned voice with consent | Piper non-commercial voices, XTTS-v2, F5-TTS, ElevenLabs free plan ([research §4.2](../../docs/research.md)) |
| Images | Own; licensed stock with licence ID; CC0 or public domain with URL | Search results; other brands' sites; "free" sites without a licence page |
| Meme templates | Own with release; bundled CC0; public domain | Film stills, celebrity photos, sports broadcast frames, famous meme photos |
| Fonts | Open licences (OFL) or a paid licence covering social use | Fonts copied from another machine |
| 3D models, textures | Own CAD; CC0; licensed with ID | Non-commercial or territory-limited licences |
| Other brands' logos | Written permission | Everything else |

3. **Record** each cleared asset in the ledger:

```bash
python - <<'EOF'
from datetime import date
from postpilot.rights.ledger import record
music = record("track_halo_loop.wav", "Meta Sound Collection", kind="music",
               platforms=["instagram", "facebook"], notes="cleared inside Meta apps only")
footage = record("A001_C014.mp4", "own footage; client permission", kind="footage",
                 consent_doc="permissions/2026-11-client-email.pdf", expires=date(2027, 11, 2))
print(music.id, footage.id)
EOF
```

   Put the returned ids in each draft's `rights_ids` and in the manifest.
4. **Check per platform**:

```bash
python - <<'EOF'
from postpilot.rights.ledger import check_rights
print(check_rights(["r-91ad33f0", "r-0b7e1d55"], "youtube"))   # [] means cleared
EOF
```

   Any message is a fail: replace the asset, narrow the platforms, or get the licence.
5. **Client permission**: confirm the project is in `permissions.yaml` with today inside its window and its conditions met (for example "no client name until 15 Jan").
6. **Monthly audit**: `RightsLedger().audit(within_days=30)` lists expired, expiring and revoked records. Pull scheduled items that depend on them and tell the human.

## Output format (rights section of `qa_report.json`)

```json
{"check": "rights", "item": "0114-a",
 "assets": [
   {"asset": "A001_C014.mp4", "rights_id": "r-3c1d9a20", "platforms": "all", "result": "pass"},
   {"asset": "track_halo_loop.wav", "rights_id": "r-91ad33f0", "platforms": ["instagram", "facebook"], "result": "pass for instagram; fail for youtube", "fix": "use YouTube Audio Library track r-0b7e1d55 on the Short"},
   {"asset": "stand_logo_frame_0412.jpg", "rights_id": null, "result": "fail", "fix": "client logo visible; permission record missing"}
 ],
 "client_permission": {"project": "auto-expo-ring", "status": "cleared", "conditions": "no client name"},
 "result": "veto"}
```

## Checks

- [ ] Every asset in the manifest has a ledger id.
- [ ] `check_rights(ids, platform)` is empty for every target platform.
- [ ] Commercial use allowed for every record.
- [ ] Model releases for recognisable people; consent for cloned voices.
- [ ] Client permission current and its conditions met.
- [ ] No other brand's logo without written permission.

## Sources

- `docs/research.md` sections 4.2 (voices), 4.6 (memes), 4.7 (music), 5.4 (copyright and client footage).
