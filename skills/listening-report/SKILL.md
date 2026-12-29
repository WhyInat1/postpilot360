---
name: listening-report
description: Run daily brand and keyword listening and write the weekly listening report - mentions, sentiment, themes, questions, opportunities and early crisis signals - from comments on own posts, official API sources and public web pages only, with links for every item.
---

# Listening report

Listening shortens the time from "people are saying X" to "we responded". Sprout's team research found only 10% of organisations can act on a social insight within hours; most take one to two weeks ([Sprout Social](https://sproutsocial.com/insights/social-media-team/)). The crew aims for same-day.

## When to use

Daily scan by 10:00 IST; weekly report on Friday with the 360 report; immediately when a spike appears.

## Inputs

- `~/.postpilot/brand/listening.yaml`: brand names and misspellings, product and installation names, campaign hashtags, leaders' names, industry terms, competitor names (for benchmarking only).
- Comments on own posts; public web results.

## Steps

1. **Collect**:
   - `listening_scan` (MCP) or `postpilot listen` when your engine has them.
   - Comments on own YouTube and Instagram posts: `comments_fetch(platform, post_id)`.
   - Public web: WebSearch for the brand and campaign terms in news, blogs, event sites and forums (last 7 days).
   - Pasted items from the human (LinkedIn mentions, Facebook page notifications, X mentions).
2. **Record each mention** with source, URL, date, short excerpt (under 200 characters), about (brand, product, competitor, industry), sentiment and topic tags. Keep only public handles and links; no personal profiles.
3. **Sentiment**: positive, neutral, negative, mixed. Read every negative and mixed item yourself; automated scores are a first sort.
4. **Themes**: group mentions into 3 to 6 themes (for example "safety questions", "how is it built", "where can I see it", "hiring").
5. **Signals**:

| Signal | Threshold | Action |
|---|---|---|
| Negative spike | 3x the usual daily negative count | `crisis-response`, tell `head-of-social` |
| Safety or legal claim | any | `crisis-response`, `brand-guardian` |
| Misinformation about the brand | any with reach | draft correction for human approval |
| Lead or buying intent | any | `lead-handoff` |
| Recurring question | 3 or more in a week | idea for `content-strategist`, FAQ update |

6. **Opportunities**: positive mentions worth a thank-you reply (drafted for approval), user posts worth asking permission to reshare (the human asks; never repost without consent), questions worth a post.
7. **Write the weekly report**.

## Output format (`reports/listening-week-NN.md`)

```markdown
# Listening, week 03 (13 to 19 Jan 2027)
Sources: own YouTube and Instagram comments (official APIs), web search, 4 items pasted from LinkedIn
Volume: 64 mentions (last week 41) | Positive 70% | Neutral 22% | Negative 8% (5 items, all read)
## Themes
1. "How is it built?" (19 mentions): strongest content idea; build video on the calendar
2. "Where can I see it?" (11): add venue and dates to the pinned comment (human approves)
3. Safety at height (3): context added; no spike
## Signals
- No crisis signals. One lead (Gulf agency) passed to sales via lead-handoff.
## Competitor moves (public data, see competitor-benchmark)
## Opportunities
1. Thank-you replies to 6 detailed positive comments (drafts queued)
2. Ask @<user> for permission to reshare their visitor video (human to ask)
3. Post: "How we keep crews safe at height" (practical value, answers theme 3)
```

## Worked example

A Tuesday scan shows 14 comments in two hours on a load-in Reel asking whether a crew member is safe at height (usual negative count: about 2 a day). That crosses the 3x threshold. The analyst logs the signal with links, alerts `community-manager` and `head-of-social`, and the team runs `crisis-response`: publishing pauses, a holding reply is drafted for approval, and the production lead confirms the harness was present but hidden by the camera angle. The Friday report records the spike, the response time and the new QA rule about safety optics.

## Checks

- [ ] Every mention has source, URL, date and sentiment; every negative read by a person.
- [ ] Signals checked against thresholds; escalations logged with time.
- [ ] Only public data through official APIs or public pages; no logged-in scraping.
- [ ] Excerpts short; no personal data beyond public handles; data stays local.
- [ ] No engagement with competitor accounts.
- [ ] Report ends with at most three opportunities, each with an owner.

## Sources

- `docs/research.md` sections 1.1 (insight-to-action time, response expectations), 5.5 (DPDP).
- `docs/crew-spec.md` section 5 (escalation map).
