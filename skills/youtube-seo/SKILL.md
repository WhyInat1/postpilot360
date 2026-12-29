---
name: youtube-seo
description: Make a YouTube video findable in YouTube search, suggested videos and Google - keyword research by intent, title and description placement, tags, chapters, end screens, playlists, captions and Hindi or regional metadata - without keyword stuffing or misleading metadata.
---

# YouTube SEO

YouTube describes its recommender as pulling content for each viewer and valuing satisfaction over clicks ([YouTube blog](https://blog.youtube/inside-youtube/on-youtubes-recommendation-system/)). Search metadata helps YouTube and Google understand what a video is about; it cannot rescue a video that does not deliver. Work from the packaging sheet (skill `youtube-title-thumbnail`) and make it findable.

## When to use

Every long-form video and Short before upload; quarterly on the channel's top 20 videos (refresh descriptions, chapters and playlists).

## Inputs

- Packaging sheet, script or transcript, keyword map (`~/.postpilot/brand/keywords.yaml`).
- Studio traffic sources and search terms (the human pastes them; the Analytics API in the engine does not return search terms yet).

## Steps

1. **Find the search intent.** Write the question a buyer types: "kinetic installation for expo stand", "how are kinetic sculptures made", "LED installation company India". Group terms by intent: learn, compare, hire.
2. **Collect keywords** with `seo_keywords` (MCP) or `postpilot seo` when your engine has them; otherwise use YouTube's own search suggestions (typed by the human in the app), `trends_scan(niche_only=true)` and WebSearch for how people phrase questions. Note Hindi and Hinglish forms ("kinetic installation kaise banta hai").
3. **Choose one primary keyword** that the video truly answers, and 2 to 4 secondary terms.
4. **Title**: primary keyword in the first 40 characters, 100 characters or fewer, written for a person. Packaging wins ties: never trade a clear, truthful title for a keyword.
5. **Description**:
   - First 150 characters: what the viewer gets, with the primary keyword once.
   - Then 2 to 4 short paragraphs in plain language using secondary terms where natural.
   - Chapters, links, contact block, disclosure lines.
   - Limit 5,000 characters (Data API).
6. **Chapters**: first timestamp 00:00, at least three in ascending order, each at least 10 seconds ([YouTube Help 9884579](https://support.google.com/youtube/answer/9884579)). Name chapters with the words people search ("How the strings stay apart", not "Part 2").
7. **Tags**: 5 to 15 relevant tags, 500 characters total (`postpilot.content.cleaner.fit_youtube_tags(tags)`); include common misspellings or Hindi forms only if real people use them. No competitor names.
8. **Captions**: upload a checked SRT (`postpilot.media.captions.captions_for(video)`), not only auto-captions. Captions help viewers and accessibility; add Hindi or regional subtitle files from `localization-editor`.
9. **End screen**: the video must be at least 25 seconds; end screens sit in the last 5 to 20 seconds, up to four elements on 16:9; not available for made-for-kids videos ([YouTube Help 6388789](https://support.google.com/youtube/answer/6388789)). Point to the next video a viewer of this one would want, plus a playlist or subscribe element.
10. **Playlists**: every video in at least one playlist named with a search phrase ("Kinetic installation builds"); set `playlist_id` on the draft.
11. **Category and language**: `category_id` 28 (Science and Technology) by default; set the video language and add translated titles and descriptions in Studio for Hindi or Arabic audiences.
12. **Shorts**: a clear title with the keyword; link the related long-form video in Studio.
13. **QA**: `qa_check(platform="youtube", title=..., text=..., tags=...)`.

## Output format

```yaml
item: 0118-a
intent: hire / learn (agency producers)
primary: kinetic installation
secondary: [kinetic sculpture build, expo stand ideas, LED installation India]
title: "We Built a 4 m Kinetic Installation That Breathes"            # 49 chars, keyword at 12
description_first_150: "How we built and tuned a 4 m kinetic installation for an auto expo stand, from empty hall to show day."
chapters: ["00:00 The installation in motion", "00:42 How the strings stay apart", "03:10 Load-in, hour by hour", "06:30 Show day"]
tags: [kinetic installation, kinetic sculpture, expo stand design, LED installation, experiential installation]
tags_chars: 98
captions: [en.srt (checked), hi.srt (localization-editor)]
end_screen: {starts_at: "9:22", elements: [next video "Load-in in 36 hours", playlist "Kinetic installation builds", subscribe]}
playlist: Kinetic installation builds
```

## Worked example

Before: title "Our Latest Project!!", description "Check out our latest work at the expo. #kinetic #LED #expo #design #art #installation ...(30 hashtags)", no chapters. After: title with the primary keyword at the front, a 150-character value line, four searchable chapters, 5 tags, 0 to 3 hashtags in the description, captions uploaded, end screen to the load-in video. The video did not change; its findability did.

## Common mistakes

- Chasing a high-volume keyword the video only touches: viewers leave early and the video is shown less.
- Tags full of unrelated trending terms: misleading metadata under YouTube's spam policy.
- Chapters named "Intro", "Part 1", "Outro": nobody searches for those words.
- Relying on auto-captions with misheard brand and client names: upload a checked SRT.
- No end screen or playlist: the viewer who finished has nowhere to go next.

## Checks

- [ ] One primary keyword the video truly answers, in the first 40 characters of the title and the first 150 of the description.
- [ ] Chapters meet YouTube's rules (00:00, three or more, 10 s or longer).
- [ ] Tags 500 characters or fewer; no competitor names; no unrelated trending terms.
- [ ] Checked captions uploaded; regional subtitles where planned.
- [ ] End screen set (videos 25 s or longer, not made for kids).
- [ ] Playlist set.
- [ ] No misleading metadata ([YouTube spam policy](https://support.google.com/youtube/answer/2801973?hl=en-GB)).

## Sources

- `docs/research.md` sections 2.1 (YouTube signals) and 3.4 (limits).
