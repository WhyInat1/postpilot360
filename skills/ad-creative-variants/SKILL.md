---
name: ad-creative-variants
description: Build a paid-social plan and 3 to 5 ad creative variants per ad set from proven organic posts - objective, audience, budget placeholder, one-variable-per-variant changes (hook, first frame, format, copy), UTM links, disclosure and stop rules - for a human to approve and launch. No spend, no campaign launch, no ad-account access.
---

# Ad creative variants

Paid amplification works best on creative that already earned attention organically, and it is only readable when variants differ in one thing at a time. The crew writes the plan and makes the creatives; the human launches and pays inside the platform's ad manager.

## When to use

When a post beats the account's own 90-day median on its primary metric and the human wants more reach, for an event push, or for a recruitment or launch campaign.

## Inputs

- Candidate organic posts with numbers (from `analytics-lead`).
- Objective and budget ceiling from the human (placeholders until then).
- Brand kit, claims ledger, landing page URL.

## Steps

1. **Pick the source creative**: the post with the strongest primary metric for the objective (average watch time for awareness video, link clicks for traffic, comments or saves for consideration). Note the evidence and sample.
2. **Define the objective**: one per campaign (awareness, video views, traffic, leads). The metric follows the objective.
3. **Define audiences** in plain words: roles and interests (event producers, experiential managers, brand marketing), cities (Mumbai, Delhi NCR, Bengaluru), Gulf countries if relevant, and an exclusion of current followers for prospecting. Never sensitive categories (religion, caste, health, politics, sexuality).
4. **Plan variants**, 3 to 5 per ad set, each changing one element:

| Variant | Changes | Keeps |
|---|---|---|
| A (control) | organic winner as posted, re-exported to ad specs | - |
| B | hook text and first frame (result-first vs before/after) | body, music, CTA |
| C | format (Reel vs carousel of the same story) | hook, CTA |
| D | primary text (insight line vs proof line) | creative |
| E | CTA button and destination (profile vs landing page) | creative, text |

5. **Make the creatives** through the crew: `video-editor` for cuts (`vfx_apply`, `video_variants`), `visual-designer` for stills and carousels (`design_render`), `copy-chief` for text. Ad specs: 9:16 for Reels and Stories placements, 4:5 or 1:1 for feed, captions burned in, brand visible in the first 3 seconds without a logo slate.
6. **Music**: only tracks whose licence names paid advertising; organic-only libraries are not enough.
7. **UTM links** for every destination: `utm_source`, `utm_medium=paid_social`, `utm_campaign`, `utm_content=<variant>`.
8. **Disclosure**: creator content in ads needs the partner's consent, usage rights in the ledger, and the paid partnership tag; client-paid content uses the ASCI "Ad" label; realistic AI imagery follows the platform's AI disclosure.
9. **Rules**: daily cap, frequency guard (for example 3 per person per week), stop rule (pause a variant at 2x the best variant's cost per result after 2 days), end date.
10. **Write the plan** with `ads_plan_draft` (MCP) or `postpilot ads-plan` if your engine has them; otherwise use the format below. Run `qa_check(platform, text)` on every ad text.
11. **Hand to the human** with the exact in-app steps. After launch, the human shares results; `analytics-lead` writes the readout.

## Output format

```markdown
# Paid plan P-2027-02 (DRAFT, nothing launched, no spend)
Objective: video views (ThruPlay) among agency producers
Source creative: Reel 0114-a, avg watch time 9.4 s vs median 4.5 s (n=1 post, 7 days)
Audience A: event producer / experiential manager roles, Mumbai, Delhi NCR, Bengaluru, exclude followers
Audience B: same roles, UAE and Saudi Arabia
Budget: <human sets total and daily cap>, 10 days, split A 60 / B 40
| variant | change | file | primary text | UTM content |
| A | control | ads/a_reel_9x16.mp4 | "4 m of steel, built in 36 hours." | a_control |
| B | hook: before/after | ads/b_reel_9x16.mp4 | same | b_beforeafter |
| C | format: carousel | ads/c_carousel/ | same | c_carousel |
Music: licensed for ads, rights r-77c0a1d2
Frequency: 3 per week; Stop: 2x best cost per ThruPlay after 2 days; End: day 10
Disclosure: none (own content); ai_usage none
Human steps: Ads Manager > new campaign (Video views) > two ad sets > upload A, B, C > paste UTM URLs > set caps > launch
```

## Worked example

The organic Reel "4 m of steel. Breathing." held viewers 2.1 times longer than the account's Reel median. Plan: control (as posted), variant B with a before/after first frame, variant C as a 6-slide carousel of the same story. Each ad set targets event and experiential roles in three Indian metros, with a separate Gulf ad set. The plan leaves budget fields as placeholders, adds UTMs per variant, sets a 2-day stop rule, and lists the Ads Manager steps. The human sets the budget, launches, and shares results after 10 days; `analytics-lead` writes the readout and `growth-lead` records the winner as a learning.

## Checks

- [ ] Source creative chosen on evidence, with sample size.
- [ ] One objective; metric matches it.
- [ ] 3 to 5 variants, each changing one named element.
- [ ] No sensitive-category targeting; no scraped or uploaded personal lists without consent.
- [ ] Every URL has UTMs; every text passes `qa_check`.
- [ ] Music licence covers ads; partner content has consent and usage rights.
- [ ] Budget left as placeholders for the human; no launch, no spend by any agent.

## Sources

- `docs/crew-spec.md` section 4.18 (growth lead: paid only as a recommendation).
- `docs/research.md` sections 4.7 (music), 5.6 (ASCI), 5.3 (AI disclosure).
- Meta's main music catalogue is not for commercial use; business accounts need cleared sources ([Epidemic Sound guide](https://www.epidemicsound.com/blog/brands-using-music-on-social-media/)).
