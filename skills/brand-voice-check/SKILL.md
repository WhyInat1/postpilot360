---
name: brand-voice-check
description: Check copy against the brand kit - voice rules, banned words, full brand name, competitor list, confidential-detail filter (makes, models, suppliers, prices) and AI tells - and return a pass or a specific fix list. Use on every caption, title, description, script, on-screen text and reply before QA sign-off.
---

# Brand voice check

Copy must read as written by the brand's own people, say the brand name correctly every time, and never leak what the brand keeps private. This check runs after writing and before QA; the QA editor runs it again as part of the final read.

## When to use

Every text field of every item, and every reply draft.

## Inputs

- The draft text per platform.
- `~/.postpilot/brand/voice.md` (tone, do and don't, example lines).
- `~/.postpilot/brand/banned.txt` (brand-specific banned words, on top of the cleaner's list).
- `~/.postpilot/brand/competitors.txt` (handles and names; kept local, never committed to a public repo).
- `~/.postpilot/brand/confidential.txt` (makes, models, supplier names, price terms unless marked public).
- Brand name exactly as written in the `[brand_kit]` table of `~/.postpilot/config.toml` (`name`). The same table's `banned_words`, `competitors` and `confidential_terms` drive `qa_check`; if a list there is shorter than the `.txt` file, update the config before relying on the automated check.

## Steps

1. **Run the engine checks**:

```bash
python - <<'EOF'
from postpilot.content.cleaner import find_ai_tells
from postpilot.models import PostDraft
from postpilot.qa.checklist import qa_check
text = open("caption_linkedin.txt").read()
print("AI tells:", find_ai_tells(text))
print(qa_check(PostDraft(platform="linkedin", text=text)).to_text())   # brand_voice, links, limits...
EOF
```

2. **Brand name**: every mention spelled exactly as in the brand kit, never shortened or abbreviated, correct spacing and capitals. Count mentions and list each.
3. **Banned words**: the cleaner's list (delve, tapestry, elevate, unlock, seamless, game-changer, leverage, cutting-edge, "in today's fast-paced world", "It's not just X, it's Y" and more) plus `banned.txt`. Any hit is a fix.
4. **Competitors**: grep every field, tag and on-screen text for each line in `competitors.txt` (case-insensitive, with and without @). Any hit is a veto unless the human signed off.
5. **Confidential details**: grep for each term in `confidential.txt`. Also look for patterns the list may miss: part numbers, model codes, "powered by <supplier>", currency amounts, "per day" rates. Generic descriptions ("motorised winches", "a show controller") are fine.
6. **Voice read**: read it aloud against `voice.md`. Common misses:
   - Generic openers ("Exciting news!", "We are thrilled to announce").
   - Rule-of-three padding ("innovative, immersive and impactful").
   - Empty superlatives ("world-class", "best-in-class", "unparalleled").
   - More than one em dash per 100 words.
   - Emoji used as bullets or decoration on B2B platforms.
   - Hype with no detail. Replace with a specific: a number from the ledger, a place, a timeline.
7. **Audience fit**: B2B buyers on LinkedIn want process and proof; Instagram viewers want the moment; replies match the commenter's language and register.
8. **Write the fix list**: quote the exact phrase, say why, offer a replacement. The maker applies fixes; the checker does not rewrite silently.

## Output format

```json
{"check": "brand_voice", "item": "0114-a", "platform": "linkedin",
 "brand_name": {"mentions": 3, "all_correct": false, "issues": ["line 4: short form of the brand name; write it in full"]},
 "ai_tells": ["game-changer"],
 "banned_brand_words": [],
 "competitors": [],
 "confidential": ["line 6: names the winch supplier; replace with 'motorised winches'"],
 "voice_notes": ["Opening 'Exciting news!' is generic; open on the 36-hour load-in (C-0017)"],
 "result": "fix"}
```

## Worked example

Draft: "Exciting news! Our team has delivered a game-changing kinetic experience powered by <supplier> motors - truly world-class, innovative and immersive."
Fix list:
1. "Exciting news!": generic opener. Open on the concrete thing: "A 4 m kinetic ring, built in 36 hours."
2. "game-changing": banned. Delete.
3. "powered by <supplier> motors": confidential supplier. Replace with "motorised".
4. "world-class, innovative and immersive": padding. Replace with one specific detail: "Visitors stopped walking when it started to move."
5. Em dash count fine; brand name not present: add once in full if the platform needs it.

## Checks

- [ ] `find_ai_tells` empty; `qa_check` brand_voice passes.
- [ ] Brand name correct in every mention.
- [ ] Zero competitor hits (or human sign-off logged).
- [ ] Zero confidential terms, part numbers or prices.
- [ ] Voice read done; notes written for anything over 300 characters.
- [ ] Fix list quotes exact phrases with replacements.

## Sources

- `docs/crew-spec.md` ground rules 6 and 7; `docs/research.md` section 3.4 (platform copy rules).
- LinkedIn on recycled and click-driven posts: [LinkedIn, March 2026](https://news.linkedin.com/2026/ImprovingTheFeed).
