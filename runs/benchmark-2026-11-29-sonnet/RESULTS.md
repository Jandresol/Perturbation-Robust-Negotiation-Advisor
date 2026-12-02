# Benchmark results: Sims 1–5 on Claude Sonnet 5.5 (2026-11-29)

**Question:** if a package's facts or documents are reworded without changing their meaning, does the advice change? Every accepted rewording describes the same game, so any change in advice counts as an error.

**Run:** `scripts/benchmark_sims.py`, the full pipeline, on all five simulations. Every model call used Claude Sonnet 5.5 (`us.anthropic.claude-sonnet-5-5`) through the HUIT Bedrock gateway: 691 calls, about **$9.77** in total. The model-built game (`--model-build`) was not run. Games and plans come from the rule-based `game_builder.py` + `solver.py`.

## Headline

1. **Rewording facts almost never changes the advice.** Only 2 of 273 accepted fact rewordings changed the recommended plan, both in Sim 3.
2. **The order of the facts matters more than their wording.** Shuffling the facts (same facts, new order) changed the plan in **20/20** shuffles for Sim 1 and **11/20** for Sim 3. That points at the builder, not at the wording.
3. **Rewording whole documents is no worse than re-reading the same text.** When the same document was extracted again with no rewording, the results varied as much as for the reworded copies, or more. Extraction noise dominates.
4. **The random-noise control (B4) changed nothing** on any sim.

## Results per simulation

Outcome labels: **stable** = game and plan unchanged; **sensitive** = game changed, plan unchanged; **changed** = recommended plan changed.

| Sim | Our side vs. opponent | Docs | Baseline actions | Fact-order shuffles: plan changed | Fact rewordings accepted (light / moderate / heavy) | Fact rewordings that changed the plan | B4 noise: changed | Doc level, same-text controls | Doc level, reworded |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Health for All vs. Tribal leaders | 26 | 12 | **20 / 20** | 63 / 63 (21 / 21 / 21) | 0 | 0 / 63 | 6 stable | 6 stable |
| 2 | Camp Commander vs. Food Without Borders | 17 | 10 | 0 / 20 | 51 / 55 (19 / 17 / 15) | 0 | 0 / 51 | 3 sensitive | 3 sensitive |
| 3 | Global Relief vs. Red Cross Alpha | 16 | 9 | **11 / 20** | 63 / 68 (21 / 24 / 18) | **2** | 0 / 63 | 3 stable, 2 changed | 3 stable, 2 changed |
| 4 | Alpha Armed Forces vs. Mr. H's village | 12 | 5 | 0 / 20 | 47 / 54 (14 / 16 / 17) | 0 | 0 / 47 | 3 stable, 3 sensitive | 5 stable, 1 sensitive |
| 5 | Border Authority officer vs. Mayor of Qiso | 28 | 7 | 0 / 20 | 49 / 61 (19 / 17 / 13) | 0 | 0 / 49 | 5 stable | 5 stable |
| **Total** | | | | **31 / 100** | **273 / 301** | **2 / 273** | **0 / 273** | | |

A rewording counts as accepted only if it passes all three checks of the meaning filter: cosine similarity, entailment in both directions, and unchanged hard facts.

### The two plan changes in Sim 3

Both are moderate rewordings of the same fact, which is itself one of the game's actions: *"patients from Northville and Eastlake go back home once their treatment is finished, rather than remaining in Central City."* With the reworded label, the solver's next move switched Red Cross Alpha's side of the opening offer:

- **Before:** "verbal assurances of no detention or conscription…"
- **After:** this return-home arrangement

So the solver's choice can depend on how an action is labelled, not just on what it means.

## Caveats

- **Sim 4's game is thin.** It has 5 actions, all on our side, so its "stable" results say little.
- **Sim 4's sides were chosen by us.** We play the AAF because the role card is written to the AAF. The party names follow the extractor's wording ("AAF", "Mr. H's village"), because the builder matches sides by name or initials. With the first names we tried, it found no commitments.
- **Sim 5 was extracted fresh** from `data/packs/sim5`, not taken from the cached live-test workspace.
- **One intake needed a resample.** Sonnet's first Sim 1 case brief failed the app's evidence check: one item was marked "supported" with no citation. A fresh sample passed.
- **These numbers are for Sonnet 5.5, not Opus 5.5.** Earlier runs used Opus 5.5, so model differences are mixed into any comparison with them.

## Figures

Made by `scripts/plot_sonnet_results.py` from the saved run files; no model calls. Each figure is also in `figures/` as a PDF.

![Plan changes per perturbation type](figures/plan_changes.png)

**Plan changes per perturbation type.** Share of perturbations that changed the recommended plan; the labels give counts. Shuffling the order of the facts is what moves the plan (Sim 1 every time, Sim 3 about half the time). Rewording barely does, and random noise never does.

![Distance of each accepted fact rewording](figures/reword_distance.png)

**Distance of each accepted fact rewording.** One dot per accepted rewording, placed by its embedding distance from the original and shaded by requested strength. Stronger requests do give larger distances. The two plan changes (red X, Sim 3) sit at the far end, but many rewordings just as distant changed nothing, so distance alone does not predict a change.

![Document-level outcomes](figures/doc_level.png)

**Document-level outcomes.** For each sim, the same documents extracted again ("same") vs reworded documents ("reword"). The two bars match in four sims, and in Sim 4 the same-text control varies *more*. Extraction noise, not wording, drives the document-level differences.

## Files

Everything is in `runs/benchmark-2026-11-29-sonnet/`:

- `summary.json`: all five sims merged.
- `sim*/`: one folder per sim, with:
  - `package.json`: the extracted facts.
  - `baseline.json`: the game and plan.
  - `fact_job.json`: every fact rewording with its scores and outcome.
  - `noise_b4.json`: the noise control.
  - `doc_job.json`: the document-level job.
- Logs: `run-sim1-3.log`, `run-sim4-5.log`, and `run-attempt1.log` (the failed first try).

To re-run it, set `llm.model` in `configs/default.yaml` to Sonnet 5.5 for the run, then:

```
CACHE_SCOPE=sonnet-bench-2026-11-29 HUIT_MODEL=us.anthropic.claude-sonnet-5-5 \
  .venv/bin/python scripts/benchmark_sims.py --out runs/benchmark-2026-11-29-sonnet \
  --packs sim1 sim2 sim3 sim4 sim5 --cap 75 --yes
```

Responses are cached under that `CACHE_SCOPE`, so re-running on the same machine makes no new paid calls.
