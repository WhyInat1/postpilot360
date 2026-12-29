---
name: linkedin-post
description: Write a LinkedIn post for a company page or a named person's profile - hook and payoff in the first two lines, one concrete proof from the claims ledger, format choice (document carousel, native video or text), no engagement bait, 0 to 3 hashtags. Also covers the matching X post with the link in a reply.
---

# LinkedIn post (and its X twin)

LinkedIn's feed now reads profile and engagement signals with large sequence models and rewards "genuine insight, actionable ideas, and thoughtful perspectives", while reducing recycled, click-driven posts, bait such as "comment to agree", and videos that do not match the post text ([LinkedIn, 12 March 2026](https://news.linkedin.com/2026/ImprovingTheFeed)). LinkedIn also scores posts down by the predicted chance a member skips them ([LinkedIn Engineering](https://engineering.linkedin.com/blog/2020/understanding-feed-dwell-time)). Write for the buyer who stops scrolling because the first two lines are useful.

## When to use

Every LinkedIn slot in the calendar (target three a week: one document carousel, one native video, one text insight), drafts for named people, and the daily X post.

## Inputs

- Brief, claims ledger, brand voice, competitor list.
- Assets: video, carousel pages or a single image.
- Past LinkedIn results from `analytics-lead`.

## Steps

1. **Pick the format** from the story:

| Story | Format | Why |
|---|---|---|
| A process with steps | Document (PDF) carousel | Buffer's own data shows PDF carousels earning about 3x the engagement of video or images ([Buffer](https://buffer.com/resources/linkedin-algorithm/)); treat as directional |
| Something that moves | Native video | The first 3 s must show what the text promises |
| A lesson or opinion | Text, optional single image | Fastest to read; must carry one concrete detail |

2. **Write the first two lines** as hook plus payoff. LinkedIn News editor Laura Lorenzetti, quoted by Buffer: "Hook the people, tell them the payoff, and then get them into it." Line 1 is the hook (skill `hook-writing`); line 2 says what the reader gets. Both lines must make sense with nothing else visible.

3. **Add one concrete proof** from the ledger: a number, a place, a client-approved name, a timeline. Cite its ledger id in the copy pack, not in the post.

4. **Body**: short paragraphs, one idea each; a numbered list for steps. Plain words. No "In today's fast-paced world", no "Here's the thing", no "Let that sink in".

5. **Close with a real question or a clear next step.** A real question asks for experience ("What do you pre-build before a show?"). Bait asks for a reaction ("Agree?", "Comment YES", "Like if"). Engagement pods and automated comments are not allowed ([LinkedIn, 13 March 2026](https://news.linkedin.com/2026/authentic-content-and-conversations)).

6. **Hashtags**: 0 to 3, descriptive. Lorenzetti calls them "a nice to have, not a need to have".

7. **Links**: allowed in the post if the post carries value without them (Buffer, citing LinkedIn staff). Otherwise put the link in the first comment, posted by the human.

8. **Competitor check**: grep the text, tags and image text for every entry in `~/.postpilot/brand/competitors.txt`. Zero hits.

9. **Write the X twin**: one idea, 280 weighted characters or fewer (`postpilot.content.cleaner.x_length(text)`), readable without the link, at most 2 hashtags, link in a reply. X's head of product said link posts tend to get lower reach, and Elon Musk added that "Posting a link with almost no description will get weak distribution" ([Social Media Today](https://www.socialmediatoday.com/news/x-formerly-twitter-testing-links-in-app-link-post-penalties/803176/)). The API also charges $0.015 per post and $0.20 per post with a URL ([X API pricing](https://docs.x.com/x-api/getting-started/pricing)).

10. **Run the cleaner**: `find_ai_tells(text)` returns nothing.

## Output format

```json
{
  "linkedin": {
    "format": "document",
    "text": "We cut load-in for a 4 m kinetic ring from 3 days to 36 hours.\nThe change was not more crew. It was pre-wiring every segment in the workshop.\n\nThree things we now do before any expo build:\n1. Full dry-run assembly at the workshop, filmed.\n2. Cable looms labelled by segment and colour.\n3. One person owns the motion test sheet on site.\n\nWhat does your team pre-build before a show?",
    "hashtags": [],
    "document": "deck.pdf (6 pages, 1080x1350)",
    "first_comment_link": null,
    "claims": ["C-0017"]
  },
  "x": {
    "text": "We cut load-in for a 4 m kinetic ring from 3 days to 36 hours. The trick was not more crew: every segment was pre-wired in the workshop.",
    "reply_link": "https://www.linkedin.com/company/<page>/posts/...",
    "hashtags": []
  }
}
```

## Worked example: fixing a weak draft

Draft: "Excited to share our latest masterpiece at the national auto expo! Truly a game-changer for experiential marketing. Agree? #innovation #events #LED #kinetic #expo #marketing"

Problems: no hook or payoff; "masterpiece" and "game-changer" are empty; "Agree?" is bait; 6 hashtags; no proof.
Rewrite: "Visitors at an auto expo stopped walking when this ring started to move. Here is how we built it in 36 hours." Then the three-step list, the real question, no hashtags, ledger id C-0017.

## Checks

- [ ] Format chosen for the story.
- [ ] First two lines are hook and payoff and make sense alone.
- [ ] At least one concrete detail from the claims ledger.
- [ ] No bait phrases; the closing question asks for experience.
- [ ] 0 to 3 hashtags on LinkedIn; at most 2 on X.
- [ ] Video posts: the first 3 s show what the text says.
- [ ] Zero competitor mentions or tags.
- [ ] X post at most 280 weighted characters, stands without the link, not a duplicate.
- [ ] "AI-generated visual" in the text if `ai_usage` is `synthetic_realistic`.

## Sources

- `docs/research.md` sections 2.4 (LinkedIn), 2.5 (X), 3.4 (limits), 5.1 (automation rules).
- X automation rules (no duplicate posts, no automated trending-topic posts): [help.x.com](https://help.x.com/en/rules-and-policies/x-automation).
