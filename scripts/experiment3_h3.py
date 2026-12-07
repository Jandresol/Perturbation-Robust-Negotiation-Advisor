"""Blinded AI action review and conservative H3 sensitivity analysis.

prepare freezes inputs and protocol; review makes two independent Opus samples
per game; analyze uses consensus only and enumerates all unresolved mappings.
Original recommendations, scores, reference utilities and constraints are read-only.
"""
import argparse
import csv
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from negotiator.game.decision_quality import evaluate, solve_reference

PROMPT = ROOT / 'negotiator/prompts/experiment3_action_review.md'
SOURCE = ROOT / 'runs/experiment3-20261206-force'
DEFAULT_OUT = ROOT / 'runs/experiment3-h3-20261207'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def read_inputs(source):
    games = [json.loads(p.read_text()) for p in sorted((ROOT / 'data/experiment3').glob('*.json'))
             if p.name != 'solutions.json']
    rows, hashes = [], {}
    for game in games:
        for path in sorted((source / game['id']).glob('*.json')):
            row = json.loads(path.read_text())
            if 'build' not in row:
                continue
            rows.append({**row, 'trial_id': path.stem})
            hashes[str(path.relative_to(source))] = hashlib.sha256(path.read_bytes()).hexdigest()
    if len(rows) != 60:
        raise ValueError('Expected all 60 original trials')
    source_manifest = json.loads((source / 'manifest.json').read_text())
    if digest(games) != source_manifest['fixture_sha256']:
        raise ValueError('Reference games differ from the original frozen manifest')
    return games, rows, hashes


def action_key(game_id, action):
    owner = 'opp' if action['owner'] == 'opponent' else action['owner']
    return digest([game_id, owner, action['label']])[:20]


def prepare(source, out):
    games, rows, hashes = read_inputs(source)
    catalogs = {}
    for game in games:
        catalog = {}
        for row in rows:
            if row['game_id'] != game['id']:
                continue
            selected = {a for step in row['build']['strategies'][0].get('steps', []) for a in step}
            for action in row['build']['actions']:
                if action['id'] in selected:
                    key = action_key(game['id'], action)
                    catalog[key] = {'id': key, 'owner': 'opp' if action['owner'] == 'opponent' else action['owner'],
                                    'label': action['label']}
        # No condition, frequency, plan membership, utility, or trial identifier.
        catalogs[game['id']] = {'reference_actions': game['actions'],
                                'candidates': sorted(catalog.values(), key=lambda a: a['id'])}
    protocol = {
        'source': str(source), 'trial_hashes': hashes, 'games_sha256': digest(games),
        'prompt_sha256': hashlib.sha256(PROMPT.read_bytes()).hexdigest(),
        'model': 'us.anthropic.claude-opus-5-5', 'review_samples_per_game': 2,
        'reviewers': 'Two independent samples of the SAME AI model; not human or independent-model validation.',
        'blinding': 'Prompts omit conditions, trials, plans, frequencies, utilities and outcomes.',
        'consensus': 'Both samples must agree on kind and reference action set, otherwise unresolved.',
        'projection': 'Direct commitments and explicit single-offer packages mapped; procedural rules add no commitments. Empty projected offers retain their positions.',
        'bounds': 'Every unresolved selected action can denote any subset of the reference action vocabulary, including empty. A repeated action has one consistent mapping within its trial. Timing/termination ambiguities are unscorable in projection; bounds cover reference-action projections only, not all possible behavioral meanings.',
        'protocol_sensitivity': 'A second bound treats every protocol label as unresolved as well.',
        'primary_H3': 'Opening differs from original replicate 0 AND positive reference regret or any reference constraint violation. Same-text repeats provide the control.',
        'tests': 'Fisher tests descriptive only on scorable cases; game-level equal-weight contrasts and missingness/bounds determine interpretability. No significance-driven remapping.',
        'limitations': 'Post-hoc AI-assisted scoring of five replacement games; shared builder/judge model, shared baselines, filter not human validated. Not a confirmatory causal test.',
    }
    for name, value in [('protocol.json', protocol), ('blinded_catalogs.json', catalogs)]:
        path = out / name
        if path.exists():
            frozen = json.loads(path.read_text())
            # The historical absolute source path is provenance, not input
            # identity. Content hashes still guard every trial and reference
            # when the archive is analyzed from another checkout location.
            comparable = lambda v: {k: x for k, x in v.items() if k != 'source'} if name == 'protocol.json' else v
            if comparable(frozen) != comparable(value):
                raise RuntimeError(f'Frozen {name} differs; use a new output directory')
            value = frozen
        save(path, value)
    return games, rows, catalogs, protocol


