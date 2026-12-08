# Perturbation-Robust Negotiation Advisor

**Same facts, different game? Testing whether an LLM negotiation advisor gives the same advice when a case is reworded without changing its meaning.**

Final project for COMPSCI 2822R at Harvard (Fall 2026) by Jasmine Andresol, Manasa Bala and Vedant Sandhu.

## What it is

A tool that helps a human team prepare for, and take part in, a two-party negotiation that is not zero-sum, such as a humanitarian access negotiation. Each side values different things, so there is room for trades that leave both better off.

1. **Read the case.** Upload the PDF and DOCX documents of a negotiation package. An LLM extracts atomic, quote-checked facts: who wants what, who can commit to what, constraints and red lines.
2. **Build a game.** The facts are turned into a two-player *commitment game*, following the staged pipeline of Benac et al. (2026): goals, the actions each side can commit to, how much each side values each goal, our red lines and must-haves, and each side's walk-away option (BATNA).
3. **Solve it.** A search finds a sequence of offers that is good for us and acceptable to the other side, under several readings of what the opponent values. The output is an opening offer, a fallback and a walk-away point.
4. **Support the team live.** A browser app gives a printable brief and the sources behind it, then records each exchange during the negotiation and re-scores the remaining plans.

## The research question

LLMs change their output when a prompt is reworded, but they also change it when the identical prompt is simply run again. We ask whether a **meaning-preserving rewording** of the case changes the inferred game or the recommended plan **more than re-running the pipeline on the unchanged text does**. Under our assumption, every accepted rewording describes the same negotiation, so any extra change counts as an error.

To answer it we built a **perturbation engine** (`negotiator/reword/`):

- **Operators:** paraphrase a fact, paraphrase a whole document, change its register (formal or plain), or reorder facts, each at light, moderate or heavy strength.
- **Acceptance filter:** a rewording is kept only if it passes all three checks.
  - Embedding similarity (bge-base-en-v1.5) is at least 0.85.
  - Entailment holds in **both** directions (DeBERTa-v3 NLI).
  - A **deterministic** check finds the same numbers, names and force words ("must", "only") in both texts.
- **Controls:**
  - **Same-text resampling (B2):** the unchanged text, sampled again.
  - **Random-noise control (B4):** character- and word-level noise matched to the same embedding distance, deliberately not filtered for meaning.

## Main findings

All game-builder results come from the model-based builder with one model (Claude Sonnet 5.5) for every call.

- **The filter works.** It rejected all 12 hand-written meaning-changing probes, such as negation, "must" → "may" and 22 → 20. It accepted 91–98% of fact paraphrases, 57–72% of document paraphrases and 40–58% of register shifts.
- **Run-to-run noise is the dominant problem.** Built four times from the *same* facts, two games share only 16–28% of their actions. Playing one build's plan in another build's game loses 0.17–0.62 of the achievable utility.
- **Rewording adds a smaller, measurable effect.** Exact stratified permutation tests compared reworded builds with same-text builds (1.5 million relabelings), and we report the minimum detectable effect for each test.
  - Rewording every cited fact moved the goals by 0.069 beyond run-to-run variation. This is significant after Holm correction.
  - Actions (+0.047) and regret (+0.087) were moved by p ≈ 0.02 each, but these just miss significance after correction.
  - Rewording a single fact changed only regret.
- **Fact order matters for some builders.** An earlier rule-based builder changed its plan in 31 of 100 fact-order shuffles. The model-based builder sorts facts first, and all 100 shuffles gave the same plan.
- **Changed advice can be worse advice.** In five reference games with known optima, changed openings often lost utility, after rewording and after plain resampling alike. Six reworded plans broke a constraint that regret alone would have missed.
- **Builder settings:** a system prompt with graded worked examples gave the most consistent games. Higher reasoning effort did not help. No setting's improvement over the default is significant after correction yet.

The broader lesson for LLM evaluation: report any wording effect as the **excess over same-text reruns**, with a permutation test and its minimum detectable effect, rather than against a single baseline run.

## Repository layout

| Path | What it holds |
|---|---|
| `negotiator/reword/` | Perturbation engine: operators, acceptance filter, encoder, noise control |
| `negotiator/game/` | Model-based game builder, game comparison and alignment, decision-quality scoring |
| `negotiator/prompts/` | All prompts, as Markdown files |
| `negotiator/llm.py` | The single path for model calls, with a prompt-hash cache so runs are reproducible |
| `game_builder.py`, `solver.py` | Rule-based builder (earlier baseline) and the plan solver |
| `server.py`, `backend/`, `*.js`, `index.html` | Browser app and local API server |
| `scripts/` | Experiment scripts (see below) |
| `configs/default.yaml` | Every threshold, model and seed, frozen before testing |
| `data/packs/sim1`–`sim5` | The five simulation packages (source documents) |
| `data/experiment3/` | Reference games with known optimal plans |
| `runs/` | Saved outputs of every experiment: configs, logs, builds and metrics |
| `results/perturbation/` | Benchmark figures for the rewording filter |
| `tests/` | Python and JavaScript tests |
| `docs/` | Project plan, design notes and interface contracts |

## Running it

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-engines.txt
cp .env.example .env        # add your API key
```

Model calls go through Harvard's HUIT gateway (AWS Bedrock for Claude). Keys are read from `.env`, which is gitignored.

- **App:** `.venv/bin/python server.py --port 8000`, then open http://localhost:8000. **Explore example workspace** works without a key.
- **Tests:** `.venv/bin/python -m pytest` (Python) and `node --test tests/*.test.js` (JavaScript).
- **Reword a fact set:** `.venv/bin/python scripts/reword.py --facts runs/<id>/facts.json --k 16`

Experiments (all cached, so re-running a finished experiment makes no paid calls):

| Script | Experiment |
|---|---|
| `scripts/benchmark_sims.py` | Fact, document and shuffle perturbations on all five packages |
| `scripts/sentence_test.py` | Which sentence-level rewording strategies change extraction |
| `scripts/experiment2.py` | Repairing one intermediate change: does the advice come back? |
| `scripts/experiment3.py`, `experiment3_h3.py` | Decision quality against reference games |
| `scripts/experiment4_model.py` | Full-package perturbations through the model-based builder |
| `scripts/builder_stability.py`, `robustness_experiment.py` | Same-text builder stability and builder settings |
| `scripts/permutation_test.py` | Permutation tests of wording and settings effects |

## References

- Benac et al. (2026). Commitment-game benchmark for LLM negotiation. [arXiv:2603.14066](https://arxiv.org/abs/2603.14066)
- Ribeiro et al. (2020). Beyond accuracy: behavioral testing of NLP models with CheckList.
- Sclar et al. (2024). Quantifying language models' sensitivity to spurious features in prompt design.

The original project plan is in [docs/PROJECT_PLAN.md](docs/PROJECT_PLAN.md).
