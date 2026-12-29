---
name: fact-check
description: Verify every fact, number, award, client name and quote before it appears in public content - trace it to a primary source, grade the source, record it in the claims ledger with URL and date, and refuse anything that cannot be traced. Use for trend facts, copy claims and QA.
---

# Fact-check

Public copy may only state what the brand can prove. The claims ledger (`~/.postpilot/brand/claims.yaml`) is the single list of what is cleared; copy cites ledger ids, and QA checks every number against it.

## When to use

- A number, date, ranking, award, client name or quote appears in a draft.
- A trend topic carries a factual claim ("record crowds", "biggest ever").
- A teammate says "I think we did it in 24 hours".

## Inputs

- The draft or trend row with the claim highlighted.
- Web search and fetch; the brand's own project records (job sheets, timelapse timestamps, invoices are evidence but stay private).

## Steps

1. **Extract claims.** List every checkable statement, one per line. Opinions ("we love this build") are not claims; "the ring weighs 800 kg" is.
2. **Find the primary source**:

| Claim type | Primary source |
|---|---|
| Platform rule or number | The platform's help centre, developer docs or newsroom |
| Government or legal | The notification or official press release |
| Event facts | The organiser's own site or press release |
| Industry statistic | The original study, not the blog quoting it |
| Our own work (time, size, count) | Internal record: job sheet, dated photos, timelapse timestamps |
| Client name or logo | Written permission from the client |
| Quote | The person, in writing, approving the exact words |

3. **Grade it**: `official` (platform, government, organiser), `first_party` (our own records), `research` (peer-reviewed or book), `third_party` (trade press, vendor study: directional only, say "according to ...").
4. **Match the wording exactly.** If the source says "about 7,000 articles", the copy says "about 7,000", not "over 7,000". Keep units and dates.
5. **Check freshness.** Platform rules change; record `checked_on` and re-check anything older than 90 days before reuse.
6. **Record** the claim in the ledger:

```yaml
- id: C-0017
  claim: "Load-in for the 4 m kinetic ring took 36 hours"
  source_type: first_party
  evidence: "job sheet JS-2026-118; timelapse first frame 2026-11-02 09:04, show-ready frame 2026-11-03 21:10"
  source_url: null            # internal; never published
  public: true                # cleared by the human for public use
  checked_on: 2027-01-08
  checked_by: trend-research-analyst
```

7. **Refuse what cannot be traced.** Mark it `public: false` with the reason, tell `copy-chief`, and suggest a provable alternative ("in under two days" if the evidence supports it).
8. **Client names**: only with a permission record; otherwise describe ("an auto brand", "a fintech client").

## Output format

```markdown
# Fact-check 0114-a
| # | claim in draft | verdict | ledger id | note |
| 1 | "built in 24 hours" | refused | - | job sheet shows 36 h; use C-0017 |
| 2 | "36 hours" | cleared | C-0017 | first_party |
| 3 | "India's biggest kinetic ring" | refused | - | no source for "biggest"; drop superlative |
| 4 | "Instagram limits captions to 5 hashtags" | cleared | C-0102 | official: Instagram's creators-account announcement on Threads (2025-12-18); attribute it |
```

## Worked example

Draft line: "Instagram now judges originality over a month, so reposting kills reach." Search finds PetaPixel's 30 April 2026 report of Instagram's update ([PetaPixel](https://petapixel.com/2026-04-30/new-instagram-policies-target-reposted-content/)): accounts whose posts are mostly other people's content "are no longer going to be recommendable", judged over roughly a month. Rewrite to match: "Instagram has said accounts that mostly repost others' content will no longer be recommended, judged over about a month of posts." Ledger grade: third_party (trade press reporting the platform), with the URL.

## Checks

- [ ] Every claim in the draft has a verdict.
- [ ] Every cleared claim has a ledger id, grade, source and `checked_on`.
- [ ] Wording matches the source; no added superlatives.
- [ ] Third-party numbers are attributed in the copy.
- [ ] Client names only with permission; quotes only with written approval.
- [ ] Internal evidence (job sheets, invoices, prices) never appears in public copy.

## Sources

- `docs/research.md` (source grades O, R, T, S and section 6) and `docs/crew-spec.md` ground rule 4.
