---
name: social-search-keywords
description: Make Instagram, Facebook and LinkedIn posts and profiles findable in in-app search and Google - keywords in captions, on-screen text, subtitles and alt text, searchable name fields, page copy, and a small set of descriptive hashtags - without stuffing.
---

# Social search keywords

People now search inside Instagram and LinkedIn the way they search Google. Instagram also lets search engines index photos and videos from public posts and Reels of professional accounts whose owners are over 18 and have turned on "Allow public photos and videos to appear in search engine results" ([Buffer, citing Instagram](https://buffer.com/library/instagram-search/)). Hashtags are a labelling tool, not a growth lever: Instagram caps captions at five ([Social Media Today](https://www.socialmediatoday.com/news/instagram-implements-new-limits-on-hashtag-use/808309/)).

## When to use

Every caption, carousel and Reel; profile and page set-up; a quarterly profile review.

## Inputs

- Keyword map (`~/.postpilot/brand/keywords.yaml`), brief, draft caption, on-screen text, SRT.

## Steps

1. **Pick one keyword phrase per post**, from the keyword map, that describes what the post shows ("kinetic installation", "expo stand design", "LED tunnel rigging").
2. **Caption**: use the phrase naturally in the first line or two. Write for a person; a keyword that reads oddly is worse than none.
3. **On-screen text and subtitles**: include the phrase once in a Reel's text overlay or burned captions, and in carousel slide text, where it fits the story.
4. **Alt text**: describe the image plainly and include the phrase if it is true ("A 4 m kinetic installation of hanging LED strings at an auto expo stand"). Instagram: "More options", then "Write alt text" before posting. Alt text also serves screen-reader users (skill `accessibility-check`).
5. **Hashtags**: 3 to 5 descriptive tags on Instagram, 1 to 3 on Facebook, 0 to 3 on LinkedIn, at most 2 on X (`postpilot.content.hashtags.hashtags_for(platform, keywords)` respects caps). No banned, broad spam tags or unrelated trending tags.
6. **Profiles and pages** (quarterly, with the human):
   - Instagram name field is searchable: "Brand Name | Kinetic Installations".
   - Instagram bio: Mosseri says Instagram looks at the bio when it indexes results (Buffer, same article); state what the brand does and where.
   - LinkedIn page tagline and About: the services in buyers' words, cities and regions served.
   - Facebook page category and About: the same wording.
   - Same brand name and handle style across platforms.
7. **Google**: for public professional Instagram accounts, confirm the search-engine setting is on (the human decides). YouTube videos and LinkedIn posts with clear titles and first lines are the brand's strongest Google results.
8. **Regional terms**: add Hindi or regional phrasing in captions only where the audience searches that way (`localization-editor`).
9. **Check**: `qa_check(platform, text)` for limits and links; read aloud.

## Output format

```json
{"item": "0114-a", "platform": "instagram", "keyword": "kinetic installation",
 "caption_line_1": "This kinetic installation took 36 hours to build and breathes on a 20 s loop.",
 "on_screen": "4 m kinetic installation",
 "alt_text": "A 4 m kinetic installation of hanging LED strings moving in a wave above visitors at an expo stand.",
 "hashtags": ["#kineticinstallation", "#expostand", "#experientialdesign"],
 "claims": ["C-0017"]}
```

## Worked example

Caption before: "Magic happened (three sparkle emoji) #art #love #instagood #design #explore #viral #trending #reels #expo #led". After: "This kinetic installation took 36 hours to build and breathes on a 20 s loop." plus three descriptive hashtags and keyword-bearing alt text. The new version can be found by "kinetic installation" in Instagram search, and the broad tags that say nothing about the post are gone.

## Profile copy example

```text
Instagram name field: Your Brand | Kinetic Installations
Instagram bio: We design and build kinetic and LED installations for expos, launches and experience centres. India and the Gulf.
LinkedIn tagline: Kinetic and LED installations for expos, brand launches and experience centres
LinkedIn About (first line): We design, engineer and install moving sculptures and LED installations for agencies and brands across India and the Gulf.
```

## Common mistakes

- Thirty broad hashtags: now capped at five on Instagram and they say nothing about the post.
- Keywords only in hashtags: put the phrase in the caption, on-screen text and alt text instead.
- A different brand name format on every platform: people search one name.
- Stuffing the same keyword three times in a caption: it reads as spam to people first.

## Checks

- [ ] One keyword phrase per post, used naturally.
- [ ] Phrase in caption opening, on-screen text or subtitles, and alt text where true.
- [ ] Hashtag caps: Instagram 5, Facebook 5 (house 1 to 3), LinkedIn 3, X 2.
- [ ] No unrelated trending tags or keywords.
- [ ] Profile and page copy reviewed this quarter.

## Sources

- `docs/research.md` sections 2.2 (Instagram, hashtags), 2.4 (LinkedIn), 3.4 (copy rules), 6 (R10 hashtag caps).
- Hootsuite's test of Instagram keywords vs hashtags (directional): [Hootsuite](https://blog.hootsuite.com/experiment-instagram-seo-vs-hashtags/).
