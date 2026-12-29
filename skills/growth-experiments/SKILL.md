---
name: growth-experiments
description: Design, run and read out growth experiments - one hypothesis, one metric, a minimum sample and an end date - using native platform tests first (YouTube Test and Compare, Instagram Trial Reels), the PostPilot experiment log and two-proportion tests, and turn results into learnings with evidence.
---

# Growth experiments

Growth comes from tested changes, not from tactics that break platform rules. The crew runs about 80% proven formats and 20% experiments, the split Paddy Galloway recommends for creators ([Colin and Samir](https://www.colinandsamir.com/resources/the-new-rules-of-youtube-from-paddy-galloway)).

## When to use

- Wednesday experiment check and Friday learnings.
- Any time someone says "I think X works better": turn the opinion into a test.
- Before changing a format for good.

## Inputs

- Analytics (own baselines), `learnings.yaml` rules marked `test`, calendar slots marked experiment.

## Steps

1. **Write the hypothesis** as a falsifiable sentence: "Opening Reels on the mechanism in motion, instead of the logo, raises average watch time."
2. **Pick one primary metric** that the platform ranks on: average watch time or sends per reach (Instagram), watch time (YouTube Test and Compare picks on it, [Search Engine Journal](https://www.searchenginejournal.com/youtube-title-a-b-testing-rolls-out-globally-to-creators/562571/)), engaged views (Shorts), comments or engagement rate (LinkedIn).
3. **Use native tests first**:

| Test | Platform tool | Limits | Readout |
|---|---|---|---|
| Titles and thumbnails | YouTube Test and Compare | up to 3 variants, long-form, desktop, up to 2 weeks; no API ([help](https://support.google.com/youtube/answer/16391400)) | YouTube's winner by watch time |
| New Reel format | Instagram Trial Reels | shown to non-followers first; metrics after about 24 h; share to followers within 72 h ([Meta](https://about.fb.com/news/2024/12/trial-reels-try-content-non-followers-first-see-what-perfo/)) | Compare with own Reel median |
| Hook, caption, posting time | Split across posts | at least 5 posts per arm | Two-proportion test or median comparison |

4. **Size the sample** before starting. For rate metrics:

```bash
python - <<'EOF'
from postpilot.growth.experiments import sample_size_per_variant
print(sample_size_per_variant(base_rate=0.04, min_lift=0.10))   # impressions per arm for a 10% lift on 4%
EOF
```

   If the number is out of reach for the account's size, test a bigger change or use the platform's native test.
5. **Register** in the log (`~/.postpilot/experiments.json`):

```bash
python - <<'EOF'
from postpilot.growth.experiments import Experiment, ExperimentLog, Variant
from postpilot.models import Platform
log = ExperimentLog()
exp = log.add(Experiment(name="Reel opening: motion vs logo", kind="hook", platform=Platform.INSTAGRAM,
                         metric="3 s hold (viewers past 3 s / plays)",
                         hypothesis="Motion-first openings hold more viewers past 3 s",
                         variants=[Variant(name="logo_first"), Variant(name="motion_first")]))
print(exp.id)
EOF
```

6. **Limit concurrency**: at most 2 live experiments per platform, and never two that touch the same variable.
7. **Run to the end date.** Do not stop early because one arm looks good on day two.
8. **Record and analyse**: `log.record(exp_id, variant, impressions, conversions)` then `log.analyze(exp_id)` (two-proportion z-test; reports lift, p-value and whether there is enough data). `log.conclude(exp_id, notes=...)` picks the winner only when the result is significant with enough data.
9. **Write the learning** (with `head-of-social`):

```yaml
- id: L-2027-01-03
  rule: "Kinetic reveal in first 1 s beats logo-first intro on Reels"
  evidence: "avg watch time 6.1 s vs 3.4 s, n=8 vs 7 posts, weeks 1-2; p=0.03"
  status: keep        # keep | test | drop
  applies_to: [shortform-lead, video-editor, copy-chief]
  review_on: 2027-02-01
```

   "No difference" is a result too: record it and drop or re-test the idea.
10. **Collaborations and paid**: propose real partners (Collab posts, co-hosted videos) with the ASCI label where a material connection exists ([ASCI guidelines](https://www.ascionline.in/social/wp-content/uploads/2025/04/ASCI-Influencer-Guidelines.pdf)). Paid boosts go to the human as a recommendation with budget, audience and success metric; agents never spend.

## Output format (Wednesday status)

```markdown
| id | name | platform | metric | arms (n) | days left | status |
| 7c2e19a0b4 | Reel opening: motion vs logo | instagram | 3 s hold | logo 4 / motion 5 | 3 | running |
| TC-0118a | Title angle | youtube | watch time (Test and Compare) | 3 | 9 | running |
```

## Checks

- [ ] Hypothesis, primary metric, minimum sample and end date written before launch.
- [ ] Native platform test used where one exists.
- [ ] At most 2 live experiments per platform.
- [ ] Result reported with effect size and sample; "no difference" recorded.
- [ ] No test of misleading titles or thumbnails; no undisclosed AI arm.
- [ ] No giveaways for engagement, follow-for-follow, sub4sub, pods or bought views.

## Sources

- `docs/research.md` sections 2.1 (Test and Compare), 2.2 (Trial Reels), 3.1 (80/20), 3.5 (timing priors), 5.1 (fake engagement policies), 5.6 (ASCI).
- YouTube fake engagement policy: [policy 3399767](https://support.google.com/youtube/answer/3399767?hl=en-GB).
