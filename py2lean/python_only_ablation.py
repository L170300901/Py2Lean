"""Offline Python-only baselines, independent of Lean verification results."""
import json
import math
from pathlib import Path
from .localize import ROOT, execution
from .replay_baseline import executable_rule
from .exception_replay import collect_exceptions
from .ranking_ablation import evaluate, original_ranker, original_lean_ranker, write_csv
from .exception_reranking import exception_ranker

BASE = ROOT.parent / 'results/localization-v2'
OUT = ROOT.parent / 'results/python-only-ablation'
ALPHA, BETA = .75, .5

def rank(row, evidence, use_llm=True, use_coverage=True, use_exception=True):
    if not evidence['failed']:
        return [], set()
    coverage = evidence['coverage'] if use_coverage else {}
    exceptions = evidence['exception_scores'] if use_exception else {}
    bonus = {n: ALPHA/i for i,n in enumerate(row.get('ranking', []),1)} if use_llm else {}
    candidates = set(coverage) | set(bonus) | {n for n,v in exceptions.items() if v > 0}
    return sorted(candidates, key=lambda n: (-(coverage.get(n,0)+bonus.get(n,0)+BETA*exceptions.get(n,0)),n))[:5], candidates

def collect(case, path, digest):
    rows = execution(case, path, digest)
    rule = executable_rule(case)
    counts = {}
    failed = 0
    for inputs, observed, lines in rows:
        bad = observed != rule(inputs)
        failed += bad
        for n in lines:
            b,t = counts.get(n,(0,0))
            counts[n] = (b+bad,t+1)
    ev = collect_exceptions(case,str(path),digest)
    if ev['failed'] != failed or ev['passed'] + failed != len(rows):
        raise ValueError('Replay disagreement')
    return dict(ev, coverage={n:b/math.sqrt(failed*t) for n,(b,t) in counts.items() if b})

def main():
    load = lambda p: json.loads(p.read_text())
    plan = load(BASE/'plan.json')
    rows = load(BASE/'scores.json')
    labels = load(ROOT/'localization/line_labels.json')
    py = [r for r in rows if r['method']=='python']
    lean = [r for r in rows if r['method']=='lean']
    jobs = {(j['case'],j['version']):j for j in plan['jobs'] if j['method']=='python'}
    evidence = {}
    for key,j in sorted(jobs.items()):
        evidence[key] = collect(key[0],(ROOT/j['source']).resolve(),j['source_sha256'])
        print(key, 'violations:', evidence[key]['failed'])
    results, details = [], []
    def add(rs,fn,name):
        a,b = evaluate(rs,labels,fn,name)
        results.append(a); details.extend(b)
    add(py,original_ranker,'Gemini Only')
    for name,flags in [('Python Coverage Only',(False,True,False)),('Gemini + Coverage',(True,True,False)),('Gemini + Exception',(True,False,True)),('Gemini + Coverage + Exception (No Lean)',(True,True,True))]:
        add(py,lambda r:rank(r,evidence[(r['case'],r['version'])],*flags),name)
    add(lean,original_lean_ranker,'Original Proposed')
    add(lean,lambda r:exception_ranker(r,evidence,BETA),'Proposed + Exception')
    OUT.mkdir(parents=True,exist_ok=True)
    write_csv(OUT/'comparison.csv',results); write_csv(OUT/'per_case.csv',details)
    (OUT/'summary.json').write_text(json.dumps(results,indent=2))
    (OUT/'evidence.json').write_text(json.dumps({f'{c}-{v}':e for (c,v),e in evidence.items()},indent=2))
    print(f'{"Method":<44} {"Case T1":>8} {"Rep T1":>8} {"T3":>8} {"T5":>8} {"MRR":>8} {"Alarms":>8}')
    for r in results:
        print(f'{r["method"]:<44} {r["case_top1"]:8.1f} {r["repeat_top1"]:8.1f} {r["case_top3"]:8.1f} {r["case_top5"]:8.1f} {r["mrr_at_5"]:8.3f} {r["fixed_alarm_cases"]:8d}')
    print('New API calls: 0; Results:',OUT)

if __name__=='__main__':
    main()
