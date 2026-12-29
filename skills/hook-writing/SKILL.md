---
name: hook-writing
description: Write 2 to 3 hooks for a post or video from a brief, matched to the audience's awareness level and true to the footage. Use for the first line of a caption, the first frame and on-screen text of a Reel or Short, a YouTube title angle, or the first two lines of a LinkedIn post.
---

# Hook writing

A hook is the first thing a viewer reads, hears or sees: the first frame, the on-screen text at 0.0 s, the first caption line, or the first two lines of a LinkedIn post. Its only job is to earn the next three seconds honestly. A hook the content does not pay off lowers average view duration and breaks YouTube's misleading-metadata rule, so truth comes before cleverness.

## When to use

- Every brief, before scripting or editing starts.
- When a post underperforms on early retention (3 s hold, skip rate) and the team wants a new opening for the next cut.
- When repurposing: every platform cut gets its own hook.

## Inputs

- `brief.yaml`: audience, awareness level, single message, claims used.
- The footage or design itself (contact sheet, frame grabs, or the edit).
- Claims ledger `~/.postpilot/brand/claims.yaml` for any number.
- `learnings.yaml` rules that apply to hooks.

## Steps

1. **Read the awareness level** from the brief and pick the hook family. Eugene Schwartz's five levels ([Personal MBA summary](https://personalmba.com/levels-of-awareness/)):

| Level | The viewer... | Hook family |
|---|---|---|
| Unaware | does not know the problem exists | Show the surprising result; no explanation |
| Problem aware | feels the pain | Name the pain in their words |
| Solution aware | knows solutions exist, not yours | Show how yours differs, with proof |
| Offer aware | knows you | Specific detail, new work, a number |
| Most aware | wants to buy | Direct next step, no tease |

2. **Write six candidates**, one per pattern below. The first eight are the studio patterns from `docs/research.md` section 3.2:

   1. Result first: open on the finished thing moving.
   2. Scale contrast: one frame that shows size (a person next to a 4 m ring).
   3. Impossible question: "How do 600 LED strings move without touching?", answered on screen.
   4. Before and after: empty hall, cut to finished stand.
   5. Number with stakes: build time, show days, load-in hours, only if the number is in the ledger.
   6. Behind the mechanism: close-up of motors and software, no vendor names.
   7. Reaction: a visitor's face in the first second, then the installation.
   8. Myth flip: "LED walls are flat. This one breathes."

3. **Drop any hook the footage cannot pay off.** Open the edit and find the exact frame that delivers each hook. No frame, no hook.

4. **Drop any hook that is bait.** Meta demotes posts that ask for votes, shares, tags, comments or likes ([Meta Transparency Center](https://transparency.meta.com/features/approach-to-ranking/content-distribution-guidelines/engagement-bait/)); LinkedIn reduces "comment to agree" posts ([LinkedIn, March 2026](https://news.linkedin.com/2026/ImprovingTheFeed)).

5. **Rank the rest by the 2-second read test.** Read each aloud. Keep the ones a stranger understands in under 2 seconds with the sound off. House rule: on-screen text 3 to 7 words; the caption's first line short enough to show in full before the "more" cut-off in the phone preview (check the preview, do not guess).

6. **Check emotion.** Berger and Milkman's study of about 7,000 New York Times articles found awe, anger and anxiety increase sharing and sadness reduces it ([paper](https://faculty.wharton.upenn.edu/wp-content/uploads/2011/11/Virality.pdf)). For a brand, lean on awe and practical value. Never anger.

7. **Keep 2 to 3**, each a different pattern. Tag each with its pattern so the analytics team can compare patterns later.

8. **Run the cleaner** on the survivors: `postpilot.content.cleaner.find_ai_tells(text)` must return an empty list.

## Output format

```json
{
  "item": "0114-a",
  "awareness": "solution_aware",
  "hooks": [
    {"text": "4 m of steel. Breathing.", "pattern": "result_first", "pays_off_at": "00:00.0", "where": "on-screen text + first frame"},
    {"text": "Empty hall at 9 am. This by 9 pm next day.", "pattern": "before_after", "pays_off_at": "00:01.2", "claims": ["C-0017"]},
    {"text": "How does a ring this big move this softly?", "pattern": "impossible_question", "pays_off_at": "00:06.5"}
  ],
  "dropped": [
    {"text": "You won't believe what happens next", "reason": "bait; no specific promise"},
    {"text": "Built in 24 hours", "reason": "not in claims ledger (ledger says 36)"}
  ]
}
```

## Worked example

Brief: LinkedIn native video for agency producers (solution aware). Footage: 45 s, first frame is the ring already in motion, 00:20 shows the crew pre-wiring in the workshop.

| Candidate | Pattern | Verdict |
|---|---|---|
| "Most kinetic installs fail at load-in, not on show day." | problem naming | Keep: true per our own post-mortems (C-0031), speaks to producers |
| "We cut load-in from 3 days to 36 hours." | number with stakes | Keep: C-0017, pays off at 00:20 |
| "This will change how you think about LED." | vague promise | Drop: generic, no proof |
| "Comment RING for the spec sheet." | bait | Drop: engagement bait |

Final two lines for LinkedIn: "We cut load-in for a 4 m kinetic ring from 3 days to 36 hours. The change was not more crew."

## Checks

- [ ] Each hook matches the awareness level in the brief.
- [ ] Each hook has a `pays_off_at` timecode or slide number.
- [ ] Every number maps to a ledger id.
- [ ] No bait, no fake urgency, no clickbait the content does not deliver.
- [ ] On-screen hooks are 3 to 7 words and sit inside the platform safe zone.
- [ ] `find_ai_tells` returns nothing; the hook reads like a person said it.
- [ ] The 2 to 3 kept hooks use different patterns.

## Sources

- `docs/research.md` sections 3.1 (frameworks), 3.2 (hook patterns), 3.3 (retention), 2.3 and 2.4 (bait rules).
- MrBeast production memo on packaging and early retention: [Simon Willison's notes](https://simonwillison.net/2024/Sep/15/how-to-succeed-in-mrbeast-production/).
- Instagram Reels guide on text-overlay hooks and the first second: [Social Media Today](https://www.socialmediatoday.com/news/instagram-shares-reels-creation-tips-in-new-guide/).
