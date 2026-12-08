"""Permutation tests: is the variation from rewording, or from a builder setting, larger than
the model-based builder's own run-to-run variation on unchanged facts?

    .venv/bin/python scripts/permutation_test.py rebuild    # Exp 5 builds from the model cache
    .venv/bin/python scripts/permutation_test.py analyze    # no model calls

Pairwise distances between two builds use the definitions of compare.stability_report, with
each pair aligned on its own in both orders (cosine >= compare.align_tau; see _pair):
    goal, action, top-plan distance = 1 - Jaccard of aligned goal / action / top-plan-outcome sets
    regret = mean of the two directions of compare's regret (score loss from playing the other
             build's top plan instead of one's own, floored at 0)

Rewording (runs/rewording-model-build-2026-12-08-sonnet): per package, 4 builds of the original
facts (O) and 3 builds of reworded facts (R).
    extra distance = mean D(o, r) over O x R  -  mean D(o, o') over pairs in O
Under H0 (builds are exchangeable: rewording adds nothing), every split of the 7 builds into
4 + 3 is equally likely. The test enumerates all 35 splits per package and all combinations
across packages (stratified), and pools by the mean over packages. One-sided p: share of splits
with extra distance >= observed. The minimum detectable effect is the 95th percentile of that
null distribution: the smallest pooled extra distance the design could call significant.

Settings (Exp 5): per package, 4 default builds (A) and 4 builds with the setting (B).
    difference = mean D within B  -  mean D within A      (negative: the setting is more stable)
All 70 splits of 8 builds into 4 + 4 per package, stratified over packages; two-sided p.
"""
import itertools
import json
import sys
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from negotiator.game import compare  # noqa: E402

OUT = ROOT / "runs/permutation-2026-12-08"
REWORD = ROOT / "runs/rewording-model-build-2026-12-08-sonnet"
ROBUST = ROOT / "runs/robustness-2026-12-04-sonnet"
INPUTS = ROOT / "runs/model-build-2026-12-01-sonnet"
SETTINGS = ["system-prompt", "system-prompt-v2", "effort-low", "effort-high", "action-vote-2"]
SETTING_SIMS = ["sim2", "sim5"]
MEASURES = ["goal", "action", "top_plan", "regret"]
KEEP = ("condition", "replicate", "level", "actions", "game", "strategies", "rejected")


# ---------- distances ----------

_VECTORS = {}
_embed = compare.embed


def _cached_embed(texts, name):
    """compare.embed with a cache: pairwise alignment embeds the same labels many times."""
    missing = [t for t in dict.fromkeys(texts) if (name, t) not in _VECTORS]
    if missing:
        for t, v in zip(missing, _embed(missing, name)):
            _VECTORS[(name, t)] = v
    return np.array([_VECTORS[(name, t)] for t in texts])


compare.embed = _cached_embed


def _pair(bi, bj, cfg):
    """Distances between two builds aligned on their own. compare.align is greedy (each label joins
    the first matching cluster), so the result can depend on which build comes first; both orders
    are averaged. A pair's distance then depends only on the two builds, which the permutation
    test's exchangeability needs: a joint alignment of all builds favours the builds listed first."""
    def jac_d(a, b):
        return 1 - (len(a & b) / len(a | b) if a | b else 1.0)

    out = {m: 0.0 for m in MEASURES}
    for first, second in ((bi, bj), (bj, bi)):
        x, y = ({k: b[k] for k in KEEP if k in b} for b in (first, second))
        compare.align([x, y], cfg)
        tx = compare.plans_of(x, 1)[0] if x["strategies"] else ()
        ty = compare.plans_of(y, 1)[0] if y["strategies"] else ()
        regret_xy = max(0.0, compare.score(ty, y) - compare.score(tx, y))
        regret_yx = max(0.0, compare.score(tx, x) - compare.score(ty, x))
        vals = {"goal": jac_d(set(x["goalCluster"].values()), set(y["goalCluster"].values())),
                "action": jac_d(set(x["actionCluster"].values()), set(y["actionCluster"].values())),
                "top_plan": jac_d(compare.outcome(tx), compare.outcome(ty)),
                "regret": (regret_xy + regret_yx) / 2}
        for m in MEASURES:
            out[m] += vals[m] / 2
    return out