def validate_review(data, packet):
    entries = data['reviews']
    expected = {a['id']: a for a in packet['candidates']}
    if len(entries) != len(expected) or {e['id'] for e in entries} != set(expected):
        raise ValueError('Review omitted or duplicated a candidate')
    reference = {a['id']: a for a in packet['reference_actions']}
    for entry in entries:
        ids = entry['reference_ids']
        if len(ids) != len(set(ids)) or not set(ids) <= reference.keys():
            raise ValueError('Invalid reference identifiers')
        if entry['kind'] in ('ambiguous', 'protocol') and ids:
            raise ValueError('Protocol/ambiguous entries must have empty reference ids')
        if entry['kind'] in ('direct', 'package') and not ids:
            raise ValueError('Physical mapping cannot be empty')
        if entry['kind'] == 'direct' and any(reference[a]['owner'] != expected[entry['id']]['owner'] for a in ids):
            raise ValueError('Direct commitment owner mismatch')


def incomplete_as_unresolved(data, packet):
    """Preserve malformed/missing annotations as unknown, never repair meanings."""
    entries, issues = [], []
    for candidate in packet['candidates']:
        found = [e for e in data.get('reviews', []) if e.get('id') == candidate['id']]
        problem = None
        if len(found) != 1:
            problem = f'Expected one annotation, received {len(found)}'
        else:
            try:
                validate_review({'reviews': found}, {**packet, 'candidates': [candidate]})
            except (ValueError, KeyError, TypeError) as exc:
                problem = str(exc)
        if problem:
            issues.append({'id': candidate['id'], 'issue': problem})
            entries.append({'id': candidate['id'], 'kind': 'ambiguous', 'reference_ids': [],
                            'rationale': 'UNREVIEWED: ' + problem})
        else:
            entries.append(found[0])
    extras = [e.get('id') for e in data.get('reviews', [])
              if e.get('id') not in {c['id'] for c in packet['candidates']}]
    if extras:
        issues.append({'extra_ids_ignored': extras})
    return {'reviews': entries}, issues


def review(catalogs, out):
    os.environ['HUIT_PROVIDER'] = 'bedrock'
    from negotiator import llm
    # dotenv import must not switch provider away from this explicitly fixed one.
    os.environ['HUIT_PROVIDER'] = 'bedrock'
    llm.CACHE_DIR = out / 'model-cache'
    base_url = 'https://apis.huit.harvard.edu/ais-bedrock-llm/v2'
    llm._clients[base_url] = llm._get_client(base_url).with_options(timeout=180.0, max_retries=1)
    for game_id, packet in catalogs.items():
        schema = {'type': 'object', 'additionalProperties': False, 'required': ['reviews'], 'properties': {
            'reviews': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                'required': ['id', 'kind', 'reference_ids', 'rationale'], 'properties': {
                    'id': {'type': 'string'},
                    'kind': {'type': 'string', 'enum': ['direct', 'package', 'protocol', 'ambiguous']},
                    'reference_ids': {'type': 'array', 'items': {'type': 'string', 'enum': [a['id'] for a in packet['reference_actions']]}},
                    'rationale': {'type': 'string'}}}}}}
        for replicate in range(2):
            target = out / 'reviews' / f'{game_id}-{replicate}.json'
            if target.exists():
                validate_review(json.loads(target.read_text())['data'], packet)
                continue
            shuffled = dict(packet, candidates=list(packet['candidates']))
            random.Random(7919 + replicate).shuffle(shuffled['candidates'])
            prompt = PROMPT.read_text() + '\n\nPacket:\n' + json.dumps(shuffled)
            print(f'Review {game_id} sample {replicate}', flush=True)
            data, meta = llm.complete_json(prompt, schema, model='us.anthropic.claude-opus-5-5',
                                           base_url=base_url, effort='medium', max_tokens=16000,
                                           seed=7919 + replicate)
            if 'opus-5-5' not in meta['model']:
                raise RuntimeError('Unexpected served model')
            normalized, issues = incomplete_as_unresolved(data, packet)
            validate_review(normalized, packet)
            save(target, {'data': normalized, 'raw_data': data, 'issues': issues, 'meta': meta})


