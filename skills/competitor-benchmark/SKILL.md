---
name: competitor-benchmark
description: Benchmark the brand against competitors and reference accounts from public data only - posting cadence, formats, public engagement counts, themes, launches and gaps - to find formats worth learning from and white space to own, without copying content and without ever engaging competitor accounts.
---

# Competitor benchmark

A benchmark answers two questions: what formats work in our category, and where is no one doing good work? It is a source of formats and gaps, never of content to copy. Platforms reward originality; Instagram and Facebook demote reposted and lightly edited work ([PetaPixel](https://petapixel.com/2026-04-30/new-instagram-policies-target-reposted-content/); [Meta for Creators](https://creators.facebook.com/blog/combating-unoriginal-content)).

## When to use

Monthly (first working day) and before a strategy refresh or a big launch.

## Inputs

- `~/.postpilot/brand/competitors.txt` and a reference list of admired accounts outside the category (kept local).
- The brand's own numbers from `analytics-lead`.

## Steps

1. **Pick 3 to 5 competitors and 2 to 3 reference accounts** (great work in a nearby niche, for example architecture studios or product design channels).
2. **Collect public data only**, through official API endpoints the engine supports (`listening_scan` when available) or by reading public profile pages. Never log in as anyone else, never use scrapers or data brokers. Record date and URL for every number.
3. **For each account, last 30 days**:

| Field | How |
|---|---|
| Posts per week by platform | count public posts |
| Format mix | Reel, carousel, long-form, text, document |
| Public engagement | likes, comments, views shown publicly; note that hidden counts exist |
| Top 3 posts | by public engagement relative to their own typical post |
| Themes and hooks | what the top posts open with |
| Launches and events | new work, expos, hires |
| Language mix | English, Hindi, regional, Arabic |

4. **Compare with own numbers** as ratios to each account's own median, not raw totals; bigger accounts get bigger numbers by default.
5. **Extract formats, not content**: "Before/after timelapses in under 15 s perform well in this category" is a format insight. "Copy their Dubai mall video" is not allowed.
6. **Find white space**: topics buyers ask about that nobody answers well, languages nobody uses, platforms competitors neglect (for example LinkedIn documents or Hindi explainers).
7. **Propose 3 actions** to `content-strategist` and `creative-director`, each a test with a hypothesis.
8. **Write the report**; keep it internal.

## Output format

```markdown
# Competitor benchmark, Jan 2027 (public data, collected 2027-01-31)
| account | IG posts/wk | top format | median public views (Reels) | languages | notable |
| Competitor A | 4 | before/after Reels | <n> (source: profile, 2027-01-30) | EN | new Gulf office |
| Competitor B | 1 | event photos | <n> | EN | no video in 30 days |
| Reference: architecture studio | 3 | 20 s process Reels with VO | <n> | EN | strong captions |
| Us | 5 | kinetic reveal Reels | <n> | EN, HI | |
## Format insights
1. Process Reels with a single VO line outperform silent montages for reference accounts (3 of 3 top posts).
## White space
1. Nobody in the category posts LinkedIn documents explaining build logistics.
2. No Hindi explainers in the category.
## Proposed tests
1. Hindi explainer Short, 2 per month (hypothesis: higher engaged views in north India).
```

## Worked example

Benchmark of four competitors and two reference studios found that all four competitors post event photo dumps on Instagram, none post on LinkedIn more than once a month, and none publish in Hindi. The reference architecture studio's top three Reels all open on a finished space and then cut to the build. Actions proposed: (1) a monthly LinkedIn document on build logistics, (2) a Hindi explainer Short twice a month, (3) test "finished space first, then build" openings on two Reels. Each was registered as an experiment; nothing was copied from any account.

## Common mistakes

- Comparing raw totals between a 200k account and a 5k account; use ratios to each account's own median.
- Treating one viral post as a pattern; require the pattern in at least 3 of an account's top posts.
- Logging in with a personal account to see more; public pages only.

## Checks

- [ ] Public data only; every number has date and source URL.
- [ ] Comparisons as ratios to each account's own median.
- [ ] Insights are formats and gaps, not content to copy.
- [ ] No likes, follows, comments, replies or quotes on competitor accounts, from any account.
- [ ] Report kept internal; competitor list never committed to a public repo.

## Sources

- `docs/crew-spec.md` sections 4.3 (peer watching, public pages only) and 10 (never engage competitors).
- `docs/research.md` sections 2.6 (originality) and 5.1 (automation rules).
