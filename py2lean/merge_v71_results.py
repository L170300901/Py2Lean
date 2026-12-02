import argparse,json,csv
from pathlib import Path
from decimal import Decimal
from collections import defaultdict

def merge(paths,baseline):
    reports=[json.loads(p.read_text()) for p in paths]; records=[]; jobs={}
    for r in reports:
        if r['config']['mode']!='paid' or r['config']['repeat']!=2: raise ValueError('Expected paid repeat 2')
        for j in r['jobs']:
            if j['id'] in jobs: raise ValueError('Duplicate job '+j['id'])
            jobs[j['id']]=j
        records.extend(r['records'])
    expected={f'M{i:02d}-{v}-lean-2' for i in range(1,21) for v in ('buggy','fixed')}
    if set(jobs)!=expected: raise ValueError('Incomplete job set')
    base=json.loads(baseline.read_text()); records.extend(r for r in base['records'] if r['method'] in ('boundary','python_guided'))
    groups=defaultdict(list); seen=set()
    for r in records:
        key=(r['id'],r['method'],r['seed'],r['budget'])
        if key in seen or r['id'] not in expected: raise ValueError('Duplicate or unexpected trial')
        seen.add(key); groups[r['method'],r['budget']].append(r)
    methods={'random','boundary','python_guided','gemini_guided','solver_guided'}
    if set(groups)!={(m,b) for m in methods for b in (1,2,4,8,16)}: raise ValueError('Missing groups')
    summary=[]
    for (m,b),rs in sorted(groups.items()):
        if {(r['id'],r['seed']) for r in rs}!={(j,s) for j in expected for s in range(10)}: raise ValueError('Incomplete trials')
        bug=[r for r in rs if r['version']=='buggy']; fixed=[r for r in rs if r['version']=='fixed']
        summary.append(dict(method=m,budget=b,detected=sum(r['detected'] for r in bug),buggy_trials=len(bug),rate=sum(r['detected'] for r in bug)/len(bug),executions=sum(r['executions'] for r in bug),fixed_detections=sum(r['detected'] for r in fixed),fixed_trials=len(fixed),error_trials=sum(bool(r['errors']) for r in rs)))
    return dict(summary=summary,jobs=list(jobs.values()),new_api_calls=sum(r['new_api_calls'] for r in reports),known_cost_usd=str(sum(Decimal(r['known_cost_usd']) for r in reports)),unknown_cost=any(r['unknown_cost'] for r in reports))

def main():
    p=argparse.ArgumentParser(); p.add_argument('reports',nargs=3,type=Path); p.add_argument('--baseline',required=True,type=Path); p.add_argument('--out',type=Path,default=Path('results/merged-v71')); a=p.parse_args(); result=merge(a.reports,a.baseline); a.out.mkdir(parents=True,exist_ok=True)
    with (a.out/'summary.json').open('x') as f: json.dump(result,f,indent=2)
    with (a.out/'summary.csv').open('x') as f:
        w=csv.DictWriter(f,fieldnames=list(result['summary'][0])); w.writeheader(); w.writerows(result['summary'])
    for r in result['summary']: print(r)
if __name__=='__main__': main()
