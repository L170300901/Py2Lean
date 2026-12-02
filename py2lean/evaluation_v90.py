"""Offline evaluation of frozen V8.2.5 reports. No API or Lean execution."""
import argparse
import csv
import json
from pathlib import Path
from statistics import mean
from .custom_case import load


def metrics(rows):
    bugs=[r for r in rows if r['buggy']]
    fixed=[r for r in rows if not r['buggy']]
    def avg(xs): return mean(xs) if xs else None
    return dict(n=len(rows),buggy=len(bugs),fixed=len(fixed),
        **{f'top{k}':avg([int(0<r['hit_rank']<=k) for r in bugs]) for k in (1,3,5)},
        mrr=avg([1/r['hit_rank'] if r['hit_rank'] else 0 for r in bugs]),
        fpr=avg([int(bool(r['ranking'])) for r in fixed]),
        empty_bug_ranking=avg([int(not r['ranking']) for r in bugs]))


def rankings(report):
    # Paired retrospective evidence ablation, not independent executions.
    trials=report.get('trials',[])
    symbolic=sorted({t['edit']['line'] for t in trials if t['result']['consistent'] and not t['result']['violations']})
    proposed=report['ranking']
    return {'symbolic_replay':symbolic,'proposed':proposed}


def evaluate(manifest,root):
    rows=[]; seen=set()
    for item in manifest:
        key=(item['case'],item['repeat'])
        if key in seen: raise ValueError('Duplicate case/repeat')
        seen.add(key)
        case=load(root/item['case'])
        report=json.loads((root/item['report']).read_text())
        if report['fingerprint']!=case.fingerprint or report['case']!=case.name: raise ValueError('Report/case mismatch')
        truth=item['fault_lines']; buggy=item['buggy']
        if type(buggy) is not bool or bool(truth)!=buggy or any(type(x) is not int or x<1 for x in truth): raise ValueError('Invalid labels')
        if any(x>len((case.root/'source.py').read_text().splitlines()) for x in truth): raise ValueError('Label outside source')
        for method,ranking in rankings(report).items():
            hit=next((i for i,line in enumerate(ranking,1) if line in truth),0)
            rows.append(dict(case=item['case'],repeat=item['repeat'],mode=report['mode'],method=method,buggy=buggy,ranking=ranking,hit_rank=hit,status=report['status'],consistent=report.get('original',{}).get('consistent'),proved=report.get('original',{}).get('proof',{}).get('proved')))
    return rows


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--manifest',required=True); p.add_argument('--root',default='.'); p.add_argument('--out',required=True); a=p.parse_args()
    rows=evaluate(json.loads(Path(a.manifest).read_text()),Path(a.root)); out=Path(a.out); out.mkdir(parents=True,exist_ok=False)
    summary=[dict(mode=mode,method=method,**metrics([r for r in rows if r['mode']==mode and r['method']==method])) for mode,method in sorted({(r['mode'],r['method']) for r in rows})]
    (out/'results.json').write_text(json.dumps(rows,indent=2)); (out/'summary.json').write_text(json.dumps(summary,indent=2))
    for name,data in [('summary',summary),('localization',rows)]:
        if data:
            with (out/(name+'.csv')).open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=list(data[0])); w.writeheader(); w.writerows(data)
    print(json.dumps(summary,indent=2))

if __name__=='__main__': main()