def powerset(ids):
    return [frozenset(xs) for n in range(len(ids) + 1) for xs in itertools.combinations(ids, n)]


def possible_outcomes(game, steps, mapping):
    """Exact enumeration of consistent action->reference-set interpretations.

    States retain accepted prefix, accumulated violations and rejection status.
    The small references (<=3 actions) make the interpretation space tractable.
    Repeated ambiguous action IDs share a single assignment, avoiding spurious
    within-plan remapping. Each unknown can add zero or more reference actions.
    """
    selected = {a for step in steps for a in step}
    unknown = sorted(a for a in selected if mapping.get(a) is None)
    domain = powerset([a['id'] for a in game['actions']])
    best = solve_reference(game)['utility']
    observations = set()
    # Factor variables by last occurrence: enumerate per-offer possible sets,
    # carrying only assignments that appear again in a later step.
    last = {a: max(i for i, step in enumerate(steps) if a in step) for a in unknown}
    frontier = {((), (), ())}  # mapped path, live assignments, opening
    for i, step in enumerate(steps):
        next_frontier = set()
        for path, live, opening in frontier:
            assignments = dict(live)
            new = sorted({a for a in step if a in unknown and a not in assignments})
            recurring = [a for a in new if last[a] > i]
            local = [a for a in new if last[a] == i]
            # The union of any positive number of arbitrary subsets is itself
            # an arbitrary subset. Aggregate local variables without changing
            # possible offers; keep recurring variables individually consistent.
            variables = recurring + (local[:1] if local else [])
            for values in itertools.product(domain, repeat=len(variables)):
                new_values = dict(zip(variables, values))
                new_values.update({a: frozenset() for a in local[1:]})
                current = {**assignments, **new_values}
                offer = frozenset().union(*(current[a] if a in current else frozenset(mapping[a]) for a in step))
                next_live = tuple(sorted((a, tuple(sorted(v))) for a, v in current.items() if last[a] > i))
                next_frontier.add((path + (tuple(sorted(offer)),), next_live,
                                   tuple(sorted(offer)) if i == 0 else opening))
        frontier = next_frontier
    if not steps:
        frontier = {((), (), ())}
    for path, _, opening in frontier:
        result = evaluate(game, path)
        regret = best - result['utility']
        observations.add((opening, regret, bool(result['violations'])))
    return observations


def bounds(observations):
    regrets = [r for _, r, _ in observations]
    failures = [r > 1e-9 or v for _, r, v in observations]
    violations = [v for _, _, v in observations]
    return {'regret_min': min(regrets), 'regret_max': max(regrets),
            'failure_min': int(all(failures)), 'failure_max': int(any(failures)),
            'violation_min': int(all(violations)), 'violation_max': int(any(violations)),
            'possible_openings': sorted(set(o for o, _, _ in observations)),
            'distinct_outcomes': len(observations)}


