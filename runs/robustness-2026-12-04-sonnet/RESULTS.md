# Builder robustness settings (Sonnet 5.5, 2026-12-04)

Which builder settings make the model-built game more stable on the same text?
Answers Jonas's three questions (temperature, reasoning effort, system prompt with
few-shot examples).

- Model: `us.anthropic.claude-sonnet-5-5`; base config `configs/default.yaml`
  (n_runs 3, 6 actions per side, effort medium).
- Facts held fixed: `runs/model-build-2026-12-01-sonnet/<sim>/stability-inputs`.
- 4 same-text builds per condition (seed + 100r), compared pairwise by
  `scripts/builder_stability.py` (align_tau 0.8).
- One setting changed at a time; `<condition>/config.yaml` is the exact config.
- Run: `.venv/bin/python scripts/robustness_experiment.py --cap 70`.

Temperature is not a condition: the HUIT Bedrock gateway rejects it
("temperature: Extra inputs are not permitted") for Sonnet 4.5, 4.6, 5, 5.5 and
Opus 5.5, and anthropic SDK 2.0 has no such argument.

## Results

Regret: loss in normalised utility (0-1) from playing another build's top plan
(lower is better). Overlaps: Jaccard of aligned sets (higher is better).

| Condition | Regret S2 / S5 | Action overlap | Action label sim. | Goal overlap | Red-line overlap | Top-plan overlap | Cost |
|---|---|---|---|---|---|---|---|
| baseline (medium effort) | 0.17 / 0.62 | 0.26 / 0.24 | 0.79 / 0.76 | 0.50 / 0.33 | 0.67 / 0.36 | 0.26 / 0.25 | $0 (cache) |
| system-prompt (`game_system_v1.md`) | 0.14 / 0.36 | 0.33 / 0.38 | 0.83 / 0.80 | 0.47 / 0.49 | 0.17 / 0.06 | 0.17 / 0.12 | $11.31 |
| system-prompt-v2 (`game_system.md`, red-line example rewritten) | 0.39 / 0.29 | 0.40 / 0.43 | 0.84 / 0.83 | 0.37 / 0.45 | 0.50 / 1.00 | 0.24 / 0.10 | $11.49 |
| effort-low | 0.14 / 0.63 | 0.28 / 0.19 | 0.78 / 0.74 | 0.42 / 0.35 | 0.33 / 0.28 | 0.12 / 0.18 | $11.28 |
| effort-high | 0.25 / 0.73 | 0.19 / 0.19 | 0.76 / 0.74 | 0.41 / 0.34 | 0.75 / 0.14 | 0.21 / 0.18 | $12.39* |
| action-vote-2 (`action_min_runs: 2`) | 0.40 / 0.46 | 0.28 / 0.30 | 0.80 / 0.78 | 0.49 / 0.33 | 0.17 / 0.56 | 0.21 / 0.24 | $2.87 |

Total spend: $37.85 for the first five conditions, $11.49 for system-prompt-v2 (gateway balance before and after). *The Sim 5 high-effort run took three attempts; `summary.json` records only the last ($1.43), the rest is the difference from the total.

## Reading

- The system prompt with graded worked examples is the only setting that clearly
  helps (Sim 5 regret 0.62 -> 0.36, action overlap 0.24 -> 0.38), but red lines
  become much less consistent (0.67 -> 0.17, 0.36 -> 0.06). The red-line worked
  example is the first thing to revise.
- system-prompt-v2 rewrites that example (work from the role-card passage to the one
  action that does what it names). Red lines: Sim 5 1.00, Sim 2 0.50. Highest action
  overlap of any setting (0.40 / 0.43), lowest Sim 5 regret (0.29), but Sim 2 regret
  rose to 0.39. Run log: `run.v2.log`.
- Higher effort makes builds less consistent on both sims; low effort is about
  the same as medium.
- Requiring an action in 2 of 3 runs helps Sim 5 a little and hurts Sim 2 badly.
- 4 builds x 2 sims: differences of about 0.05 are within noise.

## Files

- `summary.json`: all metrics per condition and sim, with `spent`.
- `<condition>/config.yaml`, `<condition>/<sim>/stability.json`.
- `run.log`: first pass (high effort on Sim 5 failed on a network error);
  `run.part2.log` (failed again), `run.part3.log` (completed, from cache plus
  the missing calls).
