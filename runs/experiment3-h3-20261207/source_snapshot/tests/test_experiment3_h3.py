"""Check semantic-review guards and exact ambiguity bounds against brute force."""
import importlib.util
import itertools
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('experiment3_h3', ROOT / 'scripts/experiment3_h3.py')
h3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h3)


def game():
    return json.loads((ROOT / 'data/experiment3/exchange.json').read_text())


def brute(g, steps, mapping):
    unknown = sorted({a for step in steps for a in step if mapping.get(a) is None})
    outcomes = set()
    for values in itertools.product(h3.powerset(['fund', 'deliver']), repeat=len(unknown)):
        m = {**mapping, **dict(zip(unknown, values))}
        mapped = [sorted(set().union(*(set(m[a]) for a in step))) for step in steps]
        result = h3.evaluate(g, mapped)
        outcomes.add((tuple(mapped[0]) if mapped else (), 5-result['utility'], bool(result['violations'])))
    return outcomes


@pytest.mark.parametrize('steps,mapping', [
    ([], {}),
    ([['f', 'd']], {'f': ['fund'], 'd': ['deliver']}),
    ([['f'], ['d']], {'f': ['fund'], 'd': ['deliver']}),
    ([['x', 'y'], ['x', 'd']], {'x': None, 'y': None, 'd': ['deliver']}),
    ([['x', 'y', 'f'], ['d']], {'x': None, 'y': None, 'f': ['fund'], 'd': ['deliver']}),
])
def test_exact_bounds_equal_brute_force(steps, mapping):
    assert h3.possible_outcomes(game(), steps, mapping) == brute(game(), steps, mapping)


def test_walkaway_is_positive_regret_and_not_violation():
    assert h3.bounds(h3.possible_outcomes(game(), [], {})) == {
        'regret_min': 5, 'regret_max': 5, 'failure_min': 1, 'failure_max': 1,
        'violation_min': 0, 'violation_max': 0, 'possible_openings': [()], 'distinct_outcomes': 1}


def test_review_rejects_wrong_owner_and_missing_actions():
    packet = {'reference_actions': game()['actions'], 'candidates': [{'id': 'x', 'owner': 'us', 'label': 'deliver supplies'}]}
    with pytest.raises(ValueError, match='owner'):
        h3.validate_review({'reviews': [{'id': 'x', 'kind': 'direct', 'reference_ids': ['deliver'], 'rationale': ''}]}, packet)
    with pytest.raises(ValueError, match='omitted'):
        h3.validate_review({'reviews': []}, packet)


def test_missing_annotation_is_unresolved_not_fabricated():
    packet = {'reference_actions': game()['actions'], 'candidates': [{'id': 'x', 'owner': 'us', 'label': 'fund Beacon'}]}
    normalized, issues = h3.incomplete_as_unresolved({'reviews': []}, packet)
    assert issues
    assert normalized['reviews'][0]['kind'] == 'ambiguous'
    assert normalized['reviews'][0]['reference_ids'] == []
    assert normalized['reviews'][0]['rationale'].startswith('UNREVIEWED:')
