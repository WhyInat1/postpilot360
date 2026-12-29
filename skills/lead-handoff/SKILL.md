---
name: lead-handoff
description: Route sales leads found in comments, mentions, messages the human shares and event coverage into a clean CRM-ready lead note for the sales contact - qualification, context, suggested reply draft and follow-up owner - with no automated DMs, no scraping of personal data, and a public reply only after human approval.
---

# Lead hand-off

A comment asking "can you build this for our event?" is a sales lead sitting in public. Most brands lose it because nobody passes it on. This skill makes sure every buying signal becomes a note the sales team can act on the same day, without automated messaging.

## When to use

Every community sweep and listening scan; after events; whenever the human pastes a DM or email that came from social.

## Inputs

- Comments (`comments_fetch`), mentions (listening), DMs or messages the human pastes.
- Sales contact and CRM fields from the brand kit (`~/.postpilot/brand/sales.yaml`: owner names, regions, CRM note template).

## Steps

1. **Spot buying signals**: asks about price, availability, dates, cities, rental or touring, "for our event/launch/store", agency or brand job titles, requests for a deck or a call.
2. **Qualify lightly from public information only**:

| Field | Source |
|---|---|
| Who | public handle, display name, public bio (company, role if stated) |
| What | their words, quoted briefly |
| Where and when | city, event, dates if they said them |
| Fit | matches services and regions in `sales.yaml`? |
| Priority | high: dated event or named brand; medium: general interest; low: students, fans |

   Do not look up private details, phone numbers or personal emails; do not enrich with data brokers.
3. **Draft the public reply** (skill `community-reply`): answer the question briefly and give a clear next step that the person controls ("Write to us through the link in our profile"). Queue it with `comment_reply_draft(...)` as `pending`; a named human approves it.
4. **Write the lead note** for the CRM. The human (or sales owner) pastes it into the CRM; PostPilot does not connect to CRMs in v1.
5. **DMs**: never send a DM automatically. If the human wants to message the lead, give them a draft; they send it from the brand account.
6. **Follow-up**: record owner and due date; at the next sweep, check whether the lead replied publicly and update the note.
7. **Privacy**: store only what the person posted publicly plus the link; delete on request (DPDP Rules 2025).
8. **Feed back**: monthly, count leads by platform, post and pillar for `analytics-lead`; posts that generate leads are content to repeat.

## Output format (lead note)

```markdown
# Lead L-2027-01-19-02 (priority: high)
Source: Instagram comment on Reel #41 (load-in timelapse), 2027-01-19 11:20 IST
Link: https://www.instagram.com/p/<post>/c/<comment>
Who: @gulf_events_agency (public bio: "Experiential agency, Dubai")
Said: "Can this be done for a 3 day show in Dubai in March?"
Fit: yes (Gulf region, touring installation)
Public reply: queued #62 (pending approval): "Yes, it travels in road cases and we have built in the Gulf before. Write to us through the link in our profile with your dates."
Suggested owner: <sales owner for Gulf from sales.yaml>
Next step: owner to reach out by email once they write in; no DM sent
Due: 2027-01-20
```

## Worked example

Three comments in one sweep: "Price?" (no context), "We need something like this for a car launch in Pune next month" (agency handle), and "Amazing, I want this in my room" (fan). Results: the Pune comment is a high-priority lead with a note and a queued reply; "Price?" gets a reply inviting them to write in, logged as medium; the fan gets a short thank-you, not a lead.

## Common mistakes

- Replying "DM us" to every question: answer the question in public first, then give a next step the person controls.
- Sending a DM because the lead "looks hot": never automated, and a human decides whether to message at all.
- Putting a price in a public reply: pricing goes to the sales owner.
- Logging a lead without the link: sales cannot see the context, and the lead goes cold.

## Checks

- [ ] Every buying signal from the sweep has a lead note or a reason it was not a lead.
- [ ] Lead notes use public information only, with the link.
- [ ] Public replies are `pending` in the queue until a named human approves.
- [ ] No automated DMs; DM drafts only for the human to send.
- [ ] No prices or confidential details in public replies.
- [ ] Owner and due date set; personal data kept local and deletable.

## Sources

- `docs/research.md` sections 1.1 (response expectations), 5.1 (no automated DMs or replies), 5.5 (DPDP).
- X automation rules on automated replies and DMs: [help.x.com](https://help.x.com/en/rules-and-policies/x-automation).
