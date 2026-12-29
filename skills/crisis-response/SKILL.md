---
name: crisis-response
description: Handle a social media crisis - detect the signals (negative comment spike, safety or legal claim, a post that offends, a factual error gone wide, a hacked or wrong account post), pause scheduled posts, draft a holding reply, get the human's decision, act through official tools only, and write a post-mortem. Use the moment any crisis signal appears.
---

# Crisis response

Most social crises get worse through speed without facts, or silence without care. The crew's job is to stop the bleeding (pause), get the facts to the human fast, and put out only what a named person approves.

## When to use

Any of these signals:

- Negative comments on one post at 3x or more its usual rate within a sweep, or the same complaint from several people.
- A safety claim (someone hurt, a structure unsafe), a legal threat, or a regulator mention.
- A post that offends a community, religion, region or group.
- A factual error in a post that is being shared.
- A post the human did not approve appearing on a brand account (possible compromise).
- A scheduled post that now looks insensitive because of a news event (tragedy, disaster, communal tension).

## Inputs

- The post, the comments, the time line of what happened.
- Queue state: `queue_list(status="approved")` and `queue_list(status="pending")`.
- Escalation contacts from the brand kit.

## Steps

1. **Detect and log** (community-manager): write `crisis_log.md` with time (IST), platform, post id, what was seen, links, counts.
2. **Pause** (publishing-manager), in this order:
   - Stop the scheduler so nothing goes out on a timer: `postpilot scheduler pause`. It stays paused until a person runs `postpilot scheduler resume`.
   - Hold each approved item that could still publish: `postpilot queue hold <id>`. A held item keeps its approval but cannot be published until a person runs `postpilot queue unhold <id>`.
   - If an item must never go out, the human rejects it: `postpilot queue reject <id>` (or `queue_reject` over MCP).
   - YouTube and Facebook items scheduled with `publishAt` sit on the platform's side and publish there even while PostPilot is paused. Unschedule them by hand: YouTube Studio > Content > the video > Visibility, or Meta Business Suite > Planner. List them for the human from the queue, with their scheduled times.
   - Do not publish anything from the queue during the pause.
3. **Tell the human within one sweep**, in plain words:

```text
CRISIS SIGNAL 17:05 IST: Instagram Reel #41 (load-in timelapse)
What: 23 comments in 2 h say a crew member is working at height without a harness (normal: about 2 comments a day).
Evidence: frame 00:07 shows a person on the truss; harness not visible.
Paused: 2 approved posts (#42, #44) held. Nothing new published.
Decision needed: (a) hide the post while we check, (b) keep it up and reply with facts, (c) delete it.
Draft holding reply below. Nothing is posted until you approve.
```

4. **Draft the holding reply** (community-manager with brand-guardian): acknowledge, state what is being done, give a time for the next update. No defence, no blame, no facts not yet confirmed, no legal admissions.

```text
Thank you for raising this. Safety on our builds matters to us. We are checking this footage with our production lead today and will update here by 8 pm.
```

5. **Get the facts** (head-of-social with the human): who, what, when, evidence (internal records, the crew lead). Brand-guardian summarises any legal angle for the human; the crew does not give legal opinions.
6. **The human decides** the action: reply, edit caption, hide, delete, or a statement. Deletions and hides happen through the platform's own tools by the human, or through the queue if the engine supports it; never by browser automation.
7. **Publish the approved response** through the queue (posts or replies) with a named approver.
8. **Resume** only on the human's word; re-check every held item against the new context before it goes out.
9. **Post-mortem within 3 working days** (head-of-social): timeline, root cause, what the checks missed, the rule that changes. Add a learning with evidence to `learnings.yaml` and a check to the relevant skill.

## What never to do in a crisis

- Never delete critical comments to hide them; hide only spam or abuse, with human approval.
- Never argue with commenters or reply in sarcasm.
- Never post statements, apologies or facts the human has not approved.
- Never use bots, extra accounts or paid engagement to drown out criticism.
- Never blame a client, supplier or crew member in public.
- Never resume the schedule automatically.

## Output format (`crisis_log.md`)

```markdown
# Crisis 2027-01-15-01
| time IST | event | who |
| 17:05 | Spike detected on Reel #41 (23 negative comments in 2 h) | community-manager |
| 17:12 | Queue paused; #42 and #44 held | publishing-manager |
| 17:15 | Human told; holding reply drafted | head-of-social |
| 17:40 | Human approved holding reply (queue #61, approved by <name>) | human |
| 19:30 | Facts: harness present, hidden by angle; crew lead photo confirms | head-of-social |
| 19:50 | Human approved fact reply + pinned comment | human |
| 20:10 | Schedule resumed by human | human |
Root cause: frame at 00:07 looked unsafe; QA checked copy and specs, not safety optics.
Rule added: qa-checklist step 4 "no shot that looks unsafe without context" (L-2027-01-15).
```

## Checks

- [ ] Signal logged with time, links and counts.
- [ ] Publishing paused within the same sweep.
- [ ] Human told with options and a draft; nothing posted without approval.
- [ ] Holding reply has no unconfirmed facts or blame.
- [ ] Resume only on the human's word.
- [ ] Post-mortem and learning written.

## Sources

- `docs/crew-spec.md` sections 2.2 (sweeps), 5 (escalation map), 10 (never-do list).
- Response-time expectations on social care: [Sprout Social](https://sproutsocial.com/insights/social-media-team/) (research §1.1).
- X automation rules and LinkedIn authenticity rules (no automated replies or engagement): [X](https://help.x.com/en/rules-and-policies/x-automation), [LinkedIn](https://news.linkedin.com/2026/authentic-content-and-conversations).