def distances(builds, cfg):
    """{measure: n x n matrix}, every pair aligned on its own (see _pair)."""
    n = len(builds)
    D = {m: np.zeros((n, n)) for m in MEASURES}
    for i, j in itertools.combinations(range(n), 2):
        for m, v in _pair(builds[i], builds[j], cfg).items():
            D[m][i, j] = D[m][j, i] = v
    return D


def _within(D, group):
    return np.mean([D[i, j] for i, j in itertools.combinations(group, 2)])


def _cross(D, a, b):
    return np.mean([D[i, j] for i in a for j in b])


# ---------- stratified exact permutation ----------

def _pool(per_package):
    """Every combination of one split per package; the pooled statistic is the mean over packages."""
    total = np.zeros(1)
    for arr in per_package:
        total = (total[:, None] + np.asarray(arr)[None, :]).ravel()
    return total / len(per_package)


def rewording_test(packages):
    """packages: {name: (D, O indices, R indices)}. Returns per-measure results."""
    out = {}
    for m in MEASURES:
        obs, nulls, per = [], [], {}
        for name, (D, O, R) in packages.items():
            idx = sorted(O + R)

            def extra(r):
                o = [i for i in idx if i not in r]
                return _cross(D[m], o, list(r)) - _within(D[m], o)

            null = [extra(r) for r in itertools.combinations(idx, len(R))]
            o_val = extra(tuple(R))
            obs.append(o_val)
            nulls.append(null)
            per[name] = {"within_original": _within(D[m], O), "original_vs_reworded": _cross(D[m], O, R),
                         "extra": o_val, "p_one_sided": float(np.mean(np.array(null) >= o_val - 1e-12)),
                         "splits": len(null)}
        pooled_null = _pool(nulls)
        pooled = float(np.mean(obs))
        out[m] = {"per_package": per, "extra": pooled,
                  "p_one_sided": float(np.mean(pooled_null >= pooled - 1e-12)),
                  "min_detectable": float(np.percentile(pooled_null, 95)),
                  "null_mean": float(pooled_null.mean()), "splits": int(pooled_null.size)}
    return out


def setting_test(packages):
    """packages: {name: (D, A indices, B indices)} with |A| = |B|. Two-sided."""
    out = {}
    for m in MEASURES:
        obs, nulls, per = [], [], {}
        for name, (D, A, B) in packages.items():
            idx = sorted(A + B)

            def diff(b):
                a = [i for i in idx if i not in b]
                return _within(D[m], list(b)) - _within(D[m], a)

            null = [diff(b) for b in itertools.combinations(idx, len(B))]
            o_val = diff(tuple(B))
            obs.append(o_val)
            nulls.append(null)
            per[name] = {"default": _within(D[m], A), "setting": _within(D[m], B), "difference": o_val}
        pooled_null = _pool(nulls)
        pooled = float(np.mean(obs))
        lo = float(np.mean(pooled_null <= pooled + 1e-12))
        hi = float(np.mean(pooled_null >= pooled - 1e-12))
        out[m] = {"per_package": per, "difference": pooled, "p_two_sided": min(1.0, 2 * min(lo, hi)),
                  "splits": int(pooled_null.size)}
    return out


# ---------- commands ----------

