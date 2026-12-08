"""Replay Experiment 4 through the model-based builder.

Uses the accepted fact rewrites and fact-order shuffles already saved in the
2026-11-29 Sonnet benchmark. Does not re-extract or generate new paraphrases.
Same-text builds already in runs/model-build-2026-12-01-sonnet are the control
and are not rebuilt. Noise copies and document re-extractions are not in this run.

Every perturbed reading uses the baseline seed, so it is not a fresh sample.
Order shuffles are built first, then fact rewrites, until --cap dollars of
Bedrock spend.

    .venv-engines/bin/python scripts/experiment4_model.py --yes --cap 250
"""

import argparse
import json
import os
import random
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# This process only. .env stays on the OpenAI gateway for the app.
os.environ["HUIT_PROVIDER"] = "bedrock"

import yaml  # noqa: E402

from negotiator.game import builder, lines  # noqa: E402
from negotiator.llm import gateway_remaining  # noqa: E402

BENCH = ROOT / "runs/benchmark-2026-11-29-sonnet"
PACKS = ("sim1", "sim2", "sim3", "sim4", "sim5")
GAME_MODEL = "us.anthropic.claude-sonnet-5-5"


def builder_facts(facts, package):
    title = {s["id"]: s["title"] for s in package["sources"]}
    out = []
    for fact in facts:
        text = fact["text"]
        extra = [c for c in fact.get("conditions") or [] if builder.normalise(c) not in builder.normalise(text)]
        if extra:
            text += " Conditions: " + "; ".join(extra) + "."
        out.append({"id": fact["id"], "source": title[fact["sourceId"]], "text": text, "verified": True})
    return out


def reading(package):
    facts = builder_facts(package["facts"], package)
    card = next((s for s in package["sources"] if s.get("category") == "role_card"), None)
    rolecard = {"id": card["title"], "text": card["text"]} if card else {"id": "no role card", "text": ""}
    parties = package["parties"]
    return facts, {"us": parties["us"], "opp": parties["opponent"]}, rolecard


def accepted(fact_job):
    rows = []
    for variant in fact_job["result"]["variants"]:
        if variant["outcome"] not in ("stable", "sensitive", "changed"):
            continue
        validation = json.loads(variant["validation"]) if isinstance(variant["validation"], str) else variant["validation"]
        rows.append({"id": variant["id"], "factId": variant["factId"], "text": variant["text"],
                     "level": validation["level"], "d_emb": validation["d_emb"]})
    return rows


def jobs_for(sim, package, fact_job, cfg):
    facts, players, rolecard = reading(package)
    known = {f["id"] for f in facts}
    order_jobs, fact_jobs = [], []
    for seed in range(20):
        shuffled = facts.copy()
        random.Random(seed).shuffle(shuffled)
        order_jobs.append({"sim": sim, "kind": "order", "name": f"{seed:02d}", "seed": cfg["seed"],
                           "facts": shuffled, "players": players, "rolecard": rolecard, "shuffle": seed})
    for row in accepted(fact_job):
        if row["factId"] not in known:
            continue
        swapped = [{**f, "text": row["text"]} if f["id"] == row["factId"] else f for f in facts]
        fact_jobs.append({"sim": sim, "kind": "fact", "name": row["id"], "seed": cfg["seed"],
                          "facts": swapped, "players": players, "rolecard": rolecard,
                          "factId": row["factId"], "level": row["level"], "d_emb": row["d_emb"]})
    return order_jobs, fact_jobs


def build(job, cfg):
    built = builder.build(job["facts"], job["players"], job["rolecard"], {**cfg, "seed": job["seed"]})
    plans = lines.solve_within_lines(built, job["players"])
    game = built["game"]
    keep = ("goals", "forbiddenActions", "batna", "bottomLine", "redLines", "model",
            "opponentReadings", "maxOffers", "maxActionsPerSide")
    strategies = [{k: s.get(k) for k in ("id", "title", "opening", "fallback", "actionIds", "steps",
                                         "meanScore", "worstScore")} for s in plans.get("strategies") or []]
    meta = {k: job[k] for k in ("sim", "kind", "name", "seed", "factId", "level", "d_emb", "shuffle") if k in job}
    return {**meta, "actions": built["actions"], "game": {k: game[k] for k in keep if k in game},
            "strategies": strategies, "rejected": len(plans.get("rejected") or [])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", default=BENCH)
    ap.add_argument("--out", default=ROOT / "runs/experiment4-model-sonnet")
    ap.add_argument("--cap", type=float, default=250.0)
    ap.add_argument("--game-model", default=GAME_MODEL)
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args()
    cfg = yaml.safe_load((ROOT / "configs" / "default.yaml").read_text())
    cfg["game"]["model"] = args.game_model
    bench, out = Path(args.bench), Path(args.out)
    order_jobs, fact_jobs = [], []
    for sim in PACKS:
        package = json.loads((bench / sim / "package.json").read_text())
        fact_job = json.loads((bench / sim / "fact_job.json").read_text())
        order, facts = jobs_for(sim, package, fact_job, cfg)
        order_jobs += order
        fact_jobs += facts
    planned = order_jobs + fact_jobs
    pending = [job for job in planned if not (out / job["sim"] / job["kind"] / f"{job['name']}.json").exists()]
    print(f"{len(order_jobs)} shuffles, {len(fact_jobs)} fact rewrites, {len(pending)} not yet built", flush=True)
    print(f"model {args.game_model}; Bedrock remaining ${gateway_remaining()}", flush=True)
    if not args.yes:
        print("Plan only. Add --yes to build.")
        return
    out.mkdir(parents=True, exist_ok=True)
    start = gateway_remaining()
    summary = {"started": time.strftime("%Y-%m-%d %H:%M"), "model": args.game_model,
               "builder": "negotiator.game.builder", "bench": str(bench),
               "remaining_before": start, "cap": args.cap,
               "shuffles": len(order_jobs), "fact_rewrites": len(fact_jobs), "built": []}
    for job in pending:
        remaining = gateway_remaining()
        spent = None if start is None or remaining is None else round(start - remaining, 2)
        print(f"  spend ${spent} / ${args.cap:.2f} before {job['sim']} {job['kind']} {job['name']}", flush=True)
        if spent is not None and spent >= args.cap:
            summary["stopped"] = f"cap ${args.cap:.2f}"
            break
        try:
            record = build(job, cfg)
        except Exception:
            summary["stopped"] = "error"
            summary["error"] = traceback.format_exc()
            print(summary["error"], flush=True)
            break
        dest = out / job["sim"] / job["kind"] / f"{job['name']}.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(record, ensure_ascii=False))
        summary["built"].append({"sim": job["sim"], "kind": job["kind"], "name": job["name"],
                                  "actions": len(record["actions"]), "plans": len(record["strategies"]),
                                  "opening": (record["strategies"][0].get("opening") if record["strategies"] else None)})
        summary["spent"] = None if start is None or gateway_remaining() is None else round(start - gateway_remaining(), 2)
        (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
        print(f"    {job['sim']} {job['kind']} {job['name']}: {len(record['actions'])} actions, "
              f"{len(record['strategies'])} plans", flush=True)
    else:
        summary["stopped"] = "complete"
    summary["spent"] = None if start is None or gateway_remaining() is None else round(start - gateway_remaining(), 2)
    summary["remaining_after"] = gateway_remaining()
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps({k: summary[k] for k in ("stopped", "spent", "remaining_after", "model") if k in summary}, indent=1), flush=True)


if __name__ == "__main__":
    main()
