# PostPilot 360: research notes

Research behind the agent crew (`docs/crew-spec.md`) and the engine modules. Worked examples use a B2B experiential studio that builds installations for expos and launches; swap in your own brand. Compiled 30 December 2026. Every claim carries a link. Where a page was read through a secondary report, the report is cited and the original source named.

Source grades used below:

- **[O]** official: platform help centre, engineering blog, developer docs, government notification, regulator code.
- **[R]** research or book: peer-reviewed paper, published book, or a named practitioner's primary document.
- **[T]** third party: trade press, vendor study, agency blog. Treat numbers as directional.
- **[S]** our synthesis: a design decision drawn from the sources above, not a fact from any one of them.

Contents

1. Team roles and structure
2. Platform ranking signals, 2025 to 2026
3. Hooks, packaging, retention, cadence and timing, India notes
4. Open-source tools per craft, with licences
5. Ethics and platform policies the system must respect
6. What this means for PostPilot (requirements carried into the crew spec)

---

## 1. Team roles and structure

### 1.1 How social teams are organised

Four recurring models appear across the main industry sources:

| Model | How it works | Fits | Source |
|---|---|---|---|
| Functional | Roles split by skill: content, community, analytics, paid, influencer, intelligence | Single brand, mid to large team | [T] [Sprout Social](https://sproutsocial.com/insights/social-media-team/), [T] [Hootsuite](https://blog.hootsuite.com/social-media-team/) |
| Network (per platform) | One owner per platform | Lean teams; Sprout calls it an interim model that does not scale | [T] [Sprout Social](https://sproutsocial.com/insights/social-media-team/) |
| Hub and spoke | Central hub owns strategy, brand rules and shared resources; spokes execute | Multi-brand or multi-region; Slate says most enterprises are moving here, but only works if the hub has real authority | [T] [Slate](https://slateteams.com/blog/social-media-team-structure-how-leading-brands-organize-their-teams), [T] [Hootsuite](https://blog.hootsuite.com/social-media-team/) |
| Centre of excellence | Small expert team sets standards; practitioners sit in other departments | Decentralised organisations, needs strong governance | [T] [Sprout Social](https://sproutsocial.com/insights/social-media-team/) |

Team size guidance from Hootsuite: 1 to 3 people for 2 to 3 channels; 4 to 6 for 4 to 5 channels; 7+ for enterprises, with dedicated strategist, several creators, community managers, paid specialist, analyst, influencer manager and designer, plus regional owners ([T] [Hootsuite](https://blog.hootsuite.com/social-media-team/)). Slate flags 8 to 10 people as the most fragile stage and recommends defined roles and documented workflows at that point ([T] [Slate](https://slateteams.com/blog/social-media-team-structure-how-leading-brands-organize-their-teams)). An agency benchmark from Statusbrew: a five-person team typically handles up to about 12 clients ([T] [Statusbrew](https://statusbrew.com/insights/social-media-team)).

Two findings matter for an AI crew:

- 80% of individual contributors on social teams spend at least half their time on operational execution, and only 10% of organisations can act on a social insight within hours; most take one to two weeks ([T] [Sprout Social team report](https://sproutsocial.com/insights/social-media-team/)). Automating the execution layer and shortening insight-to-action time is where an agent crew earns its keep.
- Response-time expectations are tight: 38% of consumers expect a customer care reply on social within one to two hours and 14% within minutes ([T] [Sprout Social team report](https://sproutsocial.com/insights/social-media-team/)). This sets the community sweep frequency.
- Sprout already lists an "AI assistant" as a team role for monitoring, first-draft replies and reports ([T] [Sprout Social](https://sproutsocial.com/insights/social-media-team/)). The crew extends this to production, with humans keeping approval.

Seniority benchmark: Sprout's review of job listings found social directors average about 8.5 years' experience and most director listings call out social listening and insights; 46% of listings name influencer marketing as a core duty and 26% customer care ([T] [Sprout job descriptions](https://sproutsocial.com/insights/social-media-job-descriptions/)). Duolingo's 2025 social media director listing carried a US$189,600 to 342,000 range, which The Drum reads as a sign of how central social has become ([T] [The Drum](https://www.thedrum.com/news/2025/08/26/duolingo-s-342000-social-media-salary-reflects-strategic-weight-social)).

### 1.2 Roles, designations and responsibilities

Consolidated from Sprout ([T] [team report](https://sproutsocial.com/insights/social-media-team/)), Hootsuite ([T] [roles](https://blog.hootsuite.com/social-media-team/)), Slate ([T] [structure](https://slateteams.com/blog/social-media-team-structure-how-leading-brands-organize-their-teams)) and Statusbrew ([T] [agency roles](https://statusbrew.com/insights/social-media-team)):

| Designation | Core responsibilities |
|---|---|
| Head of Social / Social Media Director | Quarterly priorities, budget, turns business goals into social strategy, represents social to leadership |
| Social Media Manager | Day-to-day execution: what posts, when, where; runs the calendar |
| Content Strategist | Pillars, formats, editorial calendar, audience fit |
| Platform Strategist | Tracks algorithm changes, new formats and audience shifts for one platform |
| Social Intelligence / Listening Analyst | Real-time listening, competitor tracking, insights into content strategy; Slate suggests embedding with creative |
| Social Search (SOSEO) and AI-visibility Strategist | Keyword and audience research for social search and AI answer engines |
| Creative Director | Leads creators: short-form producers, designers, copywriters, audio producers |
| Copywriter | Captions, titles, scripts, ad copy in brand voice |
| Graphic Designer / Art Director | Campaign visuals, branded assets, consistency across clients or campaigns |
| Video Editor / Motion Designer | Edit, captions, motion graphics, platform variants |
| Content Creator | Platform-native video, graphics, internet-culture fluency |
| Community Manager | Comments, DMs, early crisis response, surfaces audience insight |
| Social Customer Care Lead | Bridges social and support, escalation process |
| Paid Social Specialist | Targeting, creative, budgets, optimisation |
| Influencer Marketing Strategist | Sourcing creators, partnerships, budgets, reporting |
| Social Data Analyst | Reports, KPI tracking, recommendations |
| Content Operations | Owns the workflow itself (Slate calls it a future-facing hire) |
| Extended team | Brand, PR, legal, product, care staff who influence or use social |

Roles the sources mention only in passing but which a 30 to 50 person brand or agency team would staff: producer / project manager, 3D and VFX artist, thumbnail designer, voice and audio producer, meme and culture producer, brand safety and compliance reviewer, growth and experimentation lead.

### 1.3 Reference org chart for a 40-person team [S]

The sources describe roles but not a full 30 to 50 seat chart. This is our synthesis of what a team that size looks like for a brand posting daily on five platforms, with the crew agent that covers each pod.

| Pod | Seats | Crew agent that covers it |
|---|---|---|
| Leadership: Head of Social, Social Media Manager | 2 | `head-of-social` |
| Strategy: Content Strategist, calendar planner | 2 | `content-strategist` |
| Intelligence: trend/listening analysts, researcher, competitor tracker | 3 | `trend-research-analyst` |
| Platform leads: YouTube, short-form (Reels/Shorts/Facebook), LinkedIn and X | 4 | `youtube-lead`, `shortform-lead`, `linkedin-x-lead` |
| Creative leadership: Creative Director, Art Director | 2 | `creative-director` |
| Copy: copy chief, copywriters, SEO writer | 4 | `copy-chief` |
| Design: graphic designers, thumbnail designer, carousel designer | 4 | `visual-designer` |
| Video: editors, motion designers, colourist | 5 | `video-editor` |
| 3D and VFX artists | 2 | `vfx-3d-artist` |
| Culture: meme and trend creator | 1 | `meme-producer` |
| Audio: voice-over, sound design, music clearance | 1 | `voice-producer` |
| Production ops: producer, project manager, DAM librarian | 2 | `producer` |
| Publishing: scheduling coordinators | 2 | `publishing-manager` |
| Community and care: community managers, moderator | 3 | `community-manager` |
| Analytics: data analyst, reporting | 2 | `analytics-lead` |
| Growth: growth/experiments lead, influencer and collab manager, paid social | 3 | `growth-lead` |
| Governance: brand guardian, legal/compliance reviewer | 2 | `brand-guardian` |
| Quality: QA editor / proofreader | 1 | `qa-editor` |
| **Total** | **45** | 20 core agents (29 after roster review; see crew-spec.md) |

---

## 2. Platform ranking signals, 2025 to 2026

### 2.1 YouTube

**What the system optimises for.** YouTube's own description of its recommender: clicks alone mislead ("Clicking on a video doesn't mean you actually watched it"), so watch time was added in 2012; survey responses define "valued watchtime" (only 4 and 5 star ratings count); shares and likes correlate with satisfaction; dislikes are a negative signal; and signal weights vary per user ([O] [YouTube, On YouTube's recommendation system, 2021](https://blog.youtube/inside-youtube/on-youtubes-recommendation-system/)). In 2025 Todd Beaupré (Senior Director, Growth and Discovery) described the system as pulling content for each viewer rather than pushing it out, measuring how viewers feel about time spent, using time of day and device as context, resurfacing older videos when interest returns, and advised comparing metrics over 90 days or more because dips are normal ([T] [Search Engine Journal on Beaupré interview](https://www.searchenginejournal.com/how-youtubes-recommendation-system-works-in-2025/538379/)).

**Test and Compare.** Up to three titles, three thumbnails, or combinations per video; tests run up to two weeks; the winner is chosen on watch time, not CTR ("optimizing for overall watch time over other metrics like CTR"); long-form only, desktop only, for creators with advanced features; global rollout of title testing announced 4 December 2025 ([T] [Search Engine Journal](https://www.searchenginejournal.com/youtube-title-a-b-testing-rolls-out-globally-to-creators/562571/); [O] help page [A/B test titles and thumbnails](https://support.google.com/youtube/answer/16391400)). There is no public API for Test and Compare, so PostPilot prepares the variants and a human sets the test in Studio.

**Shorts.**
- Maximum length is three minutes since October 2024 ([O] [YouTube Help, three-minute Shorts](https://support.google.com/youtube/answer/15424877); [O] [YouTube blog](https://blog.youtube/news-and-events/tall-updates-coming-to-shorts/)).
- From 31 March 2025 a Shorts "view" counts every start or replay; the old metric became "engaged views", and monetisation still uses engaged views ([T] [TechCrunch](https://techcrunch.com/2025/03/26/youtube-is-changing-how-youtube-shorts-views-are-counted)). Our analytics must use engaged views, not views, to judge Shorts.
- Shorts product lead Todd Sherman: the Shorts feed favours diversity because viewers swipe through hundreds of videos; publishing more Shorts does not help traction ("quality over quantity"); deleting and re-uploading risks being read as spam; Shorts are not seen as cannibalising long-form ([T] [TechCrunch, Aug 2023](https://techcrunch.com/2023/08/25/youtube-demystifies-the-shorts-algorithm-views-and-answers-other-creator-questions/)).

**Thumbnails.** Custom thumbnails: 16:9 for videos, 9:16 for Shorts, minimum 640 px width (videos) or height (Shorts), JPG or PNG; vertical videos with 16:9 thumbnails get an auto-generated 4:5 crop on Home, Explore and Subscriptions; uploading a custom thumbnail needs a verified account ([O] [YouTube Help 72431](https://support.google.com/youtube/answer/72431?hl=en)). YouTube's long-standing guidance: must read well small and large, faces engage, show the finished result rather than the process, composition, contrast and colour count, and misleading thumbnails hurt long-run performance ([O] [YouTube blog, Thumbnails: your video's billboard](https://blog.youtube/news-and-events/thumbnails-your-videos-billboard-on?hl=en)).

**Multi-language audio.** Rolled out to millions of creators from September 2025 after a pilot since 2023; creators using it saw over 25% of watch time from non-primary-language views ([T] [Business Today](https://www.businesstoday.in/technology/news/story/youtube-launches-multi-language-audio-for-millions-of-creators-extending-global-reach-with-auto-dubbing-493458-2025-09-11)). Relevant for Hindi, Kannada and Tamil tracks on explainer videos.

**Analytics access.**
- The YouTube Analytics API exposes `views`, `engagedViews`, `estimatedMinutesWatched`, `averageViewDuration`, `averageViewPercentage`, `subscribersGained`, `shares`, `likes`, `comments`, `audienceWatchRatio`, `relativeRetentionPerformance` ([O] [metrics reference](https://developers.google.com/youtube/analytics/metrics)).
- Thumbnail impressions and CTR are not in the Analytics API. They come from the Reporting API reports `channel_reach_basic_a1` and `channel_reach_combined_a1` (`video_thumbnail_impressions`, `video_thumbnail_impressions_ctr`) ([O] [Reporting API channel reports](https://developers.google.com/youtube/reporting/v1/reports/channel_reports)). The Reporting API is bulk and delayed, so CTR in our 360 report lags by a day or more.

**Practitioner view.** The MrBeast production memo (2024): every video starts with the title and thumbnail; viewers who feel the video does not match the thumbnail leave and lower average view duration; losing 21 million of 60 million initial viewers in the first minute was "a reasonably good result"; minutes 1 to 3, 3 to 6 and 6 to end each have their own job; "critical components" are protected and checked often ([R] memo via [Simon Willison](https://simonwillison.net/2024/Sep/15/how-to-succeed-in-mrbeast-production/); full PDF mirrored at [gwern.net](https://gwern.net/doc/economics/advertising/2024-mrbeast-howtosucceedinmrbeastproduction.pdf)). Paddy Galloway (consultant to MrBeast and others): packaging decides reach ("The difference between a million views and 28 million views is how you package it"); top creators spend about 30% of their time on ideation and packaging versus about 5% for small creators; formats should be "familiar, but unexpected" and can be borrowed across niches; keep about 80% of output close to what the audience already likes and 20% for experiments ([T] [Colin and Samir summary](https://www.colinandsamir.com/resources/the-new-rules-of-youtube-from-paddy-galloway)).

### 2.2 Instagram

**Top signals.** In January 2025 Adam Mosseri named the three signals that matter most: watch time, likes and sends; creators should watch average watch time, likes per reach and sends per reach. Likes weigh slightly more for reach among followers ("connected"), sends weigh more for reach among non-followers ("unconnected") ([T] [Social Samosa](https://www.socialsamosa.com/news-2/instagram-reveals-key-factors-for-boosting-reach-8646916)). Mosseri in July 2024: "One of the most important signals we use in ranking is sends per reach", with the advice "don't force it" ([T] [Search Engine Journal](https://www.searchenginejournal.com/instagram-algorithm-shift-why-sends-matter-more-than-ever/521389/)).

**Originality.**
- April 2024: ranking changes to reward original content and replace aggregator reposts with the original ([T] [Engadget](https://www.engadget.com/instagrams-algorithm-overhaul-will-reward-original-content-and-penalize-aggregators-130018977.html)).
- 30 April 2026: the rule extended from Reels to photos and carousels. Accounts whose posts are mostly other people's content "are no longer going to be recommendable"; originality is judged over roughly a month of output; credit lines, watermarks and light crops do not count as transformation ([T] [PetaPixel](https://petapixel.com/2026-04-30/new-instagram-policies-target-reposted-content/)).
- Meta reports that in Q4 2025, 75% of Instagram recommendations in the US came from original posts ([O] [Meta, 2026: AI Drives Performance](https://about.fb.com/news/2026/01/2026-ai-drives-performance/)).

**Hashtags.** Captions on posts and Reels are being limited to five hashtags (announced 18 December 2025). Mosseri has said hashtags do not increase reach and are useful only to say what a post is about ([T] [Social Media Today](https://www.socialmediatoday.com/news/instagram-implements-new-limits-on-hashtag-use/808309/)).

**Trial Reels.** Shown to non-followers first; metrics after about 24 hours; option to auto-share to followers if it performs within 72 hours ([O] [Meta newsroom, Dec 2024](https://about.fb.com/news/2024/12/trial-reels-try-content-non-followers-first-see-what-perfo/)). This is Instagram's native experiment tool and the growth agent should use it before spending a main-feed slot.

**Reels craft guidance.** Instagram's 2026 guide: text overlay hook that "stops someone mid-scroll"; lengths 3 to 15 s (trends, transitions), 15 to 60 s (tutorials), 60 s to 3 min (stories, how-tos); add captions even when overlays exist; be "original and engaging from the first second" ([T] [Social Media Today, Sept 2026](https://www.socialmediatoday.com/news/instagram-shares-reels-creation-tips-in-new-guide/)).

**API facts.** 100 API-published posts per 24-hour moving window (the carousel section says 50; plan for 50); carousels up to 10 items; JPEG only for images; no shopping tags, branded-content tags or filters through the API ([O] [Content Publishing docs](https://developers.facebook.com/docs/instagram-platform/content-publishing/)). Branded-content (paid partnership) tags cannot be set through the API, so any paid collaboration needs the human to add the tag in the app. Reels insights: `views`, `reach`, `shares`, `saved`, `likes`, `comments`, `total_interactions`, `ig_reels_avg_watch_time`, `ig_reels_video_view_total_time`, `reels_skip_rate` (in development); `plays` deprecated 21 April 2025 ([O] [Media insights reference](https://developers.facebook.com/docs/instagram-platform/reference/instagram-media/insights)).

### 2.3 Facebook

- Unoriginal content policy (14 July 2025): accounts that repeatedly reuse others' videos, photos or text lose monetisation for a period and get reduced distribution; adding your own editing, voice-over or commentary is allowed; "simply stitching together clips or adding your watermark does not qualify". Meta's tips: post mainly original content, tell a story, avoid third-party watermarks; best-performing captions have no links, minimal capitals and no more than five hashtags ([O] [Meta for Creators](https://creators.facebook.com/blog/combating-unoriginal-content)).
- Engagement bait ("posts that explicitly request engagement" such as votes, shares, comments, tags, likes) is demoted, with exceptions for real calls to action like missing persons or petitions ([O] [Meta Transparency Center](https://transparency.meta.com/features/approach-to-ranking/content-distribution-guidelines/engagement-bait/)).
- Q4 2025: feed and video ranking changes gave a 7% lift in organic views; Facebook now surfaces 25% more same-day Reels than in Q3 2025; AI dubbing in nine languages ([O] [Meta, Jan 2026](https://about.fb.com/news/2026/01/2026-ai-drives-performance/)). Freshness matters: Reels should be published while the topic is live.
- Reels basics: vertical 9:16, strong hook or payoff, one or two relevant hashtags, no reels "visibly recycled from other apps" ([O] [Meta Reels best practices](https://creators.facebook.com/reels-best-practices-tips-tricks)).

### 2.4 LinkedIn

- March 2026: the feed now uses large sequence models ("Generative Recommenders") augmented with LLMs, reading profile signals (industry, skills, experience, geography) and engagement history. It rewards "genuine insight, actionable ideas, and thoughtful perspectives" and reduces recycled, click-driven posts, engagement bait such as "comment to agree", and videos that do not match the post text ([O] [LinkedIn, Improving the Feed, 12 Mar 2026](https://news.linkedin.com/2026/ImprovingTheFeed)).
- Engagement pods are "not allowed on LinkedIn"; groups showing pod behaviour were removed and members warned. Comments made with a browser extension, script or third-party tool may be hidden from "Most Relevant" and the account restricted ([O] [LinkedIn, Authentic content and conversations, 13 Mar 2026](https://news.linkedin.com/2026/authentic-content-and-conversations)).
- Dwell time: LinkedIn scores updates down in proportion to the predicted probability that a member skips them; the stated aim is "time well spent" ([O] [LinkedIn Engineering](https://engineering.linkedin.com/blog/2020/understanding-feed-dwell-time)).
- LinkedIn staff quoted by Buffer: Laura Lorenzetti (LinkedIn News) on hooks, "Hook the people, tell them the payoff, and then get them into it"; hashtags are "a nice to have, not a need to have"; links are not penalised if the post itself carries value. Buffer's own data (not LinkedIn's): 2 to 5 posts a week improves results; PDF carousels earn about 3x the engagement of video or images; replying to comments lifts engagement about 30% ([T] [Buffer, Dec 2025](https://buffer.com/resources/linkedin-algorithm/)).
- API: daily limits per application and per member, reset at midnight UTC, visible in the developer portal; 429 on breach ([O] [LinkedIn rate limits](https://learn.microsoft.com/en-us/linkedin/shared/api-guide/concepts/rate-limits)).

### 2.5 X

- The For You ranking code was open-sourced in January 2026 at `xai-org/x-algorithm` under Apache-2.0. It predicts 15 actions: positive (favourite, reply, repost, quote, click, profile click, video view, photo expand, share, dwell, follow author) and negative (not interested, block, mute, report). In-network posts come from "Thunder", out-of-network from "Phoenix"; an author-diversity scorer damps repeated posts from one account ([T] [PPC Land](https://ppc.land/xs-algorithm-source-code-drops-what-it-reveals-about-the-platforms-feed-mechanics/); [T] [TechCrunch](https://techcrunch.com/2026/01/20/x-open-sources-its-algorithm-while-facing-a-transparency-fine-and-grok-controversies/)). Implication: avoid reply-guy volume and anything that invites mutes or reports; one strong post beats three weak ones.
- Links: in October 2025 X's head of product said posts with links tend to get lower reach and tested an in-app browser so engagement could still be measured; Elon Musk added that "Posting a link with almost no description will get weak distribution" ([T] [Social Media Today](https://www.socialmediatoday.com/news/x-formerly-twitter-testing-links-in-app-link-post-penalties/803176/)). House rule: the post must stand on its own; the link is a supplement.
- API pricing is pay-per-use: $0.015 per post created, $0.200 per post created with a URL ([O] [X API pricing](https://docs.x.com/x-api/getting-started/pricing)). A link post costs about 13x a plain post, another reason to put links in a reply or skip them.

### 2.6 Cross-platform takeaways [S]

1. Every platform now measures satisfaction or intent, not raw clicks: watch time and survey satisfaction (YouTube), sends and watch time (Instagram), skip prediction and dwell (LinkedIn), negative actions (X).
2. Originality is enforced on YouTube (inauthentic content), Instagram and Facebook. Repurposing must transform, not re-post.
3. Engagement bait and automation are actively demoted or punished on all five.
4. Hashtags are a labelling tool, capped at five on Instagram, not a growth lever.

---

## 3. Hooks, packaging, retention, cadence and timing

### 3.1 Frameworks with original sources

| Framework | What it says | Use in PostPilot | Source |
|---|---|---|---|
| Packaging first | Start from title and thumbnail; the video must deliver what the package promises | `youtube-title-thumbnail` skill runs before scripting | [R] [MrBeast memo](https://simonwillison.net/2024/Sep/15/how-to-succeed-in-mrbeast-production/); [T] [Galloway via Colin and Samir](https://www.colinandsamir.com/resources/the-new-rules-of-youtube-from-paddy-galloway) |
| Five levels of awareness (Eugene Schwartz, *Breakthrough Advertising*, 1966) | Unaware, problem aware, solution aware, offer aware, fully aware; copy changes with the level | Each brief tags the audience's awareness level; hooks differ per level | [R] summary in [The Personal MBA](https://personalmba.com/levels-of-awareness/) |
| STEPPS (Jonah Berger, *Contagious*, 2013) | Social currency, triggers, emotion, public, practical value, stories | `trend-to-idea` scores each idea on STEPPS | [R] [Wharton interview](https://knowledge.wharton.upenn.edu/article/contagious-jonah-berger-on-why-things-catch-on/) |
| High-arousal emotion (Berger and Milkman, *Journal of Marketing Research*, 2012) | Study of about 7,000 NYT articles: awe, anger and anxiety increase sharing; sadness decreases it; positive content shared more than negative | A studio should lean on awe (reveals of the finished build) and practical value, not anger | [R] [paper PDF](https://faculty.wharton.upenn.edu/wp-content/uploads/2011/11/Virality.pdf); [T] [Scientific American summary](https://www.scientificamerican.com/article/the-secret-to-online-success-what-makes-content-go-viral/) |
| SUCCESs (Chip and Dan Heath, *Made to Stick*, 2007) | Simple, unexpected, concrete, credible, emotional, stories | Script checklist | [R] [book overview](https://en.wikipedia.org/wiki/Made_to_Stick) |
| Hook, payoff, get in (LinkedIn) | "Hook the people, tell them the payoff, and then get them into it" | `linkedin-post` opening structure | [T] Lorenzetti quoted by [Buffer](https://buffer.com/resources/linkedin-algorithm/) |
| Familiar but unexpected; 80/20 | Known format with a twist; 80% core, 20% experiments | Calendar split and experiment budget | [T] [Galloway](https://www.colinandsamir.com/resources/the-new-rules-of-youtube-from-paddy-galloway) |

### 3.2 Hook patterns for an experiential tech studio [S]

Drawn from the frameworks above and fitted to kinetic installations, LED and expo work. Each pattern must be true to the footage; a hook the video does not pay off lowers average view duration (memo above) and breaks YouTube's misleading-metadata rule (section 5).

1. **Result first.** Open on the finished installation moving; explanation comes after. (YouTube thumbnail guidance: show the finished cake, not the batter.)
2. **Scale contrast.** One frame that shows size: a person next to a 4 m kinetic ring.
3. **Impossible question.** "How do 600 LED strings move without touching?" answered on screen.
4. **Before and after site.** Empty hall to finished stand in one cut.
5. **Number with stakes.** Build time, show day count, load-in hours, only if verified in the claims ledger.
6. **Behind the mechanism.** Close-up of motors and control software (generic, no vendor names, per the brand rule that technical make and model stay private).
7. **Reaction.** Visitor reaction in the first second, then the installation.
8. **Myth flip** for awareness-level content: "LED walls are flat. This one breathes."

### 3.3 Retention structure

- **Long-form (YouTube).** Deliver the packaged promise inside the first 30 s; plan beats for minute 1 to 3, 3 to 6 and 6 to end (memo); add chapters; end screen to the next video. Measure with `audienceWatchRatio` and `relativeRetentionPerformance` (Analytics API, section 2.1).
- **Shorts and Reels.** First frame is the hook; text overlay states it; no logo intro; loopable ending; captions always on (Instagram guide, section 2.2). Length follows Instagram's bands. Judge Shorts by engaged views and Reels by average watch time and skip rate.
- **LinkedIn.** First two lines carry the hook and the payoff; document (PDF carousel) posts for process stories (Buffer data); native video must match the text (LinkedIn March 2026 rule).
- **X.** Self-contained post, image or short clip, link optional in reply.

### 3.4 Captions, titles and hashtags by platform

| Platform | Limits and rules (source) | House practice [S] |
|---|---|---|
| YouTube | Title 100 chars, description 5,000, tags 500 chars total ([YouTube Data API: videos resource](https://developers.google.com/youtube/v3/docs/videos#properties)) | Keyword in first 40 chars of title; three title variants for Test and Compare; chapters in description; contact block footer |
| Instagram | Caption 2,200 chars ([Instagram Graph API: IG User media](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media)); max five hashtags since December 2025 ([SMT](https://www.socialmediatoday.com/news/instagram-implements-new-limits-on-hashtag-use/808309/)) | Hook in line one; 3 to 5 descriptive hashtags; credit collaborators via Collab post where real |
| Facebook | No links, minimal capitals, at most five hashtags performs best ([Meta](https://creators.facebook.com/blog/combating-unoriginal-content)) | Story-led caption, 1 to 3 hashtags |
| LinkedIn | Hashtags optional (Lorenzetti via Buffer) | 0 to 3 hashtags; no "comment YES" prompts; link in post only if the post stands alone |
| X | 280 chars default ([X: counting characters](https://docs.x.com/fundamentals/counting-characters)); link posts cost more and reach less | One idea per post; link in reply |

### 3.5 Cadence and timing

- **Data on times.** Buffer's 2026 analysis of over 52 million posts, expressed in the poster's local time: Instagram 9 a.m. Thursday, strong 9 a.m. and 6 p.m. weekdays (about 10 million posts); Facebook 9 a.m. Thursday, 8 a.m. to noon weekdays; LinkedIn 3 to 6 p.m. Wednesday to Sunday, peaks 4 p.m. Wednesday and Friday (4.8 million posts); X 9 a.m. Tuesday, 8 to 11 a.m. weekdays (8.7 million posts); YouTube Shorts 4 p.m. Friday; YouTube long-form 10 a.m. Sunday ([T] [Buffer](https://buffer.com/resources/best-time-to-post-social-media)). Buffer's sample is global and skewed to small business accounts, so these are priors only; the `growth` module replaces them with the account's own data once it has about eight weeks of posts.
- **Frequency.** YouTube says Shorts volume does not help traction (Sherman, section 2.1) and that metrics should be compared over 90 days (Beaupré). Buffer's data suggests 2 to 5 LinkedIn posts a week. Instagram judges originality over a month, so volume must not come from reposts.
- **Starting cadence for a B2B studio [S].** YouTube: 1 long-form every two weeks (experiments and case studies) plus 3 Shorts a week. Instagram: 4 Reels and 1 carousel a week, one of them a Trial Reel. Facebook: cross-post Reels with native captions, 3 a week. LinkedIn: 3 posts a week (one document carousel, one native video, one text insight). X: 1 post a day on working days. Revisit after the first monthly 360 report.

### 3.6 India-specific notes

- **Reach by platform, India (late 2025).** Internet users 1.03 billion; social media user identities 500 million; ad reach: YouTube 500 million, Instagram 481 million, Facebook 403 million, X 22.2 million; LinkedIn 170 million registered members ([T] [DataReportal Digital 2026: India](https://datareportal.com/reports/digital-2026-india)). YouTube and Instagram are the reach channels; LinkedIn is the B2B decision-maker channel; X is small in India and should get the least effort.
- **Language.** YouTube's 2025 India year-end analysis: 77% of Gen Z viewers in India watched content translated from another language; dialogue-free "silent storytelling" formats spread widely ([T] [Social Samosa](https://www.socialsamosa.com/industry-updates/77gen-z-india-watched-dubbed-content-10892203)). Kinetic installations suit silent, music-and-motion edits that work in any language; add Hindi or Kannada audio tracks for explainers.
- **Time zone.** All schedules run in Asia/Kolkata (IST, UTC+5:30), the config default. A studio that also sells to the Gulf (UTC+4, 1.5 h behind IST) can use LinkedIn slots at 4 to 5 p.m. IST, which also land in the Gulf working day.
- **Calendar hooks.** Festival and event moments (Diwali, Independence Day, Republic Day, IPL season, national auto expos, India Energy Week, Global Fintech Fest) drive Indian search and feed trends; the `calendar` module ships an India event calendar that the trend scan merges with live trends.
- **Audience for a B2B studio [S].** The example studio's buyers are event and experiential agency teams and brand marketing managers. LinkedIn weekday afternoons and Instagram Reels for craft showcase fit that audience better than X.

---

## 4. Open-source tools per craft, with licences

Licences were checked against PyPI, npm, Hugging Face model cards and project licence files on 30 December 2026. "Verdict" is how PostPilot should use the tool given its MIT licence and commercial brand use.

### 4.1 Image and poster design

| Tool | Licence | Verdict |
|---|---|---|
| Playwright (Python) | Apache-2.0 ([PyPI](https://pypi.org/project/playwright/)) | **Default renderer.** HTML/CSS templates rendered to PNG/JPEG at exact platform sizes. Optional extra (`design`), Chromium downloaded on first use. |
| Jinja2 | BSD-3 ([PyPI](https://pypi.org/project/Jinja2/)) | Template filling for HTML posters and carousels. |
| Pillow | MIT-CMU ([PyPI](https://pypi.org/project/pillow/)) | **Fallback renderer** with no browser: text on image, thumbnail title overlay, meme captions, JPEG conversion for Instagram. |
| satori + resvg-js | MPL-2.0 ([npm satori](https://www.npmjs.com/package/satori), [npm resvg-js](https://www.npmjs.com/package/@resvg/resvg-js)) | Optional Node path for JSX-to-SVG-to-PNG. MPL is file-level copyleft; fine to call, do not vendor modified files. Not needed in v1. |
| CairoSVG | LGPL-3.0 ([PyPI](https://pypi.org/project/cairosvg/)) | Avoid; Playwright covers SVG. |
| sharp (Node) | Apache-2.0 ([npm](https://www.npmjs.com/package/sharp)) | Not needed if Pillow is used. |
| rembg | MIT ([PyPI](https://pypi.org/project/rembg/)) | Background removal for product cut-outs; models download on first use. |
| imagehash | BSD-2 ([PyPI](https://pypi.org/project/imagehash/)) | Perceptual hashes to catch near-duplicate posts (originality check). |
| FLUX.1-schnell weights | Apache-2.0 ([HF](https://huggingface.co/black-forest-labs/FLUX.1-schnell)) | Optional generative backgrounds; realistic AI imagery triggers disclosure (section 5.3). |
| Stable Diffusion 3.5 | Stability AI Community licence ([HF](https://huggingface.co/stabilityai/stable-diffusion-3.5-large)) | Not default; terms are not OSI and must be read before commercial use. |

Design QA uses the Hallmark rules (MIT, [Nutlope/hallmark](https://github.com/Nutlope/hallmark)): a "Floor" that never ships (contrast, invented facts, broken phone layout, focus, reduced motion) and "Reflex" tells that read as machine-made (an eyebrow label above every heading, tracked-capital labels, one coloured word in a headline). Hallmark targets web pages; PostPilot applies its Floor and the tells that carry over to posters, carousels and thumbnails.

### 4.2 Voice-over (TTS)

| Tool / model | Code licence | Weights / voice licence | Verdict |
|---|---|---|---|
| Kokoro-82M | Apache-2.0 ([PyPI](https://pypi.org/project/kokoro/)) | Apache-2.0 ([HF](https://huggingface.co/hexgrad/Kokoro-82M)); includes 2 female and 2 male Hindi voices, graded C in its own voice table | **Default English voice.** Hindi usable for drafts; quality must be checked by ear. |
| Indic Parler-TTS | Apache-2.0 ([HF](https://huggingface.co/ai4bharat/indic-parler-tts)) | Apache-2.0, gated (accept terms on HF); 21 languages incl. Hindi, Kannada, Tamil, Telugu, Marathi, Bengali; 69 voices | **Default Indian-language voice.** Model card now points to a newer Indic-Speak model, whose licence is marked "other" on HF and must be read first. |
| Piper (piper1-gpl) | **GPL-3.0-or-later** ([PyPI piper-tts](https://pypi.org/project/piper-tts/)) | Repo says MIT, but each voice's MODEL_CARD has its own dataset licence | Use only as an external process, never imported into the MIT package. Voice allowlist required: Hindi `pratham` and `priyamvada` are **CC BY-NC-SA 4.0** (non-commercial), `en_US/ryan` is CC BY-NC-SA 4.0, `en_GB/alan` is "Not licensed for commercial use" ([voice cards on HF](https://huggingface.co/rhasspy/piper-voices)). These are blocked for brand content. |
| Coqui XTTS-v2 | Library MPL-2.0 ([coqui-tts](https://pypi.org/project/coqui-tts/)) | **Coqui Public Model License** ([HF](https://huggingface.co/coqui/XTTS-v2)), non-commercial | Blocked for brand content. Coqui the company shut down in January 2024 ([T] [Analytics India Magazine](https://analyticsindiamag.com/conversational-ai-startup-coqui-shuts-down/)), so no commercial licence can be bought. |
| Chatterbox (Resemble AI) | MIT ([PyPI](https://pypi.org/project/chatterbox-tts/)) | MIT ([HF](https://huggingface.co/ResembleAI/chatterbox)) | Optional expressive English voice. |
| F5-TTS | MIT code | **CC-BY-NC-4.0** weights ([HF](https://huggingface.co/SWivid/F5-TTS)) | Blocked. IndicF5 weights are MIT ([HF](https://huggingface.co/ai4bharat/IndicF5)) but gated; optional. |
| ElevenLabs | SDK MIT ([PyPI](https://pypi.org/project/elevenlabs/)) | Free plan has no commercial licence and requires "elevenlabs.io" credit in the title; paid plans include a commercial licence ([ElevenLabs help](https://elevenlabs.io/docs/help-center/legal/can-i-publish-the-content-i-generate-on-the-platform)) | Optional paid backend, key in keychain, off by default. |

Voice cloning rule: only the owner's own voice with written consent on file. YouTube does not require disclosure for "voice cloning of one's own voice for voiceovers", but does for making a real person appear to say something they did not (section 5.3).

### 4.3 Captions and transcription

| Tool | Licence | Verdict |
|---|---|---|
| faster-whisper | MIT ([PyPI](https://pypi.org/project/faster-whisper/)) | **Default** (already in the brief as the `captions` extra). |
| Whisper large-v3 weights | Apache-2.0 ([HF](https://huggingface.co/openai/whisper-large-v3)); large-v3-turbo MIT ([HF](https://huggingface.co/openai/whisper-large-v3-turbo)); faster-whisper conversion MIT ([HF](https://huggingface.co/Systran/faster-whisper-large-v3)) | Turbo for speed, large-v3 for Hindi and Kannada accuracy. |
| stable-ts | MIT ([PyPI](https://pypi.org/project/stable-ts/)) | Word-level timestamps for karaoke-style burned captions. |
| WhisperX | BSD-2 ([PyPI](https://pypi.org/project/whisperx/)) | Optional alignment and diarisation; diarisation models have their own gated terms. |
| pysubs2 | MIT ([PyPI](https://pypi.org/project/pysubs2/)) | SRT/ASS writing and styling for burn-in. |

### 4.4 Video editing

| Tool | Licence | Verdict |
|---|---|---|
| FFmpeg | LGPL-2.1+ by default; GPL applies to the whole build when GPL parts such as libx264 are enabled ([ffmpeg.org/legal](https://ffmpeg.org/legal.html)) | **Core.** Called as an external binary with argument lists, never bundled; user installs it. Licence of the binary does not pass to PostPilot code. |
| PySceneDetect | BSD-3 ([PyPI](https://pypi.org/project/scenedetect/)) | Shot detection for auto-cut and highlight selection. |
| auto-editor | Unlicense ([PyPI](https://pypi.org/project/auto-editor/)) | Silence and dead-air removal for talking-head clips. |
| MoviePy | MIT ([PyPI](https://pypi.org/project/moviepy/)) | Optional Python compositing; FFmpeg filtergraphs are faster for most recipes. |
| HyperFrames | Apache-2.0 ([npm](https://www.npmjs.com/package/hyperframes)) | HTML-to-video motion graphics (titles, lower thirds, kinetic type, end cards). Optional Node path; the first user already uses it for all motion work. |
| Motion Canvas | MIT ([npm](https://www.npmjs.com/package/@motion-canvas/core)) | Alternative code-driven motion graphics. |
| Remotion | Custom licence: free for individuals and companies with up to 3 employees; larger for-profit companies need a company licence ([LICENSE.md](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md)) | **Not a dependency.** Would force a paid licence on most brand users of an MIT tool. |
| GSAP | "Standard no-charge" licence, not OSI ([npm](https://www.npmjs.com/package/gsap)) | Avoid in shipped templates. |
| Lottie (lottie-web) | MIT ([npm](https://www.npmjs.com/package/lottie-web)) | Animated stickers and icons in HTML templates. |

### 4.5 3D renders and VFX

| Tool | Licence | Verdict |
|---|---|---|
| Blender (headless `blender -b -P`) | GPL; output you create is "your sole property" and free for commercial use; Python scripts using `bpy`, if published, must be under a GPL-compatible licence ([blender.org/about/license](https://www.blender.org/about/license/)) | **3D renders.** The MIT engine only launches Blender as a subprocess. Scene scripts live in a separate folder (`blender_scripts/`) licensed GPL-3.0 with its own LICENSE file. |
| three.js | MIT ([npm](https://www.npmjs.com/package/three)) | Browser 3D scenes captured with Playwright (turntables, product spins, isometric explainers). |
| FFmpeg filters | as above | VFX presets: zoom punch-in (`zoompan`), speed ramps (`setpts`), LUT grading (`lut3d`), glitch (`rgbashift`, `noise`), freeze frame (`tpad`), blur-fill vertical (`boxblur` + `overlay`), light leaks via blend. |
| TRELLIS (image to 3D) | MIT ([HF](https://huggingface.co/microsoft/TRELLIS-image-large)) | Optional concept-only meshes; never presented as real builds. |
| Hunyuan3D-2 | Tencent Hunyuan Community licence ([HF](https://huggingface.co/tencent/Hunyuan3D-2)) | Avoid; custom licence with territory limits. |
| Wan2.1 T2V 1.3B | Apache-2.0 ([HF](https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B)) | Optional AI b-roll; realistic output needs disclosure. |

### 4.6 Memes

- Meme generator code is easy to license (memegen is MIT, [PyPI](https://pypi.org/project/memegen/)); the template images are the problem. Popular templates are photos or film stills owned by someone.
- In *Griner v. King* (8th Cir. 2024) a campaign's use of the "Success Kid" photo in a fundraising post was found not to be fair use; damages were the US$750 statutory minimum, but the photographer had licensed the same image to Coca-Cola and Microsoft, which shows licensing is the expected route for commercial use ([T] [Plagiarism Today](https://www.plagiarismtoday.com/2024/06/11/success-kid-copyright-fair-use-and-memes/); [O] [US Copyright Office fair use summary](https://www.copyright.gov/fair-use/summaries/Griner-v-King-104-F-4th-1-8th-Cir-2024.pdf)).
- India: section 52(1)(a) fair dealing covers private use, research, criticism or review and news reporting; there is "no specific provision for parody or satire", and whether meme frames count as criticism is an open question ([T] [Asia IP](https://asiaiplaw.com/sector/copyright/memes-fair-dealing-and-limitations-on-indias-listed-exceptions)).
- **House rule [S]:** memes use (1) original templates the brand owns, shot from its own footage and staff (with model release), (2) CC0 or public-domain images with a recorded source URL, or (3) licensed stock with the licence ID stored. No film stills, celebrity photos, sports broadcast frames or other brands' logos. Every meme asset gets a rights record before it can enter the queue.

### 4.7 Music and sound

- YouTube Audio Library tracks under the standard licence need no attribution, can be monetised and will not get Content ID claims; Creative Commons tracks need credit in the description ([O] [YouTube Help 3376882](https://support.google.com/youtube/answer/3376882?hl=en)). The page does not grant use off YouTube, so treat Audio Library tracks as YouTube-only.
- Meta's main music catalogue is for personal, non-commercial use; business accounts should use the Meta Sound Collection (over 14,000 tracks cleared for commercial Reels and Stories); a track going viral does not clear it for brand use ([T] [Epidemic Sound guide](https://www.epidemicsound.com/blog/brands-using-music-on-social-media/)).
- Generative music: MusicGen weights are CC-BY-NC-4.0 ([HF](https://huggingface.co/facebook/musicgen-small)) and Stable Audio Open uses a Stability community licence ([HF](https://huggingface.co/stabilityai/stable-audio-open-1.0)); neither is a default. YouTube requires disclosure when AI-generated music is the main focus of a video (section 5.3).

### 4.8 Analysis, text and moderation

| Tool | Licence | Use |
|---|---|---|
| scikit-learn, statsmodels | BSD-3 | Posting-time models, trend regression, A/B significance |
| plotly + kaleido | MIT | Charts in the 360 report (static PNG via kaleido) |
| KeyBERT | MIT | Keyword extraction for titles and SOSEO |
| YAKE | LGPL/GPL metadata mismatch on PyPI | Avoid |
| textstat | MIT | Readability check on captions |
| detoxify (and `unitary/toxic-bert`, Apache-2.0) | Apache-2.0 | Toxicity triage of incoming comments |
| better-profanity | MIT | Fast profanity pre-filter |
| langdetect | MIT/Apache | Route comments by language (Hindi, Kannada, English) |
| indic-nlp-library, ai4bharat-transliteration | MIT | Hinglish and Indic transliteration in replies and captions |
| pytrends | Apache-2.0, but scrapes Google Trends without an official API | Do not use; the brief uses the official Google Trends RSS |
| yt-dlp | Unlicense | Do not use to download other people's content (platform terms and copyright); not a dependency |

---

## 5. Ethics and platform policies the system must respect

### 5.1 No fake engagement, bots or follow-for-follow

- **YouTube fake engagement policy:** nothing that "artificially increases the number of views, likes, comments or other metrics"; no content that exists only to incentivise engagement; no sub4sub; methods used by anyone you hire count against your channel ([O] [policy 3399767](https://support.google.com/youtube/answer/3399767?hl=en-GB)).
- **YouTube spam, deceptive practices and scams:** bans maliciously misleading titles, thumbnails or descriptions; "using automated tools or AI to churn out high volumes of similar content with minimal changes"; high-volume repetitive comments; rewards for likes, views or subscribers; reposting others' material "without adding anything of your own". Penalties run from demonetisation to termination; three strikes in 90 days may terminate a channel ([O] [policy 2801973](https://support.google.com/youtube/answer/2801973?hl=en-GB)).
- **YouTube inauthentic content (YPP, 15 July 2025):** "repetitious content" renamed "inauthentic content": mass-produced or repetitive videos such as templated, auto-generated or near-identical uploads; AI tools are allowed if the content meets monetisation rules and realistic synthetic content is disclosed ([T] [Search Engine Journal](https://www.searchenginejournal.com/youtube-clarifies-monetization-update-targeting-spam-not-reaction-channels/550123/)).
- **X automation rules:** no duplicate or substantially similar posts on one or several accounts; no automated posting about trending topics; no automated likes; no bulk follow or unfollow; automated replies only to users who opted in, one per interaction, never from keyword searches; AI reply bots need X's written approval ([O] [X automation rules](https://help.x.com/en/rules-and-policies/x-automation)).
- **LinkedIn:** engagement pods not allowed; automated comments from extensions, scripts or tools may be hidden and accounts restricted ([O] [LinkedIn, Mar 2026](https://news.linkedin.com/2026/authentic-content-and-conversations)).
- **Instagram:** apps offering likes and followers break Community Standards ([O] [Instagram Help](https://help.instagram.com/263751177667145); [O] [Reducing inauthentic activity](https://about.instagram.com/blog/announcements/reducing-inauthentic-activity-on-instagram/)).
- **Meta engagement bait:** demoted (section 2.3).

Consequences for PostPilot [S]: no liking, following, unfollowing, auto-DM or auto-comment features at all; comment replies are drafts that a human approves; no "comment X to get the link" calls to action; no cross-account duplicate posting on X; no buying or swapping engagement; no posting "about trending topics" on X by automation (trend-led X posts go through human approval like everything else).

### 5.2 Originality and repurposing

- Instagram makes mostly-reposting accounts non-recommendable, judged over about a month (April 2026); Facebook demotes and demonetises unoriginal reposts (July 2025); YouTube's spam policy bans scraped content (sections 2.2, 2.3, 5.1).
- Repurposing one master video into ten assets is allowed when each asset is re-edited for the platform (new hook, new crop, new captions, new voice or commentary). Re-posting the same file everywhere unchanged is the pattern that gets punished.
- The `imagehash`-based duplicate check (section 4.1) blocks posting a near-identical visual twice on one account within 30 days [S].

### 5.3 AI disclosure

- **YouTube.** Creators must disclose realistic AI-generated or altered content: a real person appearing to say or do something they did not, altered footage of real events or places, realistic scenes that never happened, AI music as the main focus. No disclosure needed for unrealistic content (fantasy animation), aesthetic edits (colour, beauty filters, background blur), production help (AI scripts, thumbnails, titles, captions, ideas), enhancements (upscaling, audio repair, cloning one's own voice for voice-over), or gameplay. Disclosure alone does not limit reach; consistent non-disclosure may bring a forced label, removal or YPP suspension ([O] [YouTube Help 14328491](https://support.google.com/youtube/answer/14328491?hl=en-IN)). The Data API field is `status.containsSyntheticMedia`, already on `PostDraft`.
- **Meta.** "Made with AI" became "AI info" in July 2024; detection relies on C2PA and IPTC metadata, so even AI-assisted edits (for example generative fill) can trigger the label ([T] [TechCrunch](https://techcrunch.com/2024/07/01/meta-changes-its-label-from-made-with-ai-to-ai-info-to-indicate-use-of-ai-in-photos)). From 2 December 2026 Instagram requires a disclosure on realistic AI content that "could be mistaken for an authentic photo"; unlabelled realistic AI posts lose recommendation eligibility and repeat offenders' profiles lose it entirely; creators are warned before publishing if files carry AI signals; a "Captured with a camera" label marks lightly edited real footage; Facebook Pages posting AI-generated people must carry an "AI-generated Page" label ([T] [TechCrunch](https://techcrunch.com/2026/12/02/instagram-cracks-down-on-undisclosed-realistic-ai-generated-content/)). Keep C2PA metadata intact on real camera footage so it can earn the camera label; never strip provenance metadata.
- **India IT Rules amendment on synthetically generated information (SGI).** Notified 10 February 2026, in force 20 February 2026. SGI is audio, visual or audio-visual content artificially created or altered so it appears real. Intermediaries must label permitted SGI prominently (visual label, audio prefix, metadata where feasible) and must not allow labels or metadata to be removed; significant social media intermediaries must ask users to declare synthetic content before publishing and verify the declaration. Routine editing (colour, noise reduction, compression), accessibility, translation and subtitles that do not materially change the content are excluded ([T] [Chambers summary](https://chambers.com/articles/who-must-label-ai-content-in-india-it-rules-2026); [T] [Business Today](https://www.businesstoday.in/technology/story/govt-tightens-rules-on-ai-generated-content-mandates-labels-and-faster-takedowns-515505-2026-02-10)). The labelling duty sits with platforms, but platforms will ask PostPilot users to declare; the system must answer truthfully.
- **House rule [S]:** every asset carries an `ai_usage` record (none / assistive / synthetic-realistic / synthetic-unrealistic). `synthetic-realistic` forces `contains_synthetic_media=True` on YouTube, the AI label on Instagram and Facebook (set by the human in-app if the API cannot), and a visible "AI-generated visual" note in LinkedIn and X captions. AI concept renders of installations that were never built must say "concept render" on screen.

### 5.4 Copyright and music rights

- Content ID scans for music; a popular track can be claimed even when the uploader believes they have rights ([T] [Epidemic Sound](https://www.epidemicsound.com/blog/brands-using-music-on-social-media/)).
- Use YouTube Audio Library on YouTube, Meta Sound Collection on Instagram and Facebook, or a paid licence covering all platforms. Store the licence reference with every asset.
- Brand footage of client installations: confirm the client allows publication before posting (agency NDAs are common in events) [S].

### 5.5 India's IT Rules (user side)

- Users must not post content that is unlawful, impersonating or deceptive under Rule 3(1)(b); intermediaries must remind users of this at least every three months ([T] [Chambers](https://chambers.com/articles/who-must-label-ai-content-in-india-it-rules-2026)).
- **DPDP.** The Digital Personal Data Protection Rules 2025 were notified in November 2025 with obligations phased in over 12 to 18 months; penalties under the Act reach ₹250 crore per breach ([T] [YourStory](https://yourstory.com/2025/11/digital-personal-data-protection-dpdp-rules-2025-rollout-over-18-months); [O] [PIB document](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf)). PostPilot stores commenter names and messages when it drafts replies; it keeps them local, minimal and deletable, and never exports them [S].

### 5.6 ASCI influencer and advertising disclosure

- Material connection includes money, free or discounted products (even unsolicited), gifts, trips, barters, awards and family or employment ties ([O] [ASCI Influencer Guidelines](https://www.ascionline.in/social/wp-content/uploads/2025/04/ASCI-Influencer-Guidelines.pdf)).
- Accepted labels: Advertisement, Ad, Sponsored, Collaboration, Partnership, Employee, Free gift, Affiliate, Instagram "Paid Partnership", YouTube "Includes Paid Promotion". Labels must be upfront, not in bios, at the end, behind "more" or buried among hashtags. On image or video-only posts the label is superimposed on the visual.
- Video label duration: up to 15 s, at least 3 s; over 15 s and under 2 min, one third of the length; 2 min or longer, the whole section where the brand is mentioned.
- Virtual (computer-generated) influencers must also disclose that viewers are not interacting with a real human.
- Advertiser and influencer share responsibility; influencers should check the advertiser can substantiate claims.
- PostPilot impact [S]: employees posting about their employer need the "Employee" label; collaborations with agencies or creators need "Collaboration" or "Partnership"; client-paid content needs "Ad"; any AI presenter is a virtual influencer and must say so.

### 5.7 API limits as guardrails

- Instagram: plan for 50 API posts per 24 h ([O] docs above).
- LinkedIn: daily app and member limits, midnight UTC reset ([O]).
- X: pay-per-use, $0.015 per post, $0.20 with a URL ([O]).
- YouTube: uploads from unverified API projects stay private until Google's compliance audit passes ([YouTube Help](https://support.google.com/youtube/answer/7300965), [videos.insert](https://developers.google.com/youtube/v3/docs/videos/insert)).

---

## 6. What this means for PostPilot

Requirements carried into `docs/crew-spec.md` and the new modules:

| # | Requirement | Driven by |
|---|---|---|
| R1 | Human approval before every publish and every comment reply; auto-approve off by default | 5.1 |
| R2 | No like, follow, unfollow, DM or auto-comment features | 5.1 |
| R3 | `ai_usage` field per asset; realistic synthetic sets `contains_synthetic_media` and platform labels | 5.3 |
| R4 | Rights ledger for every image, clip, music track, voice and meme template; queue refuses assets without a rights record | 4.2, 4.6, 4.7, 5.4 |
| R5 | Voice allowlist; non-commercial Piper voices, XTTS-v2 and F5-TTS blocked | 4.2 |
| R6 | Piper and Blender only as subprocesses; Blender scripts in a GPL-licensed folder | 4.2, 4.5 |
| R7 | Originality check: platform re-edit required for each repurposed asset; perceptual-hash duplicate block | 5.2 |
| R8 | YouTube packaging: three title and three thumbnail variants for Test and Compare; winner judged on watch time | 2.1 |
| R9 | Analytics normalised per platform: engaged views (Shorts), sends per reach and likes per reach (Instagram), CTR from Reporting API, 90-day comparison windows | 2.1, 2.2 |
| R10 | Hashtag caps: Instagram 5 (platform limit), Facebook 5 (Meta tip), LinkedIn 3 (Buffer advice), X 2 (house rule) | 2.2, 2.3, 2.4 |
| R11 | Posting-time optimiser seeded with Buffer priors, replaced by own data after 8 weeks | 3.5 |
| R12 | ASCI label insertion and on-screen label duration rules for paid or employee content | 5.6 |
| R13 | Engagement-bait linter for captions ("comment YES", "tag a friend", "share if") | 2.3, 2.4 |
| R14 | Link handling on X: link goes in a reply by default | 2.5 |
| R15 | Local-only storage of commenter data, deletable, never exported | 5.5 |