def rebuild():
    """Exp 5 builds for every condition, from the model cache (should cost nothing)."""
    from negotiator import llm
    start = llm.gateway_remaining()
    for cond in ["baseline"] + SETTINGS:
        cfg = yaml.safe_load((ROBUST / cond / "config.yaml").read_text())
        for sim in SETTING_SIMS:
            path = OUT / "builds" / f"{cond}-{sim}.json"
            if path.exists():
                continue
            inp = INPUTS / sim / "stability-inputs"
            players = json.loads((inp / "players.json").read_text())
            card = next(inp.glob("*.txt"))
            facts = [json.loads(line) for line in (inp / "facts.jsonl").read_text().splitlines() if line.strip()]
            builds = [compare._build(facts, {"us": players["us"], "opp": players["opponent"]},
                                     {"id": card.stem, "text": card.read_text()}, cfg,
                                     cfg["seed"] + compare.REPLICATE_SEED_STEP * r) for r in range(4)]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps([{k: b[k] for k in KEEP if k in b} for b in builds]))
            print(f"rebuilt {cond} {sim}", flush=True)
    end = llm.gateway_remaining()
    print(f"spent {None if start is None or end is None else round(start - end, 2)}")


def analyze():
    cfg = yaml.safe_load((REWORD / "config.yaml").read_text())
    results = {"rewording": {}, "settings": {}}

    packages = {}
    for folder in sorted(p for p in REWORD.iterdir() if (p / "builds.json").exists()):
        builds = json.loads((folder / "builds.json").read_text())
        O = [i for i, b in enumerate(builds) if b["condition"] in ("baseline", "same-text")]
        R = [i for i, b in enumerate(builds) if b["condition"] == "reworded"]
        packages[folder.name] = (distances(builds, cfg), O, R)
    results["rewording"] = rewording_test(packages)
    results["rewording_packages"] = sorted(packages)

    for setting in SETTINGS:
        packs = {}
        for sim in SETTING_SIMS:
            a = json.loads((OUT / "builds" / f"baseline-{sim}.json").read_text())
            b = json.loads((OUT / "builds" / f"{setting}-{sim}.json").read_text())
            packs[sim] = (distances(a + b, cfg), list(range(len(a))), list(range(len(a), len(a) + len(b))))
        results["settings"][setting] = setting_test(packs)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(results, indent=2))
    r = results["rewording"]
    print(f"Rewording ({', '.join(results['rewording_packages'])}): extra distance, one-sided p, min detectable")
    for m in MEASURES:
        print(f"  {m:9} {r[m]['extra']:+.3f}  p={r[m]['p_one_sided']:.3f}  MDE={r[m]['min_detectable']:.3f}  "
              + "  ".join(f"{k}:{v['within_original']:.2f}->{v['original_vs_reworded']:.2f}" for k, v in r[m]["per_package"].items()))
    print("Settings vs default (sims 2, 5): difference in within-condition distance, two-sided p")
    for s, res in results["settings"].items():
        print(f"  {s:17} " + "  ".join(f"{m} {res[m]['difference']:+.3f} (p={res[m]['p_two_sided']:.3f})" for m in MEASURES))
    print(f"wrote {OUT / 'results.json'}")


E4 = ROOT / "runs/experiment4-model-sonnet"
E4_SAMPLES = 20000


def _same_text(sim, cfg):
    """Our four builds of the original facts (seeds 0, 100, 200, 300): from the rewording run where
    saved, else rebuilt from the model cache."""
    saved = REWORD / sim / "builds.json"
    if saved.exists():
        return [b for b in json.loads(saved.read_text()) if b["condition"] in ("baseline", "same-text")]
    path = OUT / "builds" / f"same-text-{sim}.json"
    if not path.exists():
        inp = INPUTS / sim / "stability-inputs"
        players = json.loads((inp / "players.json").read_text())
        card = next(inp.glob("*.txt"))
        facts = [json.loads(line) for line in (inp / "facts.jsonl").read_text().splitlines() if line.strip()]
        builds = [compare._build(facts, {"us": players["us"], "opp": players["opponent"]},
                                 {"id": card.stem, "text": card.read_text()}, cfg,
                                 cfg["seed"] + compare.REPLICATE_SEED_STEP * r) for r in range(4)]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([{k: b[k] for k in KEEP if k in b} for b in builds]))
    return json.loads(path.read_text())


