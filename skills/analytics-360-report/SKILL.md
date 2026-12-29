---
name: analytics-360-report
description: Build the weekly or monthly 360 report - pull metrics, normalise per platform, compare with the account's own 90-day median, cut cohorts (pillar, format, hook, length, slot, language), list top and bottom posts, experiments, community and compliance, and end with five actions tied to metrics. Also the daily anomaly note.
---

# 360 report

One honest page that tells the team what worked, what did not, and what to do next week. Every platform now ranks on satisfaction and intent rather than raw clicks, so the report measures watch time, sends and engaged views, not vanity totals.

## When to use

- Daily 07:30 IST: anomaly note (three lines).
- Friday 16:00 IST: weekly report.
- First working day of the month: monthly report with the 90-day comparison.

## Inputs

- `analytics_summary(platforms, days)` (MCP) or `postpilot analytics --days 28 --json`.
- Publish log: `queue_list(status="published")`.
- Calendar (pillar, format, hook pattern, slot per post), `experiments.json`, `replies_pending.json`, QA reports.

## Steps

1. **Pull** the period and the 90 days before it. Save raw pulls to `~/.postpilot/metrics/YYYY-MM-DD.json` with `pulled_at`.
2. **Join** each metric row to its calendar slot so every post carries pillar, format, hook pattern, length band, slot and language.
3. **Normalise per platform** (do not add Instagram views to YouTube views):

| Platform | Primary | Secondary | Source |
|---|---|---|---|
| YouTube long-form | CTR, average view duration, average view percentage, subscribers per 1,000 views | shares, likes, comments | Analytics API; CTR from Reporting API reach reports, a day or more behind ([docs](https://developers.google.com/youtube/reporting/v1/reports/channel_reports)) |
| YouTube Shorts | engaged views, average view percentage | subscribers gained, shares | Analytics API `engagedViews` ([metrics](https://developers.google.com/youtube/analytics/metrics)) |
| Instagram | average watch time, sends per reach, likes per reach | saves per reach, reach split | Media insights ([reference](https://developers.facebook.com/docs/instagram-platform/reference/instagram-media/insights)) |
| Facebook | views, average watch time, shares | reactions, comments | Page and video insights |
| LinkedIn | impressions, engagement rate, comments | clicks, follower growth | Organisation share statistics |
| X | impressions, engagements | profile and link clicks | X API (paid) |

   The engine reads all five platforms. When a permission or API plan is missing (Facebook `read_insights`, LinkedIn `r_organization_admin`, an X plan without timeline reads, LinkedIn personal profiles), the report notes say so: write that note, never an estimate.
4. **Baseline**: for each platform and primary metric, take the median of the last 90 days of posts (the engine computes it: `section.baseline`, `section.vs_baseline`). YouTube's Todd Beaupré advises comparing over 90 days or more because dips are normal ([Search Engine Journal](https://www.searchenginejournal.com/how-youtubes-recommendation-system-works-in-2025/538379/)). Mark a change only when it falls outside the baseline's normal spread (for example outside the 25th to 75th percentile band).
5. **Score posts** as a ratio to the platform median (1.0 = typical). Rank top 5 and bottom 5 across platforms on that ratio.
6. **Cohorts**: pillar, format, hook pattern, length band, slot, language. Fewer than 5 posts in a cohort: write "not enough data".
7. **Build the engine report** for the week-on-week view and charts:

```bash
python - <<'EOF'
import json, pathlib
from postpilot.analytics.report360 import PostMetric, build_report, write_report
rows = json.loads(pathlib.Path("posts_week02.json").read_text())
report = build_report([PostMetric.model_validate(r) for r in rows], days=7, top_n=5, tz_name="Asia/Kolkata")
print(write_report(report, pathlib.Path.home() / ".postpilot/reports", stem="week-02"))
EOF
```

   `build_report` compares with the previous period of equal length, adds the 90-day median baseline per platform (`baseline_days=90`) with outliers in `report.outliers` (exposure or engagement at 2x or more, or half or less, of the median), and a posting-time heatmap.
8. **Experiments**: live and finished, each with sample, effect size and decision (from `growth-lead`).
9. **Community**: comment volume, median time to first draft, leads logged, top three questions.
10. **Compliance**: items vetoed and why, disclosure counts by `ai_usage`, rights audit status.
11. **Five actions**, each tied to a metric and an owner: "Open every Reel on motion, not the logo (avg watch time 6.1 s vs 3.4 s, n=8 vs 7). Owner: shortform-lead."
12. **Write the learnings**: for each action backed by enough data, `learnings_add(rule, outcome, evidence, added_by="analytics-lead", evidence_links=[...], applies_to=[...])`. Outcome is `worked`, `did_not_work` or `mixed`; the evidence states numbers and sample sizes.

## Output format (`reports/week-NN.md`)

```markdown
# 360 report, week 02 (6 to 12 Jan 2027), Asia/Kolkata
Sources: YouTube Analytics API, Instagram media insights, Facebook video insights, LinkedIn share statistics, X API; pulled 2027-01-12 15:40. Missing: X link clicks (plan), noted by the engine.

## Headline
1. Instagram sends per reach 2.1% vs 90-day median 1.2%: the ring loop Reel was sent 410 times.
2. YouTube average view duration 3:12 vs median 2:20 on the build log; chapters added this week.
3. Shorts engaged views down 30% vs median; two of three Shorts opened on a logo.

## Platform table
| platform | metric | this week | 90-day median | change |
...
## Top 5 / bottom 5
## Cohorts (n per cohort)
## Experiments
## Community
## Compliance
## Five actions
```

## Daily anomaly note

```text
2027-01-13: Reel 0112-a avg watch time 9.4 s (3.1x median, n=1). Watch whether it holds at 7 d.
YouTube CTR not yet available for 0111-b (Reporting API lag).
No negative comment spikes.
```

## Checks

- [ ] Every number states source, date range and definition.
- [ ] Baselines are the account's own 90-day medians, never industry averages.
- [ ] Shorts judged on engaged views, not views (views count every start or replay since 31 March 2025, [TechCrunch](https://techcrunch.com/2025/03/26/youtube-is-changing-how-youtube-shorts-views-are-counted)).
- [ ] Cohorts under 5 posts say "not enough data".
- [ ] No cherry-picked windows; the period is fixed before looking at results.
- [ ] At most five actions, each with a metric and an owner.
- [ ] Data stays local; nothing sent to third-party analytics.

## Sources

- `docs/research.md` sections 2.1 to 2.5 (signals per platform) and 6 (R9: normalised analytics).
- `docs/crew-spec.md` section 9 (KPIs and report structure).
