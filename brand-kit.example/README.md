# Brand kit (example)

The 360 Crew reads these files before it writes, designs or checks anything. Copy them into your own PostPilot home and fill them in:

- `brand.toml` holds a `[brand_kit]` table. Copy the file to `~/.postpilot/brand.toml`, paste the table into `~/.postpilot/config.toml`, or both: `brand.toml` is read first and every key set in the `config.toml` table overrides it. Designs use the merged kit; `qa_check`'s banned-word, competitor and confidential-term rules read the `config.toml` table only.
- Every other file goes to `~/.postpilot/brand/`.

`/postpilot360:pp-setup` does the copy and walks you through each file.

Keep `competitors.txt`, `confidential.txt`, `permissions.yaml`, `sales.yaml` and `partners.yaml` private. Do not commit your filled-in copies to a public repository.

| File | Used by | What goes in it |
|---|---|---|
| `brand.toml` (`[brand_kit]` for config.toml) | design engine, `qa_check`, visual-designer | Name, handle, colours, two typefaces, logo, banned words, competitors, confidential terms |
| `voice.md` | copy-chief, brand-voice-check, every writer | How the brand sounds, with good and bad examples |
| `banned.txt` | brand-voice-check, qa-editor | Brand-specific words never to use (on top of the engine's AI-tell list) |
| `competitors.txt` | linkedin-x-lead, brand-guardian, listening | Handles and names the brand never engages with |
| `confidential.txt` | brand-guardian, qa-editor | Makes, models, supplier names, price terms kept private |
| `claims.yaml` | copy-chief, fact-check, qa-editor | Every number, award and client name cleared for public use |
| `pronunciation.toml` | voice-producer, captions, localization | How names are spoken and spelled |
| `permissions.yaml` | producer, brand-guardian, event coverage | Which client projects may be shown, and when |
| `pillars.yaml` | content-strategist | Content pillars and target mix |
| `keywords.yaml` | search-seo-specialist | Search terms by pillar and intent |
| `listening.yaml` | social-listening-analyst | Terms to watch |
| `glossary.yaml` | localization-editor | Terms never translated, approved translations |
| `events.yaml` | trend analyst, content-strategist, event coverage | Dated moments for the calendar |
| `faq.md` | community-manager | Approved answers to common questions |
| `sales.yaml` | lead-handoff | Sales owners by region, CRM note template |
| `partners.yaml` | partnerships-manager | Collaborations, labels, usage rights |
