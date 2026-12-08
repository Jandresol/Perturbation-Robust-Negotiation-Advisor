Experiment 3: synthetic reference games and decision quality

The five JSON games are newly constructed replacement fixtures, not recovered
artifacts from the earlier report and not derived from the simulation packages.
Their utilities, constraints, opponent rule and exhaustive optima were frozen
before collecting recommendations. solutions.json contains the exact optima.

The completed run used Opus 5.5 and the model-based builder: five games, four
texts per game (original/light/moderate/heavy), three pipeline runs per text.
The builder repeat parameter was three; canonical merges remained single calls.

Tracked results:
  runs/experiment3-20261206-force/
    Frozen configuration, provenance, source snapshots, paraphrases, filter
    records, 60 raw trial records, original scores, summary and report.
  runs/experiment3-h3-20261207/
    Blinded AI-review packets/responses, fixed rubric/protocol, action audit,
    secondary scores, sensitivity bounds, failure examples, report and LaTeX table.

The original cosine-based alignment scored 4/60 plans. Post-hoc review using
two separate Opus samples per game raised projection-score coverage to 33/60.
Five changed reworded openings had quality scores; all five were harmful.
Same-text sampling also produced a harmful change. Missingness, shared games,
and same-model AI scoring prevent a confirmed excess wording effect.
Read both reports and their denominators before quoting results.

Reproduce saved analyses without model calls, from the repository root:
  python scripts/experiment3.py --summarize
  python scripts/experiment3_h3.py analyze

Dependencies: requirements-engines.txt. The original local environment used
/tmp/experiment3-venv/bin/python; substitute your installed Python environment.
Validation and source snapshots describe the historical run. The H3 runner also
accepts archives relocated to another checkout, while verifying content hashes.

API caches, the extraction SQLite database and redundant pre-rescore backups
are intentionally not committed. The archived trial records include extractions,
builds, plans and action-match logs. Model-response review caches are omitted;
the ten saved review responses suffice for offline analysis.

Do not use --run to reproduce scores: it can make paid model requests. A fresh
study should use a separate output directory and cache scope. The completed H3
review is exploratory, not independent human validation or a preregistered test.
