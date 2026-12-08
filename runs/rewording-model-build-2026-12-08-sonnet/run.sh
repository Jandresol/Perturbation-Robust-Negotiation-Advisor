#!/bin/zsh
# Rewording comparison on the model-built game, Sims 1-5, Claude Sonnet 5.5 for every call.
# Stops before a sim once more than $CAP has been spent since the start.
cd "$(dirname "$0")/../.."
OUT=runs/rewording-model-build-2026-12-08-sonnet; CAP=45
bal() { .venv/bin/python -c "from negotiator import llm; print(llm.gateway_remaining())" 2>/dev/null | tail -1 }
START=$(bal); echo "remaining at start: $START"
for s in sim1 sim2 sim3 sim4 sim5; do
  NOW=$(bal); SPENT=$(.venv/bin/python -c "print(round($START-$NOW,2))")
  echo "== $s (spent so far \$$SPENT)"
  if .venv/bin/python -c "import sys; sys.exit(0 if $START-$NOW > $CAP else 1)"; then echo "stopping: cap"; break; fi
  IN=runs/model-build-2026-12-01-sonnet/$s/stability-inputs
  CARD=$(ls $IN/*.txt | head -1)
  US=$(.venv/bin/python -c "import json;print(json.load(open('$IN/players.json'))['us'])")
  OPP=$(.venv/bin/python -c "import json;print(json.load(open('$IN/players.json'))['opponent'])")
  .venv/bin/python scripts/compare_games.py --facts $IN/facts.jsonl --rolecard "$CARD" --us "$US" --opp "$OPP" \
    --config $OUT/config.yaml --out $OUT/$s
done
END=$(bal); echo "remaining at end: $END; spent $(.venv/bin/python -c "print(round($START-$END,2))")"
