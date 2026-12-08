import json
from pathlib import Path

from negotiator.game.decision_quality import evaluate, solve_reference, align_actions

ROOT = Path(__file__).resolve().parents[1]


def game(name):
    return json.loads((ROOT / 'data/experiment3' / f'{name}.json').read_text())


def test_unique_and_tied_optima():
    assert solve_reference(game('exchange'))['terminal_sets'] == [['deliver', 'fund']]
    tied = solve_reference(game('tied_routes'))
    assert tied['utility'] == 5
    assert tied['terminal_sets'] == [['fund', 'rail'], ['fund', 'road']]
    for plan in tied['plans']:
        assert evaluate(game('tied_routes'), plan)['utility'] == 5


def test_rejection_stops_plan():
    result = evaluate(game('exchange'), [['deliver'], ['fund']])
    assert result['rejected']
    assert result['accepted'] == []
    assert result['utility'] == 0


def test_dependencies_checked_at_each_offer():
    result = evaluate(game('permit_dependency'), [['permit'], ['inspect', 'operate']])
    assert 'dependency:permit' in result['violations']
    assert not evaluate(game('permit_dependency'), [['inspect', 'permit', 'operate']])['violations']


def test_forbidden_action_is_not_silently_removed():
    result = evaluate(game('confidentiality'), [['publish', 'deliver']])
    assert 'forbidden:publish' in result['violations']


def test_alignment_is_one_to_one_owner_aware_and_allows_unmatched():
    actions = [{'id':'a','label':'a','owner':'us'}, {'id':'b','label':'b','owner':'us'}, {'id':'c','label':'c','owner':'opp'}]
    refs = [{'id':'x','label':'x','owner':'us'}, {'id':'y','label':'y','owner':'opp'}]
    mapping, log = align_actions(actions, refs, [[.9,.99],[.85,.7],[.99,.79]])
    assert mapping == {'a':'x'}
    assert len(log) == 3
    assert log[1]['match'] is None


def test_frozen_reference_solutions():
    solutions = json.loads((ROOT/'data/experiment3/solutions.json').read_text())
    assert {k:v['utility'] for k,v in solutions.items()} == {
        'exchange':5, 'tied_routes':5, 'permit_dependency':5, 'confidentiality':5, 'joint_project':10}
    for name, expected in solutions.items():
        assert solve_reference(game(name)) == expected


def test_summary_does_not_count_unmatched_actions_as_success(tmp_path):
    from scripts.experiment3 import summarize
    g = game('exchange')
    folder = tmp_path/g['id']
    folder.mkdir()
    baseline = {'condition':'original','opening':['fund','deliver'],'score':{'utility':5,'violations':[],'regret':0}}
    for name,row in [('original-0',baseline),('original-1',baseline),
                     ('light-0',{'condition':'reworded','opening':None,'score':None}),
                     ('light-1',{'condition':'reworded','opening':[], 'score':{'utility':0,'violations':[],'regret':5}})]:
        (folder/f'{name}.json').write_text(json.dumps(row))
    result = summarize(tmp_path,[g])
    assert not result['complete']
    assert result['comparisons'] == 3
    condition = result['conditions']['reworded']
    assert condition['unscorable'] == 1
    assert condition['positive_regret'] == {'events':1,'scored':1}
    assert condition['commitments_changed'] == {'events':1,'scored':1}
    assert condition['mean_regret'] == 5
    assert result['all_trials']['saved'] == 4
    assert result['all_trials']['conditions']['original']['n'] == 2
    import csv
    with (tmp_path/'scores.csv').open() as stream:
        exported={r['trial_id']:r for r in csv.DictReader(stream)}
    assert exported['light-0']['scorable'] == 'False'
    assert exported['light-0']['regret'] == ''
    assert exported['light-1']['regret'] == '5'


def test_builder_opponent_owner_name_is_normalized():
    mapping, _ = align_actions([{'id':'a','label':'deliver','owner':'opponent'}],
                               [{'id':'r','label':'deliver','owner':'opp'}], [[.99]])
    assert mapping == {'a':'r'}
