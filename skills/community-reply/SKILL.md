---
name: community-reply
description: Triage comments and draft replies in the brand voice for human approval - classes (question, lead, praise, complaint, spam, abuse, crisis), reply patterns per class, language match, lead notes, escalation rules - using PostPilot's comment fetch, triage and reply queue. Replies are never posted automatically.
---

# Community reply

Replies build trust and turn questions into leads, but automated replies are where brands get restricted: LinkedIn hides comments made by scripts and tools ([LinkedIn, March 2026](https://news.linkedin.com/2026/authentic-content-and-conversations)), and X allows automated replies only to users who opted in, never from keyword searches ([X automation rules](https://help.x.com/en/rules-and-policies/x-automation)). Every reply here is a draft until a named human approves it.

## When to use

Comment sweeps at 11:00, 17:00 and 21:00 IST, and whenever a post gets an unusual number of comments.

## Inputs

- Comments: YouTube, Instagram, Facebook Page posts, LinkedIn company page posts and replies to X posts (last 7 days) through the engine (`comments_fetch`). LinkedIn personal profile comments are not available through the API: the human pastes them.
- Brand voice, FAQ (`~/.postpilot/brand/faq.md`), escalation contacts, competitor list, claims ledger.

## Steps

1. **Fetch**:

```bash
python - <<'EOF'
from postpilot.community.comments import fetch_comments, triage
for c in fetch_comments("youtube", max_results=50):
    print(triage(c), "|", c.author, "|", c.text[:100])
EOF
```

   Instagram needs the media id: `fetch_comments("instagram", post_id="<media id>")`.
2. **Triage** each comment. The engine gives a first sort (`spam`, `lead`, `complaint`, `question`, `praise`, `other`); you refine it and add `abuse` and `crisis`:

| Class | Signs | Action |
|---|---|---|
| Lead | asks about price, availability, hiring, "can you do this for our event" | Reply + lead note to the sales contact |
| Question | how, what, where | Specific answer; FAQ if it repeats |
| Praise | thanks, compliments | Short, specific thanks |
| Complaint | something went wrong | Acknowledge, take it to a private channel the human chooses, escalate |
| Spam | links, "DM for promo", bots | No reply; human may hide it |
| Abuse | slurs, threats, harassment | No reply; human may hide or report |
| Crisis | safety claim, legal threat, spike of negatives | Stop; skill `crisis-response` |

3. **Detect language** and reply in the same one (English, Hindi, Kannada, Hinglish). Keep brand names in official spelling.
4. **Draft**: `postpilot.community.comments.draft_reply(comment, brand_name=...)` gives a cleaned first draft. Rewrite it so it answers this comment specifically:
   - Name the detail they asked about.
   - One or two sentences; no hashtags; at most one emoji, only if the commenter used one.
   - Facts only from the ledger or FAQ; pricing goes to sales, never in public.
   - No "Thanks for your comment!" templates repeated across threads.
5. **Queue** replies on YouTube, Instagram, Facebook, LinkedIn company pages and X: `submit_reply(comment, text, submitted_by="community-manager")` (MCP `comment_reply_draft`) creates a `pending` reply item. LinkedIn replies post as the company page. Reply limits: LinkedIn 1,250 characters, X 280. For LinkedIn personal profiles, return a paste-ready table.
6. **Human approves** each reply (`/pp-review-queue`), and `publishing-manager` publishes approved replies with `queue_publish`.
7. **Log leads** with platform, handle, question and link; send recurring questions to `content-strategist`.

## Reply patterns

| Class | Pattern | Example |
|---|---|---|
| Lead | answer + specific next step | "It tours in 6 road cases and goes up in a day and a half (C-0019). Write to us through the link in our profile and we will send the spec sheet." |
| Question | direct answer + detail | "Each string is driven on its own axis, so they never cross. The full build is in the long video on our channel." |
| Praise | specific thanks | "Thank you. The crew spent two nights tuning that slow fall, so this one made their day." |
| Complaint | acknowledge + move to a private channel + owner | "Sorry this happened. Please write to us at the address in our profile so our production lead can look into it today." |

## Output format (`replies_pending.json`)

```json
[{"comment_id": "UgxA1...", "platform": "youtube", "post_id": "dQw...", "author_handle": "@agency_producer",
  "text": "Can this be done for a 3 day show in Dubai?", "language": "en", "class": "lead", "priority": "high",
  "draft_reply": "Yes, it travels in road cases and we have built in the Gulf before. Write to us through the link in our profile with your dates.", "claims_used": ["C-0019", "C-0024"],
  "queue_item": 57, "lead_note": "Gulf event, 3 days; send to sales contact", "escalation": null}]
```

## Checks

- [ ] Every comment classed; spam and abuse get no reply.
- [ ] Reply language matches the comment.
- [ ] Reply is specific to the comment; no duplicates across threads.
- [ ] No prices, confidential makes or models, or unverified claims.
- [ ] No tags or replies involving competitor accounts.
- [ ] Every reply is `pending` in the queue or handed over as a draft; nothing posted without approval.
- [ ] Commenter data stays in the local workspace and is deleted on request (DPDP Rules 2025, [research §5.5](../../docs/research.md)).

## Sources

- `docs/research.md` sections 1.1 (response-time expectations), 5.1 (automation rules), 5.5 (DPDP).
