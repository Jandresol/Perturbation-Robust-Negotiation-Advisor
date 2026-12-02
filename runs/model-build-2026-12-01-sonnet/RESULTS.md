# Model-built games on Sims 1–5, with repeat builds (Claude Sonnet 5.5, 2026-12-01)

**Question:** what game and plan does the model-based builder (`negotiator/game/builder.py`, Benac-style stages) produce for each simulation? And if it builds the *same text* several times, how much do the game and the advice change?

The second part matters for the rewording study. Any change in advice under rewording has to be larger than this same-text noise before we can blame the wording.

**Setup:**
- **Facts:** the facts extracted in the 2026-11-29 benchmark (`runs/benchmark-2026-11-29-sonnet`), so all builds start from the same facts.
- **Builder model:** Sonnet 5.5, everything else in `configs/default.yaml` unchanged. Each build makes 3 runs per extraction stage and keeps what a majority agree on. That gives at most 6 actions per side, 8 opponent samples and up to 3 offers.
- **Part 1** (`scripts/benchmark_sims.py --model-build`): one build per sim, $7.37.
- **Part 2** (`scripts/builder_stability.py --builds 4`): four builds per sim with different seeds, compared pairwise, $23.33.

## Headline

1. **The model builder fixes the one-sided games.** Every sim gets 6 actions per side. Sim 4 had 5 actions from the rule-based builder, all ours.
2. **Red lines from the role card work when they are there.** Sim 3's must-haves appear in every plan. In Sim 5, a plan that left out a must-have was rejected.
3. **The builder is not yet stable on the same text.**
   - Labels match about 0.73–0.79 by cosine. Benac et al. report 0.96 on their builder.
   - Only 16–28% of actions are the same action across two builds.
   - The top plans of two builds share only 10–26% of their content.
   - Playing another build's top plan costs us 0.17–0.62 of our 0–1 score.
4. **So same-text noise is large.** Any rewording result must be compared against these numbers, not against zero.
5. **Sim 5 needs an ethics review.** Some plans ask the Mayor to have police hold refugees in the municipal stadium and stop them leaving. The builder took this action from the documents, and no ethics review ran.

## Part 1: one build per sim

| Sim | Rule-based builder: actions | Model builder: actions (us / them) | Goals | Red lines found in the role card | Plans kept (rejected) | Top plan: worst case / average score |
|---|---|---|---|---|---|---|
| 1 Health for All vs. Tribal leaders | 12 | 12 (6 / 6) | 19 | none (no role card) | 3 (0) | 0.64 / 0.72 |
| 2 Camp Commander vs. Food Without Borders | 10 | 12 (6 / 6) | 25 | 1 forbidden: their hiring own distribution staff | 5 (0) | 0.35 / 0.57 |
| 3 Global Relief vs. Red Cross Alpha | 9 | 12 (6 / 6) | 17 | 2 required: work only through RC Alpha; stay neutral | 5 (0) | 0.20 / 0.42 |
| 4 Alpha Armed Forces vs. Mr. H's village | 5 (all ours) | 12 (6 / 6) | 23 | none | 5 (0) | 0.48 / 0.48 |
| 5 Border Authority vs. Mayor of Qiso | 7 | 12 (6 / 6) | 25 | 2 required: transfer within two weeks; track whereabouts | 4 (1) | 0.18 / 0.52 |

Scores are our value on a 0–1 scale, where 0 is the worst deal for us and 1 is the best. "Worst case" is the score against the least favourable of the 8 sampled readings of the opponent. The 6-per-side action count is a config cap, not something the builder decided.

## Part 2: same text, four builds

Each number is averaged over all pairs of the four builds.

| Measure | Sim 1 | Sim 2 | Sim 3 | Sim 4 | Sim 5 | Good value |
|---|---|---|---|---|---|---|
| Action label similarity | 0.78 | 0.79 | 0.74 | 0.77 | 0.76 | → 1 (Benac: 0.96) |
| Goal label similarity | 0.85 | 0.85 | 0.82 | 0.83 | 0.82 | → 1 |
| Same goals (Jaccard) | 0.46 | 0.50 | 0.39 | 0.41 | 0.33 | → 1 |
| Same actions (Jaccard) | 0.21 | 0.26 | 0.16 | 0.28 | 0.24 | → 1 |
| Same red lines (Jaccard) | 1.00\* | 0.67 | **0.08** | 1.00\* | 0.36 | → 1 |
| Change in our goal values | 0.08 | 0.04 | 0.06 | 0.08 | 0.10 | → 0 |
| Same top-plan outcome (Jaccard) | 0.20 | 0.26 | 0.13 | 0.10 | 0.25 | → 1 |
| **Regret** from using another build's top plan | 0.37 | **0.17** | 0.50 | 0.24 | **0.62** | → 0 |
| Goals per build | 19–23 | 22–28 | 17–20 | 22–24 | 20–25 | |

\* In Sims 1 and 4 no build found any red line, so they agree trivially.

For reference, the earlier Sim 2 run on **Opus 5.5** (`runs/stability-sim2/v2-nocap-n3`, slightly different facts) gave:

- action similarity 0.80
- goal Jaccard 0.51
- action Jaccard 0.29
- red-line Jaccard 0.51
- top-plan Jaccard 0.26
- regret 0.36

Sonnet's Sim 2 numbers are about the same, except regret, which is lower. Switching to Sonnet did not make the builder noticeably less stable.

