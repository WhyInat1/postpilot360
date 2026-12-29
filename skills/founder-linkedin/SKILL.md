---
name: founder-linkedin
description: Ghostwrite LinkedIn posts and comments for a founder or leader in their own plain voice - voice profile, story bank, post structure, comment strategy and employee advocacy kits - with the person approving every word and posting from their own account. No invented stories, no automated comments, no pods.
---

# Founder and leader LinkedIn

Leaders' profiles often reach buyers that company pages do not, but only when the posts sound like the person and carry something useful. LinkedIn's 2026 feed rewards "genuine insight, actionable ideas, and thoughtful perspectives" and demotes bait ([LinkedIn](https://news.linkedin.com/2026/ImprovingTheFeed)); comments posted through tools or scripts may be hidden and accounts restricted ([LinkedIn](https://news.linkedin.com/2026/authentic-content-and-conversations)).

## When to use

Weekly leader posts, launch and event moments, hiring announcements, comment planning, employee advocacy for a campaign.

## Inputs

- Voice profile `~/.postpilot/brand/voices/<person>.md`.
- Story bank (voice memos, meeting notes the person shares, past talks), claims ledger, company calendar.

## Steps

1. **Build the voice profile** once from 10 or more of the person's own posts or messages:
   - Average sentence length; words they use; words they never use.
   - How they open (a story, a fact, a question) and close.
   - Topics they have opinions on; topics they avoid.
   - Register: formal, warm, direct; how they address seniors and peers.
2. **Pick one story** per post from the story bank: a moment, a mistake, a client lesson (cleared), a build detail, a hiring lesson. If there is no real story, there is no post.
3. **Structure**:
   - Line 1: the moment or the claim, in their words.
   - Line 2: why it matters to the reader (hook and payoff, as in skill `linkedin-post`).
   - Body: what happened, what they learned, 3 to 8 short lines.
   - Close: a real question or a plain statement; no "Agree?".
4. **Write in their voice**: reuse their phrases, keep their sentence length, no corporate filler. Read it aloud as them.
5. **Proof**: one concrete detail from the ledger or their own experience.
6. **Mark guesses**: highlight any line where you guessed their wording, so they can fix it.
7. **Comment strategy**: list 5 to 10 industry voices the person chose to engage with. Draft comment ideas that add a fact, an experience or a sharp question. The person writes or edits and posts by hand. Never generic praise.
8. **Employee advocacy kit** (optional for staff):
   - 3 optional post drafts in different voices, approved images, the key facts.
   - "Employee" label upfront when the post promotes the company (ASCI, [guidelines](https://www.ascionline.in/social/wp-content/uploads/2025/04/ASCI-Influencer-Guidelines.pdf)).
   - A note that sharing is voluntary, and that people should write in their own words.
9. **QA**: `qa_check(platform="linkedin", text=...)`, `find_ai_tells` empty, brand-guardian review for clients, competitors or sensitive topics.
10. **Approval and posting**: the person approves the exact text and posts it, or approves it in the queue if they connected their own LinkedIn app.

## Output format

```markdown
# Draft, <leader>, Thu 16:00 IST
Story: voice memo 2027-01-10, "night before the expo, motor tuning at 2 am"
Post:
At 2 am the night before the expo, the ring still moved like a machine, not a wave.
We had the speed right. We had the timing wrong.
...
What is the one thing your team always leaves for the last night?
Ledger: C-0017 | Hashtags: none | Guessed lines: 3 ("moved like a machine") - please reword if not yours
Comment ideas this week:
1. On <industry voice>'s post about expo budgets: share the load-in hours that the pre-wiring saved (C-0017)
```

## Worked example

A draft that began "Thrilled to share that our team delivered a world-class experience" was replaced with the founder's own memo line, "At 2 am the night before the expo, the ring still moved like a machine, not a wave." The founder changed one word and posted it. Same news, but now a story only they could tell.

## Common mistakes

- Writing a "thought leadership" post with no story: delete it and ask the person for a moment instead.
- Polishing the person's voice into corporate English: keep their phrases, even the slightly informal ones.
- Posting at the same time as the company page with the same content: the person adds their own angle and posts at a different slot.
- Asking employees to "like and comment" on the founder's post: that is pod behaviour; advocacy is optional sharing in people's own words.

## Checks

- [ ] Built on a real story from the person; nothing invented.
- [ ] Reads as the person on a read-aloud test; zero AI tells.
- [ ] One concrete detail; ledger ids noted.
- [ ] No bait; 0 to 3 hashtags.
- [ ] Comments are ideas for the person to post by hand; no tools, no pods.
- [ ] Employee posts labelled; advocacy voluntary.
- [ ] The person approved the exact text.

## Sources

- `docs/research.md` sections 2.4 (LinkedIn), 5.1 (pods and automated comments), 5.6 (ASCI employee label).
