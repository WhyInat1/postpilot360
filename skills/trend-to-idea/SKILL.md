---
name: trend-to-idea
description: Turn trending topics into scored content ideas for the brand - check niche relevance, score STEPPS (Berger), tag the awareness level (Schwartz), rate brand risk, and write three angles per idea with formats and effort. Use each morning after the trend scan and whenever someone asks "what should we post about X".
---

# Trend to idea

A trend is useful only if the brand has a true, specific angle on it. This skill filters the morning scan down to a few ideas worth briefing, and records why.

## When to use

After `trends_scan` each morning (08:00 to 09:15 IST), and when a topic comes up mid-day.

## Inputs

- `trend_digest.md` and JSON twin (topics, scores, sources, risk).
- Brand pillars, niche keywords, `learnings.yaml`.
- `trends_ideas(max_ideas=10, notes=..., niche_only=True)` output as a starting point; sort by its `relevance` (0 to 1) and read `niche_hits` to see which keywords matched.

## Steps

1. **Relevance gate.** For each trend, answer in one line: what does our brand know or show about this that others cannot? No answer, no idea. A festival is relevant to an experiential studio only if there is a real installation, build story or audience moment to show.
2. **Risk gate.** Rate risk low, medium or high. High (tragedy, accident, communal, religious or political flashpoint, legal case, another brand's crisis) is dropped and flagged to `brand-guardian`. Medium needs a tone check.
3. **Score STEPPS** (Jonah Berger, *Contagious*; [Wharton interview](https://knowledge.wharton.upenn.edu/article/contagious-jonah-berger-on-why-things-catch-on/)), 0 to 2 each, total out of 12:

| Letter | Question | 2 points when |
|---|---|---|
| Social currency | Does sharing it make the sharer look good or in the know? | Insider view few have seen |
| Triggers | Will everyday cues remind people of it? | Tied to a dated event or a daily routine |
| Emotion | Does it cause high-arousal emotion? | Awe or excitement (avoid anger) |
| Public | Is it visible and easy to imitate? | Clear visual, a format others can copy |
| Practical value | Is it useful? | Saves the viewer time, money or a mistake |
| Stories | Is the brand point carried inside a story? | Has a beginning, turn and payoff |

   Berger and Milkman found awe, anger and anxiety raise sharing and sadness lowers it ([paper](https://faculty.wharton.upenn.edu/wp-content/uploads/2011/11/Virality.pdf)); lean on awe and practical value.
4. **Tag awareness level** of the target viewer (unaware, problem aware, solution aware, offer aware, most aware; [Personal MBA](https://personalmba.com/levels-of-awareness/)). It decides the hook family later.
5. **Write three angles** per surviving idea, each a different approach: show (result), teach (process or lesson), or take a position (insight). "Familiar but unexpected": a known format with a real twist ([Galloway](https://www.colinandsamir.com/resources/the-new-rules-of-youtube-from-paddy-galloway)).
6. **Formats and effort**: list formats (`reel`, `short`, `youtube_long`, `linkedin_post`, `carousel`, `x_post`, `facebook_post`) and effort (S: under 2 h from existing footage; M: half a day; L: a shoot or render).
7. **Timeliness**: how many days the idea stays useful. Facebook surfaces more same-day Reels than before ([Meta, Jan 2026](https://about.fb.com/news/2026/01/2026-ai-drives-performance/)); a trend idea that needs an L effort and lasts 2 days is usually a skip.
8. **Rank** by STEPPS total, then pillar balance for the week, then effort. Pass the top 10 to `creative-director`, who kills weak ones and picks 2 to 4.

## Output format (`ideas.json`, one object per idea)

```json
{
  "idea_id": "0114-a",
  "topic": "Auto expo stand reveals",
  "trend_source": "https://trends.google.com/trending/rss?geo=IN (2027-01-08)",
  "relevance": "We built a 4 m kinetic ring for an auto expo stand; real footage on file, client permission C-0021",
  "risk": "low",
  "steps": {"social_currency": 2, "triggers": 2, "emotion": 2, "public": 1, "practical_value": 1, "stories": 1, "total": 9},
  "awareness": "solution_aware",
  "pillar": "work showcase",
  "angles": [
    {"type": "show", "line": "4 m of steel, breathing: the ring at full motion"},
    {"type": "teach", "line": "How we cut load-in to 36 hours (C-0017)"},
    {"type": "position", "line": "Why moving installations stop visitors where screens do not"}
  ],
  "formats": ["reel", "short", "linkedin_post"],
  "effort": "S",
  "useful_for_days": 10,
  "creative_director": null
}
```

## Worked example

Scan shows a cricket final trending. Relevance: none, unless the brand built something for the match or a fan zone. Dropped with reason "no true angle". Scan shows "LED wedding tunnel" trending on YouTube India. Relevance: the studio builds LED and kinetic installations; angle "teach: how LED tunnels are rigged safely". Risk medium (private people in viral clips), so use only the studio's own footage. STEPPS 7. Kept as a carousel idea, effort M.

## Checks

- [ ] Every idea has a one-line true relevance and a trend source URL.
- [ ] Risk rated; high-risk topics dropped and flagged.
- [ ] STEPPS scored with a total; awareness level tagged.
- [ ] Three angles of different types.
- [ ] Formats, effort and days of usefulness filled in.
- [ ] No idea depends on someone else's footage or a famous meme template.

## Sources

- `docs/research.md` sections 3.1 (frameworks), 3.6 (India calendar and audience), 4.8 (no unofficial trend scrapers).
