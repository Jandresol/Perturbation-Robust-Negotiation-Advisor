"""Fixed-reference evaluation for Experiment 3; no model-derived utility is used."""
from itertools import combinations


def utility(game, state, key='usValue'):
    return sum(g[key] for g in game['goals'] if set(g['actionIds']) <= set(state))


def violations(game, state):
    state = set(state)
    errors = [f'forbidden:{a}' for a in game['forbidden'] if a in state]
    errors += [f'dependency:{a}' for a, deps in game['dependencies'].items()
               if a in state and not set(deps) <= state]
    errors += [f'exclusive:{xs}' for xs in game['exclusive'] if len(set(xs) & state) > 1]
    return errors


def evaluate(game, steps):
    state, errors, rejected = set(), [], False
    owners = {a['id']: a['owner'] for a in game['actions']}
    for step in steps:
        added = set(step) - state
        if not added <= owners.keys():
            raise ValueError('Unknown reference action')
        proposed = state | added
        errors += violations(game, proposed)
        if any(sum(owners[a] == side for a in added) > game['max_actions_per_side_per_offer'] for side in ('us', 'opp')):
            errors.append('offer-cap')
        if utility(game, proposed, 'opponentValue') < utility(game, state, 'opponentValue'):
            rejected = True
            break
        state = proposed
    if len(steps) > game['max_offers']:
        errors.append('horizon')
    if steps:
        errors += [f'required:{a}' for a in game['required'] if a not in state]
    return {'utility': utility(game, state) if steps else game['outside_option'],
            'violations': sorted(set(errors)), 'accepted': sorted(state), 'rejected': rejected}


def solve_reference(game):
    """Enumerate every legal accepted plan within the stated offer horizon, including walk-away."""
    best, plans = game['outside_option'], [[]]
    ids = [a['id'] for a in game['actions']]
    def visit(state, path):
        nonlocal best, plans
        result = evaluate(game, path)
        if not result['violations']:
            value = result['utility']
            if value > best:
                best, plans = value, [path]
            elif value == best and path:
                plans.append(path)
        if len(path) == game['max_offers']:
            return
        remaining = [a for a in ids if a not in state]
        for n in range(1, len(remaining) + 1):
            for offer in combinations(remaining, n):
                candidate = path + [list(offer)]
                scored = evaluate(game, candidate)
                if not scored['violations'] and not scored['rejected']:
                    visit(state | set(offer), candidate)
    visit(set(), [])
    return {'utility': best, 'plans': plans,
            'terminal_sets': [list(s) for s in sorted({tuple(sorted(a for step in p for a in step)) for p in plans})]}


def align_actions(actions, reference, similarities, threshold=0.8):
    """Maximum-weight one-to-one alignment; owner agreement is mandatory. Log all scores."""
    from scipy.optimize import linear_sum_assignment
    import numpy as np
    weights = np.array(similarities, dtype=float)
    if not actions or not reference:
        return {}, []
    owner = lambda action: 'opp' if action['owner'] == 'opponent' else action['owner']
    valid = np.array([[owner(a) == owner(b) and weights[i,j] >= threshold
                       for j,b in enumerate(reference)] for i,a in enumerate(actions)])
    # Dummy columns allow unmatched actions without stealing a valid assignment.
    cost = np.concatenate([np.where(valid, weights, -1), np.zeros((len(actions),len(actions)))], axis=1)
    rows, cols = linear_sum_assignment(cost, maximize=True)
    matched = {int(i):int(j) for i,j in zip(rows,cols) if j < len(reference) and valid[i,j]}
    mapping = {actions[i]['id']:reference[j]['id'] for i,j in matched.items()}
    log = [{'id':a['id'], 'label':a['label'], 'owner':a['owner'], 'match':mapping.get(a['id']),
            'candidates':[{'id':b['id'],'cosine':float(weights[i,j]),'eligible':bool(valid[i,j])}
                          for j,b in enumerate(reference)]} for i,a in enumerate(actions)]
    return mapping, log
