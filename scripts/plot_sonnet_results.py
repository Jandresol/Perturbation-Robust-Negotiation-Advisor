"""Figures for the Sonnet 5.5 runs on Sims 1-5 (benchmark and model builder).

    .venv/bin/python scripts/plot_sonnet_results.py

Reads only saved run files, so it makes no model calls. Like plot_rewordings.py,
each figure is a vector PDF plus a 300 dpi PNG, with no title (captions live in
RESULTS.md).

  runs/benchmark-2026-11-29-sonnet/figures/
    plan_changes     share of perturbations that changed the plan, per sim and type
    reword_distance  d_emb of each accepted fact rewording; plan changes marked
    doc_level        document-level outcomes, same-text control vs reworded
  runs/model-build-2026-12-01-sonnet/figures/
    stability        same-text agreement between builds (heatmap)
    regret           regret from playing another build's top plan
    top_plan_scores  part 1 top plan: worst-case and average score
    builder_actions  actions per side, rule-based builder vs model builder
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "runs/benchmark-2026-11-29-sonnet"
BUILD = ROOT / "runs/model-build-2026-12-01-sonnet"
SIMS = ["sim1", "sim2", "sim3", "sim4", "sim5"]
NAMES = ["Sim 1", "Sim 2", "Sim 3", "Sim 4", "Sim 5"]
# Sims where no build found a red line, so red-line agreement is trivially 1.
NO_RED_LINES = {"sim1", "sim4"}
# Earlier Opus 5.5 run on Sim 2 (runs/stability-sim2/v2-nocap-n3).
OPUS_SIM2_REGRET = 0.36

INK, MUTED, GRID = "#191919", "#666666", "#e5e5e5"
SERIES = ["#257de0", "#f47230", "#00b894"]  # categorical slots 1-3
BLUES = ["#c6dbf5", "#7fb0ea", "#257de0", "#174f8f"]  # sequential, light -> dark
CHANGED = "#ec4647"

plt.rcParams.update({
    "font.size": 8, "axes.edgecolor": MUTED, "axes.labelcolor": INK, "text.color": INK,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False,
    "axes.spines.right": False, "legend.frameon": False,
})


def save(fig, folder, name):
    folder.mkdir(exist_ok=True)
    fig.savefig(folder / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(folder / f"{name}.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def plan_changes(packs):
    kinds = [
        ("Fact-order shuffle", lambda p: (p["order"]["plan_changed"], p["order"]["shuffles"])),
        ("Fact rewording", lambda p: (p["fact_job"]["outcomes"].get("changed", 0), p["fact_job"]["accepted"])),
        ("Random noise (B4)", lambda p: (p["noise_b4"]["outcomes"].get("changed", 0), p["noise_b4"]["readings"])),
    ]
    fig, ax = plt.subplots(figsize=(7.0, 2.6))
    width, x = 0.26, np.arange(len(SIMS))
    for i, (label, get) in enumerate(kinds):
        counts = [get(packs[s]) for s in SIMS]
        shares = [c / n for c, n in counts]
        pos = x + (i - 1) * width
        ax.bar(pos, shares, width - 0.03, color=SERIES[i], label=label)
        for p, (c, n), share in zip(pos, counts, shares):
            ax.text(p, share + 0.02, f"{c}/{n}", ha="center", va="bottom", fontsize=6.5, color=INK)
    ax.set_xticks(x, NAMES)
    ax.set_ylim(0, 1.12)
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.set_ylabel("Recommended plan changed")
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.legend(loc="upper right", ncol=3)
    save(fig, BENCH / "figures", "plan_changes")


def reword_distance():
    levels = ["light", "moderate", "heavy"]
    fig, ax = plt.subplots(figsize=(7.0, 2.8))
    rng = np.random.default_rng(0)
    for row, sim in enumerate(SIMS):
        variants = json.loads((BENCH / sim / "fact_job.json").read_text())["result"]["variants"]
        for v in variants:
            check = json.loads(v["validation"])
            if not check.get("accepted"):
                continue
            k = levels.index(check["level"])
            y = row + (k - 1) * 0.22 + rng.uniform(-0.06, 0.06)
            if v["outcome"] == "changed":
                ax.scatter(check["d_emb"], y, s=46, marker="X", color=CHANGED, edgecolor="white", linewidth=0.8, zorder=3)
            else:
                ax.scatter(check["d_emb"], y, s=12, color=BLUES[k + 1], edgecolor="white", linewidth=0.4, zorder=2)
    ax.set_yticks(range(len(SIMS)), NAMES)
    ax.invert_yaxis()
    ax.set_xlabel("Embedding distance from the original fact (d_emb)")
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    handles = [plt.Line2D([], [], marker="o", ls="", color=BLUES[k + 1], label=f"{lvl} (plan unchanged)") for k, lvl in enumerate(levels)]
    handles.append(plt.Line2D([], [], marker="X", ls="", color=CHANGED, markersize=7, label="plan changed"))
    ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=4, fontsize=7)
    save(fig, BENCH / "figures", "reword_distance")


def doc_level(packs):
    outcomes = ["stable", "sensitive", "changed"]
    colors = [BLUES[0], BLUES[2], BLUES[3]]
    fig, ax = plt.subplots(figsize=(7.0, 2.6))
    width = 0.36
    for j, arm in enumerate(["same-text", "reworded"]):
        bottom = np.zeros(len(SIMS))
        pos = np.arange(len(SIMS)) + (j - 0.5) * width
        for k, outcome in enumerate(outcomes):
            vals = np.array([packs[s]["doc_job"]["comparison"][arm][outcome] for s in SIMS])
            ax.bar(pos, vals, width - 0.04, bottom=bottom, color=colors[k], edgecolor="white", linewidth=1,
                   label=outcome if j == 0 else None)
            bottom += vals
        for p, total in zip(pos, bottom):
            ax.text(p, total + 0.1, "same" if j == 0 else "reword", ha="center", va="bottom", fontsize=6, color=MUTED)
    ax.set_xticks(np.arange(len(SIMS)), NAMES)
    ax.set_ylabel("Document extractions")
    ax.set_ylim(0, 7.5)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3, fontsize=7)
    save(fig, BENCH / "figures", "doc_level")


def stability(reports):
    rows = [
        ("Action label similarity", "action_similarity"),
        ("Goal label similarity", "goal_similarity"),
        ("Same goals (Jaccard)", "goal_jaccard"),
        ("Same actions (Jaccard)", "action_jaccard"),
        ("Same red lines (Jaccard)", "red_line_jaccard"),
        ("Same top-plan outcome (Jaccard)", "top_plan_jaccard"),
    ]
    data = np.array([[reports[s][key] for s in SIMS] for _, key in rows])
    trivial = np.array([[key == "red_line_jaccard" and s in NO_RED_LINES for s in SIMS] for _, key in rows])
    fig, ax = plt.subplots(figsize=(5.2, 2.8))
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list("blues", ["#f3f8fe", BLUES[2], BLUES[3]])
    ax.imshow(np.ma.masked_where(trivial, data), cmap=cmap, vmin=0, vmax=1, aspect="auto")
    ax.set_facecolor("#ececec")
    for i, (_, key) in enumerate(rows):
        for j, sim in enumerate(SIMS):
            v = data[i, j]
            if trivial[i, j]:
                ax.text(j, i, "none found*", ha="center", va="center", fontsize=7, color=MUTED)
            else:
                ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=7.5, color="white" if v > 0.6 else INK)
    ax.set_xticks(range(len(SIMS)), NAMES)
    ax.set_yticks(range(len(rows)), [r for r, _ in rows])
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_xticks(np.arange(-0.5, len(SIMS)), minor=True)
    ax.set_yticks(np.arange(-0.5, len(rows)), minor=True)
    ax.grid(which="minor", color="white", linewidth=2)
    ax.tick_params(which="minor", length=0)
    fig.text(0.0, -0.04, "1 = two builds of the same text agree completely. *No build found a red line, so there is nothing to compare.",
             fontsize=6.5, color=MUTED)
    save(fig, BUILD / "figures", "stability")


def regret(reports):
    fig, ax = plt.subplots(figsize=(3.5, 2.4))
    vals = [reports[s]["top_plan_regret"] for s in SIMS]
    ax.bar(range(len(SIMS)), vals, 0.6, color=SERIES[0])
    for i, v in enumerate(vals):
        ax.text(i, v + 0.015, f"{v:.2f}", ha="center", va="bottom", fontsize=7)
    i = SIMS.index("sim2")
    ax.plot([i - 0.38, i + 0.38], [OPUS_SIM2_REGRET] * 2, color=INK, linestyle="--", linewidth=1.2)
    ax.text(i + 0.42, OPUS_SIM2_REGRET, "Opus 5.5\n(earlier run)", va="center", fontsize=6, color=INK)
    ax.set_xticks(range(len(SIMS)), NAMES)
    ax.set_ylim(0, 0.75)
    ax.set_ylabel("Regret (0-1 score, lower is better)")
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    save(fig, BUILD / "figures", "regret")


def top_plan_scores(packs):
    fig, ax = plt.subplots(figsize=(3.5, 2.4))
    for i, sim in enumerate(SIMS):
        top = packs[sim]["model_build"]["top"][0]
        worst, mean = top["worstScore"], top["meanScore"]
        ax.plot([worst, mean], [i, i], color=GRID, linewidth=2, zorder=1)
        ax.scatter(worst, i, s=36, color=SERIES[1], zorder=2, label="worst case" if i == 0 else None)
        ax.scatter(mean, i, s=36, color=SERIES[0], zorder=3, label="average" if i == 0 else None)
    ax.set_yticks(range(len(SIMS)), NAMES)
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    ax.set_xlabel("Our score for the top plan (0-1)")
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.legend(loc="lower right", fontsize=7)
    save(fig, BUILD / "figures", "top_plan_scores")


def builder_actions(bench, build):
    fig, ax = plt.subplots(figsize=(7.0, 2.8))
    h = 0.36
    for i, sim in enumerate(SIMS):
        base, model = bench[sim]["baseline"], build[sim]["model_build"]
        rows = [
            ("Rule-based", base["actions_us"], base["actions_opponent"], base["best"]["title"]),
            ("Model", model["actions_us"], model["actions"] - model["actions_us"], None),
        ]
        for j, (name, ours, theirs, plan) in enumerate(rows):
            y = i + (j - 0.5) * (h + 0.04)
            ax.barh(y, ours, h, color=SERIES[0], edgecolor="white", linewidth=1, label="our actions" if i == 0 and j == 0 else None)
            ax.barh(y, theirs, h, left=ours, color=SERIES[1], edgecolor="white", linewidth=1, label="their actions" if i == 0 and j == 0 else None)
            ax.text(-0.3, y, name, ha="right", va="center", fontsize=6.5, color=MUTED)
            note = f"{ours} / {theirs}" + ("   plan: walk away" if plan == "Walk away" else "")
            ax.text(ours + theirs + 0.2, y, note, va="center", fontsize=6.5, color=INK)
    ax.set_yticks(range(len(SIMS)), NAMES)
    ax.tick_params(axis="y", pad=52, length=0)
    ax.invert_yaxis()
    ax.set_xlim(0, 16)
    ax.set_xlabel("Actions in the game (ours / theirs)")
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, fontsize=7)
    save(fig, BUILD / "figures", "builder_actions")


def main():
    bench = json.loads((BENCH / "summary.json").read_text())["packs"]
    build = json.loads((BUILD / "summary.json").read_text())["packs"]
    reports = {s: json.loads((BUILD / s / "stability/stability.json").read_text())["report"] for s in SIMS}
    plan_changes(bench)
    reword_distance()
    doc_level(bench)
    stability(reports)
    regret(reports)
    top_plan_scores(build)
    builder_actions(bench, build)


if __name__ == "__main__":
    main()
