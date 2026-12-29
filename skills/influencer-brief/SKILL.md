---
name: influencer-brief
description: Find, vet and brief creators and partners for collaborations - shortlist with evidence, red-flag checks, personalised outreach drafts (never auto-sent), a one-page collab brief with deliverables, usage rights and ASCI disclosure, and a tracker. Use for Collab posts, co-hosted videos, creator visits to installations and agency co-marketing.
---

# Influencer and collab brief

Collaborations reach new audiences only when the partner's audience is real and relevant and the disclosure is honest. ASCI treats money, free products, gifts, trips, barters and employment ties as material connections that must be labelled ([ASCI guidelines](https://www.ascionline.in/social/wp-content/uploads/2025/04/ASCI-Influencer-Guidelines.pdf)).

## When to use

Planning a creator visit to an installation, a co-hosted video, an Instagram Collab post with an agency or venue, or a launch with partners.

## Inputs

- Objective and audience from the brief; partner list; competitor list; budget or barter limits from the human.

## Steps

1. **Shortlist 5 to 10 candidates** from public profiles: content in the niche (design, tech, events, architecture, auto), audience in the target cities or Gulf, consistent quality, recent activity.
2. **Vet each one** and record evidence links:
   - Engagement that looks organic: comments that respond to the content, not generic emoji strings; no sudden follower jumps.
   - Brand safety: no hateful, communal or political content; no recent controversies.
   - Conflicts: current deals with brands on the competitor list.
   - Disclosure habits: do they already label paid posts properly?
3. **Rank** by fit, audience quality and production quality. Drop anyone with a red flag.
4. **Write outreach drafts**, one per person, personalised to a specific piece of their work. Plain, short, clear ask, no pressure. The human reviews and sends from the brand's own account or email. Address senior people respectfully by the norms the human prefers.

```text
Hi <name>, your <specific video> on <topic> showed <specific detail> better than most design channels.
We build kinetic installations and have a 4 m piece running at <venue> until <date>.
Would you like to film it with us before the public opens? Happy to share the build story and the crew for interviews.
<human's name>, <brand>
```

5. **Write the collab brief** (one page) once the partner agrees in principle:

```yaml
partner: "@creator_handle"
objective: "Show design-curious viewers in Bengaluru how the installation moves and why"
deliverables: [1 Reel 30-45 s as Collab post, 3 stories on the day]
dates: {shoot: 2027-02-03, post_window: "2027-02-05 to 2027-02-07"}
key_message: "A moving sculpture you can stand under"
must_include: ["brand tagged as collaborator", "venue name", "safety briefing respected"]
must_avoid: ["prices", "supplier or part names", "competitor mentions", "claims not in the claims ledger"]
material_connection: "travel and meals covered"      # or fee, barter, none
asci_label: "Collaboration"                           # upfront in caption + on screen per duration rule
usage_rights: "brand may repost on own channels for 12 months; no paid ads without new consent"
approval: "brand sees the cut 24 h before posting for factual checks only"
terms: "<fee or barter set by the human>"
```

6. **Disclosure rules** in the brief: label upfront, not in bio, at the end or among hashtags; video label at least 3 s for videos up to 15 s, one third of the length for 15 s to 2 min, the whole brand section for 2 min or longer; Instagram "Paid partnership" tag added in-app.
7. **Record usage rights** in the ledger (`postpilot.rights.ledger.record(..., expires=...)`) and the agreement in `~/.postpilot/brand/partners.yaml`.
8. **Check the partner's post** before or right after it goes live: label present, facts right. Ask for fixes politely through the human.
9. **Measure** with `growth-lead`: reach to non-followers, profile visits, follows from the collab.

## Output format (tracker row)

```yaml
- partner: "@creator_handle"
  status: briefed            # shortlisted | outreach_drafted | sent_by_human | agreed | briefed | live | measured
  vetting: "links: <3 public posts checked>; no conflicts; labels paid posts correctly"
  label: Collaboration
  rights_id: r-6f2a0c11
  live_url: null
```

## Checks

- [ ] Every candidate vetted with evidence links; red flags dropped.
- [ ] Outreach personalised, drafted only, sent by the human.
- [ ] Brief lists deliverables, dates, must-avoid, material connection, label, usage rights.
- [ ] ASCI label upfront and on screen for the required duration.
- [ ] Usage rights in the ledger with expiry.
- [ ] No partners tied to competitors; no engagement pods or follow-for-follow deals.

## Sources

- `docs/research.md` sections 5.1 (fake engagement) and 5.6 (ASCI).
- Instagram branded content tags cannot be set through the API: [Meta Content Publishing docs](https://developers.facebook.com/docs/instagram-platform/content-publishing/).
