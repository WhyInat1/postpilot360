---
name: content-calendar
description: Plan the weekly content calendar across YouTube, Instagram, Facebook, LinkedIn and X - slots per platform, pillar mix, 80/20 proven vs experiment split, best posting times in IST, India event dates, owners and due times - and export it as YAML and ICS. Use every Monday and when the plan changes mid-week.
---

# Content calendar

The calendar turns strategy into dated, owned slots. It is also the record the analytics team joins results to, so every slot carries pillar, format and hook pattern.

## When to use

Monday 10:00 IST weekly plan; mid-week when a trend, a client permission or a platform outage changes the plan.

## Inputs

- Pillars and target mix (`~/.postpilot/brand/pillars.yaml`).
- Scored ideas (`ideas.json`), trend digest, `learnings.yaml`.
- `platform_status` (only connected platforms get slots).
- History for timing (`metrics/*.json`) once there are enough posts.
- India and industry event dates (`~/.postpilot/brand/events.yaml`).

## Steps

1. **Check capacity**: how many items can the team really finish to the quality bar? The Creative Director caps production at 4 items a day. An empty slot beats a weak post.
2. **Set cadence per platform.** Starting cadence for an experiential B2B studio in India ([research §3.5](../../docs/research.md)), revisited after the first monthly report:

| Platform | Per week | Mix |
|---|---|---|
| YouTube | 1 long-form every two weeks + 3 Shorts | Shorts point to long-form |
| Instagram | 4 Reels + 1 carousel | 1 Trial Reel |
| Facebook | 3 Reels | Native captions, no links |
| LinkedIn | 3 posts | 1 document, 1 native video, 1 text insight |
| X | 1 per working day | Link in reply |

   YouTube says posting more Shorts does not help traction ([TechCrunch](https://techcrunch.com/2023/08/25/youtube-demystifies-the-shorts-algorithm-views-and-answers-other-creator-questions/)); India reach is concentrated on YouTube and Instagram, LinkedIn is the B2B channel and X is small ([DataReportal](https://datareportal.com/reports/digital-2026-india)).
3. **Balance pillars** within plus or minus 10 points of the target mix.
4. **Mark experiments**: at least 20% of slots, each with a one-line hypothesis (skill `growth-experiments`). Keep about 80% on proven formats.
5. **Add dated moments**: Republic Day, Holi, IPL season, Independence Day, Diwali, and industry events such as a national auto expo, India Energy Week and Global Fintech Fest. Only plan a moment where the brand has a true angle.
6. **Pick times** in Asia/Kolkata:

```bash
python - <<'EOF'
from postpilot.growth.timing import next_slots, default_slots
from postpilot.models import Platform
for p in [Platform.INSTAGRAM, Platform.LINKEDIN, Platform.YOUTUBE]:
    print(p.value, [s.label for s in default_slots(p, n=3)])
    print("next:", [d.isoformat() for d in next_slots(p, count=3)])
EOF
```

   Priors come from Buffer's 52-million-post analysis (Instagram 9 a.m. Thursday; LinkedIn 3 to 6 p.m. Wednesday to Sunday; X 9 a.m. Tuesday; Shorts 4 p.m. Friday; long-form 10 a.m. Sunday, [Buffer](https://buffer.com/resources/best-time-to-post-social-media)). The engine shrinks them toward the account's own data once it has enough posts. LinkedIn slots at 4 to 5 p.m. IST also land in the Gulf working day.
7. **Build and export**:

```bash
python - <<'EOF'
from datetime import date
from postpilot.config import postpilot_home
from postpilot.growth.calendar import plan_week, to_ics
from postpilot.models import Platform
cal = plan_week(["Ring reveal", "Load-in lessons", "Why kinetic beats flat LED", "Crew at 4 am"],
                start=date(2027, 1, 11),
                platforms=[Platform.YOUTUBE, Platform.INSTAGRAM, Platform.FACEBOOK, Platform.LINKEDIN, Platform.X],
                cadence={Platform.INSTAGRAM: 5, Platform.FACEBOOK: 3, Platform.LINKEDIN: 3,
                         Platform.YOUTUBE: 3, Platform.X: 5})
out = postpilot_home() / "calendar"; out.mkdir(parents=True, exist_ok=True)
(out / "week-02.json").write_text(cal.model_dump_json(indent=2))
(out / "week-02.ics").write_text(to_ics(cal))
EOF
```

   Then enrich each slot with pillar, owner, due time, experiment and trend risk in `week-02.yaml`.
8. **Assign owners and due times**: due at least 24 h before the slot for anything that needs QA and human approval.
9. **Check repurposing**: each master asset has its tree (skill `repurposing`), and no two slots use the same file.

## Output format (`calendar/week-NN.yaml`)

```yaml
week: 2027-W02
timezone: Asia/Kolkata
pillar_target: {work_showcase: 35, behind_the_mechanism: 25, ideas_experiments: 15, industry_insight: 15, people_culture: 10}
slots:
  - {at: "2027-01-12T16:00+05:30", platform: linkedin, format: document, pillar: behind_the_mechanism,
     idea: 0112-b, owner: linkedin-x-lead, due: "2027-01-11T17:00+05:30", experiment: "PDF vs native video", risk: low}
  - {at: "2027-01-14T09:00+05:30", platform: instagram, format: reel, pillar: work_showcase,
     idea: 0114-a, owner: shortform-lead, due: "2027-01-13T17:00+05:30", experiment: null, risk: low}
summary: {slots: 19, experiments: 4, pillar_actual: {work_showcase: 37, behind_the_mechanism: 26, ideas_experiments: 16, industry_insight: 11, people_culture: 10}}
```

## Checks

- [ ] Only connected platforms have slots.
- [ ] Every slot has time (IST), platform, format, pillar, owner and due time.
- [ ] Pillar mix within plus or minus 10 points of target.
- [ ] At least 20% experiment slots, each with a hypothesis.
- [ ] At most one slot depends on a trend rated risky.
- [ ] No asset scheduled unchanged on two platforms.
- [ ] Due times leave room for QA and human approval.

## Sources

- `docs/research.md` sections 3.1 (80/20), 3.5 (cadence and timing), 3.6 (India notes), 5.2 (originality).
