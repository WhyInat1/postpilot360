---
name: live-event-coverage
description: Plan and run social coverage for an expo, launch, activation or installation - permissions, coverage plan, shot list, crew roles, teaser calendar, live stories and Reels with human approval, same-day recap, BTS and the post-event case-study package. Built for experiential and event-tech brands.
---

# Live event coverage

Events are where an experiential brand makes its best content and loses most of it. A plan decides the shots before the day, so the crew is not choosing between building and filming at the worst moment. Freshness matters: Facebook surfaces more same-day Reels than before ([Meta, Jan 2026](https://about.fb.com/news/2026/01/2026-ai-drives-performance/)).

## When to use

Every event the brand builds for or attends: expos (a national auto expo, India Energy Week, Global Fintech Fest and similar), launches, activations, permanent installation openings.

## Inputs

- Event brief, venue map and rules, schedule, organiser media rules, client permission terms.
- Brand kit, crew list, equipment list.

## Steps

### T-14 to T-7: plan

1. **Permissions in writing**: client (can we show it, name them, when), venue and organiser (filming rules, drones, music), embargo times. Record in `~/.postpilot/brand/permissions.yaml`.
2. **Coverage plan**: goals (awareness, leads, recruitment), platforms, posts per phase, owner per post, approval contact on the day (named human with phone access).
3. **Shot list** (minimum): hero wide at best light, scale shot with a person, mechanism close-ups without supplier labels, visitor reactions with consent, locked-off build timelapse, crew BTS, venue context, 30 s clean ambience.
4. **Crew roles**: shooter (vertical first), second angle or timelapse, someone collecting consents, a poster on the phone who drafts and queues.
5. **Kit**: phone gimbal, wireless mics, spare batteries and storage, timelapse mount, consent forms (paper and QR).

### T-7 to T-1: tease

6. **Teasers**: build-in-progress clip (no reveal), countdown story, "see you at Hall X, Stand Y" poster (`design_render(kind="story", ..., out_path=...)`), LinkedIn post for buyers attending. Respect the client's embargo.

### Day 0: live

7. **Shoot to the list**; tick shots off; hero shot first when the light and crowd are right.
8. **Live posts**: stories and quick Reels drafted on site (`video_variants`, `video_draft(..., submit=true)`), checked with `qa_check`, approved by the named human, then posted. "Live" never skips approval.
9. **Consent**: anyone recognisable in a close-up signs or scans consent; children only with guardian consent; blur others.
10. **Music**: never use the venue's music in posts; replace with cleared tracks in the edit.

### Day 0 evening to Day +1: recap

11. **Recap within 24 h**: one Reel or Short (15 to 45 s), one LinkedIn post with a concrete detail, one carousel of stills (`photo-editor`).
12. **Numbers**: visitors, dwell time or footfall only from organiser or client sources, entered in the claims ledger before use.

### Day +2 to +14: depth

13. **BTS cut** (build, crew, problem solved), **case-study long-form** for YouTube (packaging skill), LinkedIn document on lessons, localized versions where useful.
14. **Footage log**: ingest to the allowed media folder, name `<date>_<event>_<shot>.<ext>`, back up, file rights and consents in the ledger.

## Output format (coverage plan)

```yaml
event: "Auto expo 2027, Hall 3 Stand 14"
dates: {build: [2027-01-14, 2027-01-15], show: [2027-01-17, 2027-01-22]}
permissions: {client: "show work, no client name until 17 Jan 10:00", venue: "no drones", organiser: "media pass for 2 crew"}
approver_on_day: "<named human>, phone"
phases:
  tease: [{post: "build in progress Reel", platform: instagram, date: 2027-01-14, owner: shortform-lead}]
  live: [{post: "doors open story", time: "2027-01-17 10:05"}, {post: "first reactions Reel", time: "2027-01-17 13:00"}]
  recap: [{post: "day 1 recap Reel", due: "2027-01-18 10:00"}, {post: "LinkedIn recap", due: "2027-01-18 16:00"}]
  depth: [{post: "case-study long-form", due: 2027-01-31}]
shot_list_done: false
consents_collected: 0
```

## Worked example

Day 1 of a six-day auto expo. The shooter gets the hero shot at 10:40, before crowds block the sightline. At 13:00 the poster drafts a 15 s reactions Reel from three consenting visitors, runs `qa_check`, and sends it to the named approver, who approves it at 13:20. The client's embargo on naming them lifts at 10:00 on day 2, so the day 1 recap says "an auto brand's stand" and the day 2 LinkedIn post names them. Visitor numbers wait for the organiser's press release before they appear anywhere.

## Checks

- [ ] Client, venue and organiser permissions in writing; embargo noted.
- [ ] Named approver available on the day.
- [ ] Shot list complete; hero shot captured.
- [ ] Every live post passed `qa_check` and was approved.
- [ ] Consent for recognisable people; no minors without guardian consent.
- [ ] Recap queued within 24 h.
- [ ] Numbers only from organiser or client sources in the ledger.
- [ ] No other exhibitors' or competitors' work featured.

## Sources

- `docs/research.md` sections 2.3 (freshness), 3.6 (India event calendar), 4.7 (music), 5.4 (client footage).
