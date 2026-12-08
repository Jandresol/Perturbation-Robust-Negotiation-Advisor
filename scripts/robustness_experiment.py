"""Which builder settings make the model-built game more stable on the same text?

    .venv/bin/python scripts/robustness_experiment.py --cap 70

One factor at a time from the 2026-12-01 Sonnet setup (configs/default.yaml with
game.model = Sonnet 5.5, effort medium). Each condition runs builder_stability.py
(4 same-text builds, compared pairwise) on the same extracted facts as that run.
The baseline condition is served from the model cache, so it costs nothing.

Temperature is not a condition: the HUIT Bedrock gateway rejects the parameter
("temperature: Extra inputs are not permitted") for every Claude model we tried.

Writes runs/robustness-2026-12-04-sonnet/<condition>/<sim>/stability.json, the
config each condition used, and summary.json. Stops before a run once spend
since the start passes --cap dollars.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from negotiator import llm  # noqa: E402

INPUTS = ROOT / "runs/model-build-2026-12-01-sonnet"
SIMS = {"sim2": ("Rolecard.txt", "Camp Commander", "Food Without Borders"),
        "sim5": ("Rolecard_ Officer from Border Authority.txt", "Officer of the Border Authority of Sitwan", "Mayor of Qiso")}
CONDITIONS = {
    "baseline": {},
    "effort-low": {"effort": "low"},
    "effort-high": {"effort": "high"},
    "system-prompt": {"system_prompt": "game_system_v1.md"},   # rigour instructions + graded worked examples
    "system-prompt-v2": {"system_prompt": "game_system.md"},   # v1 with the red-line example rewritten
    "action-vote-2": {"action_min_runs": 2},                 # an action must appear in 2 of 3 runs
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=ROOT / "runs/robustness-2026-12-04-sonnet", type=Path)
    ap.add_argument("--builds", type=int, default=4)
    ap.add_argument("--cap", type=float, default=70.0, help="stop once this many dollars are spent")
    ap.add_argument("--conditions", nargs="+", default=list(CONDITIONS))
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    base = yaml.safe_load((ROOT / "configs/default.yaml").read_text())
    base["game"]["model"] = "us.anthropic.claude-sonnet-5-5"
    start = llm.gateway_remaining()
    print(f"remaining at start: {start}", flush=True)
    old = args.out / "summary.json"
    summary = json.loads(old.read_text()) if old.exists() else {}
    for name in args.conditions:
        cfg = yaml.safe_load(yaml.safe_dump(base))
        cfg["game"].update(CONDITIONS[name])
        folder = args.out / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "config.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
        for sim, (card, us, opp) in SIMS.items():
            now = llm.gateway_remaining()
            if start is not None and now is not None and start - now > args.cap:
                print(f"stopping: spent {start - now:.2f} > cap {args.cap}", flush=True)
                break
            inputs = INPUTS / sim / "stability-inputs"
            subprocess.run([sys.executable, str(ROOT / "scripts/builder_stability.py"),
                            "--facts", str(inputs / "facts.jsonl"), "--rolecard", str(inputs / card),
                            "--us", us, "--opp", opp, "--builds", str(args.builds),
                            "--config", str(folder / "config.yaml"), "--out", str(folder / sim)], check=True)
            report = json.loads((folder / sim / "stability.json").read_text())["report"]
            after = llm.gateway_remaining()
            spent = None if now is None or after is None else round(now - after, 2)
            summary.setdefault(name, {})[sim] = {**report, "spent": spent}
            print(f"{name} {sim}: regret {report['top_plan_regret']:.3f}, action_jaccard "
                  f"{report['action_jaccard']:.3f}, spent {spent}", flush=True)
            (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
        else:
            continue
        break
    end = llm.gateway_remaining()
    print(f"remaining at end: {end}; spent {None if start is None or end is None else round(start - end, 2)}")


if __name__ == "__main__":
    main()