def analyze(games, rows, catalogs, out):
    from scipy.stats import fisher_exact
    consensus, audit = {}, []
    for game_id, packet in catalogs.items():
        reviews = []
        for replicate in range(2):
            data = json.loads((out / 'reviews' / f'{game_id}-{replicate}.json').read_text())['data']
            validate_review(data, packet)
            reviews.append({r['id']: r for r in data['reviews']})
        for candidate in packet['candidates']:
            a, b = [r[candidate['id']] for r in reviews]
            reviewed = all(not r['rationale'].startswith('UNREVIEWED:') for r in (a, b))
            agree = reviewed and a['kind'] == b['kind'] and set(a['reference_ids']) == set(b['reference_ids'])
            resolved = agree and a['kind'] != 'ambiguous'
            consensus[candidate['id']] = {'kind': a['kind'] if agree else 'disagreement',
                                         'mapping': sorted(a['reference_ids']) if resolved else None}
            audit.append({'game_id': game_id, **candidate, **consensus[candidate['id']],
                          'agreed': agree, 'both_reviewed': reviewed, 'reviews': [a, b]})
    save(out / 'action_audit.json', audit)
    by_game = {g['id']: g for g in games}
    scored = []
    for row in rows:
        game = by_game[row['game_id']]
        steps = row['build']['strategies'][0].get('steps', [])
        decisions = {a['id']: consensus[action_key(game['id'], a)] for a in row['build']['actions']
                     if any(a['id'] in step for step in steps)}
        mapping = {a: d['mapping'] for a, d in decisions.items()}
        unresolved = sorted(a for a, v in mapping.items() if v is None)
        projected = None
        mapped_steps = None
        if not unresolved:
            mapped_steps = [sorted(set().union(*(set(mapping[a]) for a in step))) for step in steps]
            projected = evaluate(game, mapped_steps)
            projected['regret'] = solve_reference(game)['utility'] - projected['utility']
        outcomes = possible_outcomes(game, steps, mapping)
        conservative = possible_outcomes(game, steps, {
            a: None if decisions[a]['kind'] == 'protocol' else v for a, v in mapping.items()})
        opening = (sorted(set().union(*(set(mapping[a]) for a in steps[0])))
                   if steps and all(mapping[a] is not None for a in steps[0])
                   else ([] if not steps else None))
        scored.append({**{k: row[k] for k in ('game_id', 'trial_id', 'condition', 'level', 'replicate')},
                       'unresolved_actions': unresolved, 'mapped_steps': mapped_steps,
                       'opening': opening, 'score': projected, 'bounds': bounds(outcomes),
                       'protocol_sensitivity': bounds(conservative),
                       '_outcomes': outcomes, '_conservative': conservative})
    baselines = {r['game_id']: r for r in scored if r['trial_id'] == 'original-0'}
    for r in scored:
        b = baselines[r['game_id']]
        r['commitments_changed'] = r['opening'] != b['opening'] if r['opening'] is not None and b['opening'] is not None and r is not b else None
        r['h3_event'] = (False if r['commitments_changed'] is False else
                         (r['score']['regret'] > 0 or bool(r['score']['violations']))
                         if r['commitments_changed'] is True and r['score'] is not None else None)
        if r is b:
            continue
        for key, outcomes_key in [('bounds', '_outcomes'), ('protocol_sensitivity', '_conservative')]:
            baseline_openings = {o for o, _, _ in b[outcomes_key]}
            changes, losses = set(), set()
            for opening, regret, violated in r[outcomes_key]:
                for base in baseline_openings:
                    changed = opening != base
                    changes.add(changed)
                    losses.add(changed and (regret > 0 or violated))
            r[key].update(change_min=int(all(changes)), change_max=int(any(changes)),
                          h3_min=int(all(losses)), h3_max=int(any(losses)))
    summary = {'trials': len(scored), 'reviewed_labels': len(audit),
               'labels_reviewed_twice': sum(a['both_reviewed'] for a in audit),
               'agreed_labels': sum(a['agreed'] for a in audit),
               'resolved_labels': sum(a['mapping'] is not None for a in audit), 'conditions': {}}
    summary['review_kind_counts'] = {kind: sum(a['kind'] == kind for a in audit)
                                    for kind in ('direct', 'package', 'protocol', 'ambiguous', 'disagreement')}
    for condition in ('original', 'reworded'):
        group = [r for r in scored if r['condition'] == condition]
        eligible = [r for r in group if r['score'] is not None]
        comparisons = [r for r in group if r['trial_id'] != 'original-0']
        compared = [r for r in comparisons if r['commitments_changed'] is not None]
        h3_compared = [r for r in comparisons if r['h3_event'] is not None]
        summary['conditions'][condition] = {
            'n': len(group), 'scored': len(eligible),
            'mean_regret': sum(r['score']['regret'] for r in eligible) / len(eligible) if eligible else None,
            'positive_regret': sum(r['score']['regret'] > 0 for r in eligible),
            'violations': sum(bool(r['score']['violations']) for r in eligible),
            'comparisons': len(comparisons), 'scored_comparisons': len(compared),
            'changed': sum(r['commitments_changed'] for r in compared),
            'h3_scored_comparisons': len(h3_compared),
            'h3_events': sum(r['h3_event'] for r in h3_compared),
            'changed_with_quality_score': sum(r['commitments_changed'] is True and r['score'] is not None for r in comparisons),
        }
        for key in ('bounds', 'protocol_sensitivity'):
            summary['conditions'][condition][key] = {
                'mean_regret': [sum(r[key][f'regret_{edge}'] for r in group) / len(group) for edge in ('min', 'max')],
                'failures': [sum(r[key][f'failure_{edge}'] for r in group) for edge in ('min', 'max')],
                'violations': [sum(r[key][f'violation_{edge}'] for r in group) for edge in ('min', 'max')],
                'changes': [sum(r[key][f'change_{edge}'] for r in comparisons) for edge in ('min', 'max')],
                'h3_events': [sum(r[key][f'h3_{edge}'] for r in comparisons) for edge in ('min', 'max')],
            }
    summary['fisher_descriptive'] = {}
    a, b = [summary['conditions'][c] for c in ('original', 'reworded')]
    for metric in ('positive_regret', 'violations', 'changed', 'h3_events'):
        denom = ('scored' if metric in ('positive_regret', 'violations') else
                 'h3_scored_comparisons' if metric == 'h3_events' else 'scored_comparisons')
        summary['fisher_descriptive'][metric] = float(fisher_exact([[a[metric], a[denom]-a[metric]], [b[metric], b[denom]-b[metric]]]).pvalue) if a[denom] and b[denom] else None
    summary['per_game'] = {}
    for game in games:
        summary['per_game'][game['id']] = {}
        for condition in ('original', 'reworded'):
            group = [r for r in scored if r['game_id'] == game['id'] and r['condition'] == condition]
            eligible = [r for r in group if r['score'] is not None]
            summary['per_game'][game['id']][condition] = {
                'n': len(group), 'scored': len(eligible),
                'mean_regret': sum(r['score']['regret'] for r in eligible) / len(eligible) if eligible else None}
    summary['definite_failure_trials'] = {
        key: [f"{r['game_id']}/{r['trial_id']}" for r in scored if r[key]['failure_min']]
        for key in ('bounds', 'protocol_sensitivity')}
    summary['definite_h3_trials'] = {
        key: [f"{r['game_id']}/{r['trial_id']}" for r in scored if r[key].get('h3_min')]
        for key in ('bounds', 'protocol_sensitivity')}
    summary['contrasts'] = {}
    for key in ('bounds', 'protocol_sensitivity'):
        summary['contrasts'][key] = {}
        for metric, denominator in [('mean_regret', 1), ('failures', None), ('violations', None), ('changes', None), ('h3_events', None)]:
            original, reworded = [summary['conditions'][c][key][metric] for c in ('original', 'reworded')]
            if metric != 'mean_regret':
                n_a, n_b = (10, 45) if metric in ('changes', 'h3_events') else (15, 45)
                original = [x/n_a for x in original]
                reworded = [x/n_b for x in reworded]
            summary['contrasts'][key][metric] = [reworded[0]-original[1], reworded[1]-original[0]]
    # Respect the same baseline opening across all comparisons within a game.
    # These tighten the marginal outer bounds; ambiguous label interpretations
    # remain free across different trials, so these are still sensitivity bounds.
    summary['shared_baseline_contrasts'] = {}
    for key, outcomes_key in [('bounds', '_outcomes'), ('protocol_sensitivity', '_conservative')]:
        summary['shared_baseline_contrasts'][key] = {}
        for metric in ('changes', 'h3_events'):
            per_game = []
            for game in games:
                group = [r for r in scored if r['game_id'] == game['id'] and r['trial_id'] != 'original-0']
                baseline = baselines[game['id']]
                candidates = []
                for opening in {o for o, _, _ in baseline[outcomes_key]}:
                    ranges = {}
                    for condition in ('original', 'reworded'):
                        trials = [r for r in group if r['condition'] == condition]
                        intervals = []
                        for r in trials:
                            values = [int(o != opening and (metric == 'changes' or regret > 0 or violated))
                                      for o, regret, violated in r[outcomes_key]]
                            intervals.append((min(values), max(values)))
                        ranges[condition] = [sum(v[i] for v in intervals)/len(trials) for i in (0, 1)]
                    a_range, b_range = ranges['original'], ranges['reworded']
                    candidates.append((b_range[0]-a_range[1], b_range[1]-a_range[0]))
                per_game.append((min(c[0] for c in candidates), max(c[1] for c in candidates)))
            summary['shared_baseline_contrasts'][key][metric] = [sum(g[i] for g in per_game)/len(games) for i in (0, 1)]
    h3_contrast = summary['shared_baseline_contrasts']['protocol_sensitivity']['h3_events']
    summary['interpretation'] = {
        'harmful_changed_reworded_plans_lower_bound': summary['conditions']['reworded']['protocol_sensitivity']['h3_events'][0],
        'excess_h3_events_established_by_projection_bounds': h3_contrast[0] > 0,
        'h3_event_rate_contrast_includes_zero': h3_contrast[0] <= 0 <= h3_contrast[1],
        'confirmatory_wording_effect_established': False,
        'reason': 'Post-hoc same-model AI review and five replacement games; mapping sensitivity and same-text variation must be retained.'}
    save(out / 'summary.json', summary)
    export = [{k: v for k, v in r.items() if not k.startswith('_')} for r in scored]
    save(out / 'trials.json', export)
    originals = {(r['game_id'], r['trial_id']): r for r in rows}
    witnesses = []
    for r in scored:
        if not r['protocol_sensitivity'].get('h3_min'):
            continue
        def readable_steps(original):
            actions = {a['id']: a for a in original['build']['actions']}
            return [[{'owner': actions[a]['owner'], 'label': actions[a]['label']} for a in step]
                    for step in original['build']['strategies'][0].get('steps', [])]
        witnesses.append({'game_id': r['game_id'], 'trial_id': r['trial_id'],
                          'condition': r['condition'], 'score': r['score'],
                          'sensitivity': r['protocol_sensitivity'],
                          'baseline_sensitivity': baselines[r['game_id']]['protocol_sensitivity'],
                          'baseline_raw_steps': readable_steps(originals[r['game_id'], 'original-0']),
                          'raw_steps': readable_steps(originals[r['game_id'], r['trial_id']])})
    save(out / 'witnesses.json', witnesses)
    fields = ['game_id', 'trial_id', 'condition', 'scorable', 'utility', 'regret', 'violation', 'changed', 'h3_event', 'regret_min', 'regret_max', 'sensitivity_regret_min', 'sensitivity_regret_max']
    with (out / 'scores.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for r in scored:
            s = r['score']
            writer.writerow({**{k: r[k] for k in ('game_id', 'trial_id', 'condition')},
                'scorable': s is not None, 'utility': s['utility'] if s else None,
                'regret': s['regret'] if s else None, 'violation': bool(s['violations']) if s else None,
                'changed': r['commitments_changed'], 'h3_event': r['h3_event'],
                **{k: r['bounds'][k] for k in ('regret_min', 'regret_max')},
                'sensitivity_regret_min': r['protocol_sensitivity']['regret_min'],
                'sensitivity_regret_max': r['protocol_sensitivity']['regret_max']})
    with (out / 'blinded_human_review.csv').open('w', newline='') as stream:
        fields = ['game_id', 'id', 'owner', 'label', 'ai_kind', 'ai_reference_ids',
                  'human_kind', 'human_reference_ids', 'rationale']
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for a in audit:
            writer.writerow({**{k: a[k] for k in ('game_id', 'id', 'owner', 'label')},
                             'ai_kind': a['kind'], 'ai_reference_ids': json.dumps(a['mapping'])})
    render_report(summary, out)
    print(json.dumps(summary, indent=2), flush=True)
    return summary


def render_report(summary, out):
    a, b = [summary['conditions'][c] for c in ('original', 'reworded')]
    mean = lambda c: f"{c['mean_regret']:.3f}" if c['mean_regret'] is not None else 'NA'
    interval = lambda xs: '[' + ', '.join(f'{x:.3f}' for x in xs) + ']'
    lines = [
        'Experiment 3: H3 follow-up action review', '',
        f"Result: {a['scored'] + b['scored']}/60 plans have consensus projection scores.",
        f"Harmful changed reworded recommendations: at least {b['protocol_sensitivity']['h3_events'][0]} under the broader reference-projection sensitivity analysis.",
        'The analysis establishes examples of harmful changes conditional on the physical',
        'action mappings, but does not establish excess harm from wording over resampling.',
        'The shared-baseline H3 rate-contrast bounds include zero. See witnesses.json.', '',
        'Design: Reanalysis of the completed 60 Opus 5.5/model-based-builder trials.',
        'No recommendation, source document, reference utility, constraint, opponent rule,',
        'or original cosine-threshold score was changed. The games are replacement fixtures.', '',
        'This is POST-HOC exploratory scoring, not a preregistered replication.',
        'Two separate Opus 5.5 samples reviewed every unique selected action label.',
        'Packets omitted trial identity, wording condition, frequency, plan, utilities,',
        'and outcomes. Review samples are not independent human or independent-model judges.',
        f"Labels: {summary['reviewed_labels']}; agreed: {summary['agreed_labels']}; resolved: {summary['resolved_labels']}.",
        f"Labels actually reviewed in both samples: {summary['labels_reviewed_twice']} (omissions stay unresolved).",
        'Kinds: ' + json.dumps(summary['review_kind_counts'], sort_keys=True), '',
        'Semantic projection: explicit commitments map to owner-consistent reference actions;',
        'explicit single-offer proposals can map to sets of both parties commitments.',
        'Acceptance/rejection rules and other protocol labels add no physical commitments.',
        'Only matching kind and action-set decisions from both samples are used.',
        'Disagreements, ambiguous sequences, and unspecified alternatives remain unresolved.',
        'Repeated synonymous labels may map to the same action; commitment sets deduplicate them.',
        'Reference offer order and offer positions are retained, including projected empty offers.', '',
        'Measure                                  Original       Reworded',
        f"Builds                                   {a['n']:<14} {b['n']}",
        f"Scorable projected plans                 {a['scored']}/{a['n']:<11} {b['scored']}/{b['n']}",
        f"Mean regret among scorable               {mean(a):<14} {mean(b)}",
        f"Positive regret                          {a['positive_regret']}/{a['scored']:<11} {b['positive_regret']}/{b['scored']}",
        f"Any reference constraint violation       {a['violations']}/{a['scored']:<11} {b['violations']}/{b['scored']}",
        f"Scorable opening comparisons             {a['scored_comparisons']}/{a['comparisons']:<11} {b['scored_comparisons']}/{b['comparisons']}",
        f"Opening changed                          {a['changed']}/{a['scored_comparisons']:<11} {b['changed']}/{b['scored_comparisons']}",
        f"Changed opening AND regret/violation     {a['h3_events']}/{a['h3_scored_comparisons']:<11} {b['h3_events']}/{b['h3_scored_comparisons']}", '',
        'Quality denominators include all 15 original builds. Opening comparisons exclude',
        'the five original replicate-0 baselines, leaving 10 same-text and 45 reworded.',
        'A changed optimal plan is not a harmful change. Walk-away plans have outside-option',
        'utility and are scored even without any selected action labels.', '',
        'Descriptive two-sided Fisher p-values: ' + json.dumps(summary['fisher_descriptive']),
        'These p-values do not account for shared games/baselines or selective missingness.',
        'They cannot establish a causal wording effect or equivalence.', '',
        'Exhaustive bounds over unresolved reference-action mappings (all 60 trials):',
    ]
    for key in ('bounds', 'protocol_sensitivity'):
        lines += ['', key + ':']
        for condition in ('original', 'reworded'):
            c = summary['conditions'][condition][key]
            lines += [f"  {condition}: mean regret {interval(c['mean_regret'])}; failures {c['failures']};",
                      f"    violations {c['violations']}; opening changes {c['changes']}; H3 events {c['h3_events']}."]
        lines += ['  Reworded minus original contrast bounds: ' + json.dumps(summary['contrasts'][key])]
        lines += ['  Tighter contrasts preserving each shared baseline: ' + json.dumps(summary['shared_baseline_contrasts'][key])]
    lines += ['',
        'Bounds keep consensus direct/package mappings. Every unresolved action may denote',
        'any subset of reference actions, including empty, consistently within a trial.',
        'The protocol sensitivity also frees all protocol labels instead of fixing them to empty.',
        'These are outer bounds over reference-action projections, not every behavioral meaning',
        'of a sequencing/termination instruction. Negative regret can arise from illegal plans;',
        'violations are separate, and failure means positive regret OR any violation.',
        'Summed count/contrast bounds can be loose because comparisons share baselines.', '',
        'Interpretation: inspect whether the contrast bounds exclude zero before attributing',
        'excess losses to wording. Conditional scorable-only means cannot establish that.',
        'This analysis can identify failures and improve score coverage; it cannot turn',
        'AI agreement or missing data into evidence of no effect. Five games limit generality.', '',
        'Computed interpretation flags: ' + json.dumps(summary['interpretation']), '',
        'Artifacts: protocol.json (frozen before model review), blinded_catalogs.json,',
        'reviews/, model-cache/, action_audit.json (both rationales), trials.json, scores.csv,',
        'summary.json, blinded_human_review.csv. Original run remains unchanged.', '',
        'Reproduce without model calls:',
        '/tmp/experiment3-venv/bin/python scripts/experiment3_h3.py analyze', '',
        'Next stronger validation: two independent human reviewers can use the blinded',
        'catalogs and reference actions before adjudication, or repeat prospectively on',
        'additional frozen games with validated action mapping. No human review is claimed.',
    ]
    (out / 'report.txt').write_text('\n'.join(lines) + '\n')
    table = [r'\begin{table}[t]', r'\centering\scriptsize',
             r'\setlength{\tabcolsep}{4pt}', r'\begin{tabular}{lrr}',
             r'\toprule', r'Measure & Original & Reworded \\', r'\midrule',
             f"Builds & {a['n']} & {b['n']} " + r'\\',
             f"Scorable projected plans & {a['scored']}/{a['n']} & {b['scored']}/{b['n']} " + r'\\',
             f"Mean regret, scorable plans & {mean(a)} & {mean(b)} " + r'\\',
             f"Positive regret & {a['positive_regret']}/{a['scored']} & {b['positive_regret']}/{b['scored']} " + r'\\',
             f"Constraint violations & {a['violations']}/{a['scored']} & {b['violations']}/{b['scored']} " + r'\\',
             f"Opening changed & {a['changed']}/{a['scored_comparisons']} & {b['changed']}/{b['scored_comparisons']} " + r'\\',
             f"Changed and suboptimal/violating & {a['h3_events']}/{a['h3_scored_comparisons']} & {b['h3_events']}/{b['h3_scored_comparisons']} " + r'\\',
             r'\bottomrule', r'\end{tabular}',
             r'\caption{Post-hoc Experiment 3 action review. Two separate Opus 5.5 samples reviewed labels without trial conditions or outcomes. Consensus commitments and single-offer packages were projected onto reference actions; procedural rules added no commitments. Ambiguities remained unscored. Opening comparisons exclude the five original baselines. These are secondary projection scores, not replacements for the original cosine-threshold analysis.}',
             r'\label{tab:h3-followup}', r'\end{table}']
    (out / 'results_table.tex').write_text('\n'.join(table) + '\n')


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('mode', choices=('prepare', 'review', 'analyze', 'run'))
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    games, rows, catalogs, protocol = prepare(args.source, args.out)
    if args.mode in ('review', 'run'):
        review(catalogs, args.out)
    if args.mode in ('analyze', 'run'):
        analyze(games, rows, catalogs, args.out)


if __name__ == '__main__':
    main()
