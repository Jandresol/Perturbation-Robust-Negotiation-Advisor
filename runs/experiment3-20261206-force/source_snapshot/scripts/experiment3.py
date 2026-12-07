"""Experiment 3 replacement replication (original reference games were unavailable).

    python scripts/experiment3.py          # freeze manifest and exhaustive optima; no API calls
    python scripts/experiment3.py --run    # 60 trials, resumable in the same output directory

Install requirements-engines.txt first. The run forces Bedrock/Opus 5.5 for
extraction, paraphrasing, and building, without editing .env or default.yaml.
The frozen config and isolated caches live under --out. Each original and each
accepted light/moderate/heavy document receives three independent extractions
and builds. Baseline is original replicate 0: ten same-text comparisons and
45 reworded comparisons. This is a new study, not recovery of the report run.

Matching uses owner-preserving one-to-one maximum-weight embedding cosine >= .8.
Unmatched selected actions make utility, regret, and opening comparison missing;
all candidate scores are logged. Constraints are checked on attempted offers,
utility on the accepted prefix under the fixed opponent rule. Illegal plans can
have negative raw regret; their violations are reported separately. Any tied
optimal legal plan receives zero regret. Fisher tests concern binary commitment
changes, any violation, and positive regret; shared games/baselines mean these
are descriptive, not independent-trial confirmatory tests.

Shuffle and distance-matched B4 controls are omitted from this initial run.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from negotiator.game.decision_quality import solve_reference, evaluate, align_actions


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f'.{threading.get_ident()}.tmp')
    temp.write_text(json.dumps(value, indent=2) + '\n')
    temp.replace(path)


def summarize(out, games):
    from scipy.stats import fisher_exact
    rows = []
    for game in games:
        baseline = out / game['id'] / 'original-0.json'
        if not baseline.exists():
            continue
        base = json.loads(baseline.read_text())
        for path in sorted((out / game['id']).glob('*.json')):
            if path.name == baseline.name:
                continue
            row = json.loads(path.read_text())
            if 'score' not in row:
                continue
            row['commitments_changed'] = (row['opening'] != base['opening']) if row['opening'] is not None and base['opening'] is not None else None
            rows.append(row)
    summary = {'complete':len(rows)==55, 'expected_comparisons':55, 'comparisons':len(rows), 'conditions':{},
               'note':'10 same-text and 45 reworded vs original replicate 0. Fisher tests are descriptive: repeated trials share five games and baselines.'}
    for condition in ('original','reworded'):
        group = [r for r in rows if r['condition']==condition]
        summary['conditions'][condition] = {'n':len(group), 'unscorable':sum(r['score'] is None for r in group)}
        for metric, predicate in [('commitments_changed',lambda r:r['commitments_changed']), ('constraint_violations',lambda r:bool(r['score']['violations']) if r['score'] else None), ('positive_regret',lambda r:r['score']['regret'] > 1e-9 if r['score'] else None)]:
            vals = [predicate(r) for r in group]
            vals = [v for v in vals if v is not None]
            summary['conditions'][condition][metric]={'events':sum(vals),'scored':len(vals)}
        regrets = [r['score']['regret'] for r in group if r['score'] is not None]
        summary['conditions'][condition]['mean_regret'] = sum(regrets)/len(regrets) if regrets else None
    summary['fisher_two_sided']={}
    for metric in ('commitments_changed','constraint_violations','positive_regret'):
        a,b=[summary['conditions'][c][metric] for c in ('original','reworded')]
        summary['fisher_two_sided'][metric]=float(fisher_exact([[a['events'],a['scored']-a['events']],[b['events'],b['scored']-b['events']]]).pvalue) if a['scored'] and b['scored'] else None
    # Quality uses every trial, including baseline builds; opening changes
    # above exclude self-comparisons with those baselines.
    trials=[]
    for g in games:
        for path in (out/g['id']).glob('*.json'):
            row=json.loads(path.read_text())
            if 'score' in row: trials.append({**row,'game_id':g['id'],'trial_id':path.stem})
    summary['all_trials']={'saved':len(trials),'conditions':{}}
    for condition in ('original','reworded'):
        group=[r for r in trials if r['condition']==condition]
        scored=[r['score'] for r in group if r['score'] is not None]
        summary['all_trials']['conditions'][condition]={
            'n':len(group),'scored':len(scored),'unscorable':len(group)-len(scored),
            'constraint_violations':sum(bool(r['violations']) for r in scored),
            'positive_regret':sum(r['regret']>1e-9 for r in scored),
            'mean_regret':sum(r['regret'] for r in scored)/len(scored) if scored else None}
    summary['all_trials']['fisher_two_sided']={}
    a,b=[summary['all_trials']['conditions'][c] for c in ('original','reworded')]
    for metric in ('constraint_violations','positive_regret'):
        summary['all_trials']['fisher_two_sided'][metric]=float(fisher_exact(
            [[a[metric],a['scored']-a[metric]],[b[metric],b['scored']-b[metric]]]).pvalue) if a['scored'] and b['scored'] else None
    fields=['game_id','trial_id','condition','level','replicate','seed','scorable',
            'commitments_changed','utility','regret','constraint_violation','unmatched_selected','opening']
    baselines={r['game_id']:r['opening'] for r in trials if r['trial_id']=='original-0'}
    table=[]
    for r in sorted(trials,key=lambda r:(r['game_id'],r['trial_id'])):
        score=r['score']; base=baselines.get(r['game_id'])
        changed=(r['opening']!=base) if r['trial_id']!='original-0' and r['opening'] is not None and base is not None else ''
        table.append({**{k:r.get(k,'') for k in fields},'scorable':score is not None,
                      'commitments_changed':changed,'utility':score['utility'] if score else '',
                      'regret':score['regret'] if score else '',
                      'constraint_violation':bool(score['violations']) if score else '',
                      'unmatched_selected':json.dumps(r.get('unmatched_selected',[])),
                      'opening':json.dumps(r['opening']) if r['opening'] is not None else ''})
    temp=out/f'scores.{threading.get_ident()}.tmp'
    with temp.open('w',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields)
        writer.writeheader(); writer.writerows(table)
    temp.replace(out/'scores.csv')
    save(out/'summary.json',summary)
    return summary


def check_document(original, candidate, cfg):
    """Check the document and apply force-word checks to its constraint sentences.

    Applying red_line=True to a whole document incorrectly treats an unrelated
    'may be at most three offers' as a change to a prohibition elsewhere.
    """
    from negotiator.reword import filter as meaning
    from negotiator.reword.embed import sentences, cosine
    result = meaning.check(original, candidate, cfg)
    constraints = [line for line in original.splitlines()
                   if any(marker in line for marker in ('must never', 'requires prior', 'cannot both'))]
    candidates = sentences(candidate)
    checks = []
    for source in constraints:
        match = max(candidates, key=lambda text: cosine(source, text, cfg['encoder']))
        checks.append({'original':source, 'matched':match,
                       **meaning.check(source, match, cfg, red_line=True)})
    result['constraints'] = checks
    if any(not c['accepted'] for c in checks):
        result.update(accepted=False, reject_reason=result['reject_reason'] or 'constraint_sentence')
    return result


def main():
    ap=argparse.ArgumentParser(__doc__)
    ap.add_argument('--run',action='store_true')
    ap.add_argument('--rescore',action='store_true',help='Recompute alignment and reference scores from saved builds; no API calls')
    ap.add_argument('--summarize',action='store_true',help='Recompute available results without model calls')
    ap.add_argument('--out',type=Path,default=ROOT/'runs/experiment3-20261206-force')
    args=ap.parse_args()
    games=[json.loads(p.read_text()) for p in sorted((ROOT/'data/experiment3').glob('*.json')) if p.name != 'solutions.json']
    solved={g['id']:solve_reference(g) for g in games}
    if solved != json.loads((ROOT/'data/experiment3/solutions.json').read_text()):
        raise RuntimeError('Reference solutions differ from the frozen fixture solutions')
    manifest={'provenance':'New replication fixtures, not recovered report artifacts',
              'fixture_sha256':hashlib.sha256(json.dumps(games,sort_keys=True).encode()).hexdigest(),
              'model':'us.anthropic.claude-opus-5-5','provider':'bedrock','cache_scope':'experiment3-20261206-force-v1',
              'replicates':3,'stage_runs':3,'generation':'Existing paraphrase_doc operator with preserve_force=True; constraint sentences checked separately','controls':'Original repeats; optional shuffle/noise omitted to limit cost.',
              'reference_solutions':solved}
    args.out.mkdir(parents=True,exist_ok=True)
    path=args.out/'manifest.json'
    if path.exists() and json.loads(path.read_text())!=manifest:
        raise RuntimeError('Manifest differs; choose a new output directory')
    save(path,manifest)
    if args.rescore:
        os.environ.setdefault('HF_HOME','/tmp/experiment3-huggingface')
        from negotiator.reword.embed import embed
        cfg=json.loads((args.out/'config.json').read_text())
        for g in games:
            for path in sorted((args.out/g['id']).glob('*.json')):
                row=json.loads(path.read_text())
                if 'build' not in row: continue
                built=row['build']; actions=built['actions']
                vectors=embed([a['label'] for a in actions]+[a['label'] for a in g['actions']],cfg['filter']['encoder'])
                mapping,log=align_actions(actions,g['actions'],vectors[:len(actions)] @ vectors[len(actions):].T)
                steps=built['strategies'][0].get('steps') or []
                unknown=sorted({a for step in steps for a in step if a not in mapping})
                mapped=[[mapping[a] for a in step] for step in steps] if not unknown else None
                score=evaluate(g,mapped) if mapped is not None else None
                if score is not None: score['regret']=solved[g['id']]['utility']-score['utility']
                if row['matches']!=log:
                    row.setdefault('initial_matches',row['matches'])
                    row.setdefault('initial_score',row['score'])
                row.update(matches=log,unmatched_selected=unknown,mapped_steps=mapped,
                           opening=sorted(mapping[a] for a in steps[0]) if steps and all(a in mapping for a in steps[0]) else ([] if not steps else None),score=score)
                save(path,row)
        print(json.dumps(summarize(args.out,games),indent=2)); return
    if args.summarize:
        print(json.dumps(summarize(args.out,games),indent=2)); return
    if not args.run:
        print(json.dumps(manifest,indent=2)); return
    import yaml
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env')
    os.environ.update(HUIT_PROVIDER='bedrock',HUIT_MODEL=manifest['model'],CACHE_SCOPE=manifest['cache_scope'])
    os.environ.setdefault('HF_HOME','/tmp/experiment3-huggingface')
    from negotiator import llm
    # Isolate the older model cache too: it does not include CACHE_SCOPE in its key.
    llm.CACHE_DIR=args.out/'model-cache'
    if not (os.getenv('ANTHROPIC_API_KEY') or os.getenv('HUIT_API_KEY')):
        raise RuntimeError('No gateway key configured')
    from backend.inference import AnalysisService
    from negotiator.game import compare
    from negotiator.reword import operators, filter as meaning
    from negotiator.reword.embed import embed
    cfg=yaml.safe_load((ROOT/'configs/default.yaml').read_text())
    cfg['game'].update(model=manifest['model'],n_runs=3)
    cfg['llm']['model']=manifest['model']
    config_path=args.out/'config.json'
    if config_path.exists() and json.loads(config_path.read_text())!=cfg:
        raise RuntimeError('Configuration changed; choose a new output directory')
    save(config_path,cfg)
    # The gateway can leave a structured-output request open indefinitely.
    llm._clients[cfg['llm']['base_url']]=llm._get_client(cfg['llm']['base_url']).with_options(timeout=90.0,max_retries=1)
    service=AnalysisService(args.out/'analysis.sqlite')
    # Schedule independent trials together, keeping the configured global API cap.
    request_slots=threading.BoundedSemaphore(cfg['game']['parallel'])
    transport=service.transport
    def extraction_call(*args, **kwargs):
        with request_slots:
            return transport(*args, **kwargs)
    def model_call(*args, **kwargs):
        with request_slots:
            return llm.complete_json(*args, **kwargs)
    # Keep the built-in transport identity so AnalysisService logs each call once.
    service._request=extraction_call
    service.transport=service._request
    cfg['complete_json']=model_call
    for gi,g in enumerate(games):
        folder=args.out/g['id']; folder.mkdir(exist_ok=True)
        texts={'original':g['document']}
        for li,level in enumerate(('light','moderate','heavy')):
            vp=folder/f'variant-{level}.json'
            if vp.exists():
                variant=json.loads(vp.read_text())
            else:
                attempts=[]
                previous=folder/f'filter-{level}.json'
                if previous.exists():
                    for prior in json.loads(previous.read_text()):
                        attempts.append({**prior, 'previous_filter':prior['filter'],
                                         'filter':check_document(g['document'],prior['text'],cfg['filter'])})
                accepted=[a for a in attempts if a['filter']['accepted'] and a['text']!=g['document']]
                save(previous,attempts)
                for attempt in range(len(attempts),32):
                    if accepted: break
                    candidates,meta=operators.reword('paraphrase_doc',g['document'],level,1,cfg['llm'],10000+gi*1000+li*100+attempt,preserve_force=True)
                    for text in candidates:
                        check=check_document(g['document'], text, cfg['filter'])
                        attempts.append({'text':text,'filter':check,'meta':meta,'seed':10000+gi*1000+li*100+attempt})
                    save(folder/f'filter-{level}.json',attempts)
                    accepted=[a for a in attempts if a['filter']['accepted'] and a['text']!=g['document']]
                    if accepted: break
                if not accepted: raise RuntimeError(f'No accepted {level} rewording for {g["id"]}')
                variant=accepted[0];save(vp,variant)
            texts[level]=variant['text']
        def trial(ti, level, text, rep):
            target=folder/f'{level}-{rep}.json'
            if target.exists(): return
            seed=100000+gi*10000+ti*1000+rep*100
            print(f'{g["id"]} {level} replicate {rep}, seed {seed}',flush=True)
            source={'id':'rolecard','text':text,'replicate':seed}
            extraction=service.document(source)
            facts=extraction['analysis']['claims']
            built=compare._build(facts,g['players'],{'id':'rolecard','text':text},cfg,seed)
            actions=built['actions']
            vectors=embed([a['label'] for a in actions]+[a['label'] for a in g['actions']],cfg['filter']['encoder'])
            mapping,log=align_actions(actions,g['actions'],vectors[:len(actions)] @ vectors[len(actions):].T)
            plan=built['strategies'][0];steps=plan.get('steps') or []
            unknown=sorted({a for step in steps for a in step if a not in mapping})
            mapped=[[mapping[a] for a in step] for step in steps] if not unknown else None
            score=evaluate(g,mapped) if mapped is not None else None
            if score is not None: score['regret']=solved[g['id']]['utility']-score['utility']
            row={'game_id':g['id'],'condition':'original' if level=='original' else 'reworded','level':level,'replicate':rep,'seed':seed,'extraction':extraction,'build':built,'matches':log,'unmatched_selected':unknown,'mapped_steps':mapped,'opening':sorted(mapping[a] for a in steps[0]) if steps and all(a in mapping for a in steps[0]) else ([] if not steps else None),'score':score}
            save(target,row)
            summarize(args.out,games)
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures=[pool.submit(trial,ti,level,text,rep)
                     for ti,(level,text) in enumerate(texts.items()) for rep in range(3)]
            for future in futures:
                future.result()
    print(json.dumps(summarize(args.out,games),indent=2))


if __name__=='__main__':
    main()