def experiment4():
    """Manasa's model-builder replay of Experiment 4 (one fact reworded per build), against
    same-text builds: our four plus her shuffle build (every shuffle is the same build, because
    the builder sorts facts by id). Monte Carlo stratified permutation, E4_SAMPLES draws."""
    from negotiator import llm
    cfg = yaml.safe_load((REWORD / "config.yaml").read_text())
    start = llm.gateway_remaining()
    rng = np.random.default_rng(0)
    res = {"packages": {}, "measures": {}}
    per = {}
    for sim in ["sim1", "sim2", "sim3", "sim4", "sim5"]:
        orders = [json.loads(p.read_text()) for p in sorted((E4 / sim / "order").glob("*.json"))]
        facts = [json.loads(p.read_text()) for p in sorted((E4 / sim / "fact").glob("*.json"))]
        distinct_orders = {json.dumps([a["label"] for a in b["actions"]]) for b in orders}
        res["packages"][sim] = {"shuffles": len(orders), "distinct_shuffle_games": len(distinct_orders),
                                "fact_rewrites": len(facts)}
        if not facts:
            continue
        builds = _same_text(sim, cfg) + orders[:1] + facts
        O, R = list(range(5)), list(range(5, len(builds)))
        D = distances(builds, cfg)
        # top plan identical to the seed-0 build's, after alignment
        aligned = [{k: b[k] for k in KEEP if k in b} for b in builds]
        compare.align(aligned, cfg)
        tops = [compare.outcome(compare.plans_of(b, 1)[0]) if b["strategies"] else frozenset() for b in aligned]
        res["packages"][sim]["top_plan_equals_seed0"] = {"same_text": sum(tops[i] == tops[0] for i in O[1:]),
                                                        "same_text_of": len(O) - 1,
                                                        "reworded": sum(tops[i] == tops[0] for i in R), "reworded_of": len(R)}
        per[sim] = (D, O, R)
    for m in MEASURES:
        obs, draws, pk = [], [], {}
        for sim, (D, O, R) in per.items():
            idx = O + R
            o_val = _cross(D[m], O, R) - _within(D[m], O)
            null = []
            for _ in range(E4_SAMPLES):
                perm = rng.permutation(idx)
                o, r = list(perm[:len(O)]), list(perm[len(O):])
                null.append(_cross(D[m], o, r) - _within(D[m], o))
            null = np.array(null)
            obs.append(o_val)
            draws.append(null)
            pk[sim] = {"within_original": _within(D[m], O), "original_vs_reworded": _cross(D[m], O, R), "extra": o_val,
                       "p_one_sided": float((1 + np.sum(null >= o_val - 1e-12)) / (1 + E4_SAMPLES))}
        pooled_null = np.mean(np.vstack(draws), axis=0)   # draw k pairs the k-th relabeling of every package
        pooled = float(np.mean(obs))
        res["measures"][m] = {"per_package": pk, "extra": pooled,
                              "p_one_sided": float((1 + np.sum(pooled_null >= pooled - 1e-12)) / (1 + E4_SAMPLES)),
                              "min_detectable": float(np.percentile(pooled_null, 95)), "samples": E4_SAMPLES}
    end = llm.gateway_remaining()
    res["spent"] = None if start is None or end is None else round(start - end, 2)
    (OUT / "experiment4_results.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res["packages"], indent=1))
    for m, v in res["measures"].items():
        print(f"{m:9} extra {v['extra']:+.3f} p={v['p_one_sided']:.4f} MDE={v['min_detectable']:.3f}  "
              + "  ".join(f"{k}: {x['within_original']:.2f}->{x['original_vs_reworded']:.2f} (p={x['p_one_sided']:.3f})"
                          for k, x in v["per_package"].items()))
    print(f"spent {res['spent']}")


if __name__ == "__main__":
    {"rebuild": rebuild, "analyze": analyze, "experiment4": experiment4}[sys.argv[1]]()