## How to read the measures

- **Label similarity (action, goal).** For each label in one build, take the most similar label in the other build by sentence-embedding cosine, then average. This is the measure Benac et al. use. Around 0.75–0.85 means the builds talk about the same topics in different words or at different detail; it does not mean they are the same game.
- **Jaccard (goals, actions, red lines, top plan).** First, labels from different builds are matched as "the same item" when their cosine is ≥ 0.8. Jaccard is then shared items ÷ all items across the two builds. 1 means identical sets and 0 means nothing in common. An action Jaccard of 0.2 means only about a fifth of the actions in two builds are the same action. That is the biggest source of instability.
- **Change in our goal values.** For goals both builds share, this is how much our stance moved, as a fraction of the full stance range. A value of 0.04–0.10 means that **once two builds find the same goal, they value it almost the same.** The instability is in *which* goals and actions get picked, not in how they're valued.
- **Top-plan outcome Jaccard.** How much of the final deal (all actions committed) the two builds' best plans share.
- **Regret** is the number that matters most for advice. Take the top plan from build A and play it in build B's game. Regret is how much worse that is for us than build B's own top plan, on the 0–1 score scale, floored at 0. It is 0 if the plans are interchangeable. With 0.62 (Sim 5), following one build's advice can lose most of the value another build says is available. With 0.17 (Sim 2), the builds disagree about the plan but less is at stake.
- **Red-line Jaccard.** Whether the builds read the same red lines out of the role card. Sim 3 (0.08) is the warning sign. The role card says "Redlines: you must work only with Red Cross Alpha", yet the builds almost never agree on which action carries that red line. The quote is stable, but the action it gets tied to changes from build to build.

## What this means for the project

- **Builder noise is the main obstacle to any rewording claim.** On the same text, top plans share 10–26% of their content and regret is 0.17–0.62. A rewording study must use these same-text builds as its control (B2), with equal compute, as `scripts/compare_games.py` does.
- **The fixes are in action selection and red-line linking.**
  - **Matching:** one-to-one or NLI-based matching of actions across runs.
  - **Merging:** merging at offer level.
  - **More runs:** `n_runs` 5 instead of 3, for a firmer majority vote.
  - **Red lines:** tying each red line to an action deterministically from its quote.
  - Goal values are already stable.
- **Sim 2 is the most stable sim and Sim 5 the least.** Four builds per sim are too few to say why.

## Caveats

- Four builds per sim is a small sample, so treat second-decimal differences between sims as noise.
- One plan per build is compared (the top one). A build's 2nd or 3rd plan may be close to another build's top plan.
- Sim 4's sides (we play the AAF) were our choice. Sim 1 has no role card, so it has no red lines and our values come from the documents alone.
- The Sonnet builds are not the Opus builds `configs/default.yaml` normally uses. The one Sim 2 comparison above suggests similar stability, but that's a single sim.

## Figures

Made by `scripts/plot_sonnet_results.py` from the saved run files; no model calls. Each figure is also in `figures/` as a PDF.

![Actions per side, rule-based vs model builder](figures/builder_actions.png)

**Actions per side, rule-based vs model builder.** The rule-based builder gives one-sided games in Sims 2, 4 and 5 (one side has no actions), so its plan there is "walk away". The model builder gives both sides 6 actions. One consequence for the rewording benchmark: in those three sims a rewording can hardly change the rule-based plan, so their "0 plan changes" says little.

![Same-text agreement between builds](figures/stability.png)

**Same-text agreement between builds.** The part 2 measures as a heatmap; darker means the four builds agree more. The top two rows are high: the builds talk about the same things. The rows below are light: they pick different actions and different plans. Grey cells have no red lines to compare.

![Regret from using another build's top plan](figures/regret.png)

**Regret from using another build's top plan.** Lower is better. The dashed line is the earlier Opus 5.5 run on Sim 2 (slightly different facts).

![Part 1 top-plan scores](figures/top_plan_scores.png)

**Part 1: our score for each sim's top plan.** Worst case is against the least favourable sampled reading of the opponent. A long bar means the plan relies on reading the opponent right. In Sim 4 the two values are equal (0.48), so the dots overlap.

## Files

Everything is in `runs/model-build-2026-12-01-sonnet/`:

- `summary.json` and `run.log`: part 1.
- `stability.log`: part 2, with the spend before and after.
- `sim*/model_build.json`: the part 1 game, with actions, goals, red lines, plans and rejected plans.
- `sim*/stability/stability.json`: the part 2 measures.
- `sim*/stability-inputs/`: the facts, role card and party names given to the builder.
- `sim*/package.json` and `sim*/baseline.json`: the facts and the rule-based baseline game.

To re-run part 2 for one sim, use a copy of `configs/default.yaml` with `game.model: us.anthropic.claude-sonnet-5-5`:

```
.venv/bin/python scripts/builder_stability.py \
  --facts runs/model-build-2026-12-01-sonnet/sim2/stability-inputs/facts.jsonl \
  --rolecard runs/model-build-2026-12-01-sonnet/sim2/stability-inputs/Rolecard.txt \
  --us "Camp Commander" --opp "Food Without Borders" --builds 4 \
  --config <sonnet copy of default.yaml> --out runs/model-build-2026-12-01-sonnet/sim2/stability
```

Model responses are cached by prompt, model and seed, so re-running on the same machine makes no new paid calls.
