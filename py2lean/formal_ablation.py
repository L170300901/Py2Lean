import argparse,json,csv
from pathlib import Path
from .localize import ROOT

def main():
    p=argparse.ArgumentParser(); p.add_argument('report',type=Path); a=p.parse_args()
    rows=json.loads(a.report.read_text()); labels=json.loads((ROOT/'localization/line_labels.json').read_text())
    methods=['gemini','gemini_coverage','gemini_exception','combined','original','python_diagnostic','formal_diagnostic','formal_ambiguity']
    bugs=[r for r in rows if r['version']=='buggy']; fixed=[r for r in rows if r['version']=='fixed']; results=[]
    for m in methods:
        ranks=[]
        for r in bugs:
            truth=set(labels[r['case']]['lines']); ranking=r.get('rankings',{}).get(m,[])
            ranks.append(next((i for i,l in enumerate(ranking,1) if l in truth),0))
        n=len(bugs) or 1
        result=dict(method=m,buggy_jobs=len(bugs),top1=sum(x==1 for x in ranks)/n,top3=sum(0<x<=3 for x in ranks)/n,top5=sum(0<x<=5 for x in ranks)/n,mrr=sum(1/x for x in ranks if x)/n,fixed_alarms=sum(bool(r.get('rankings',{}).get(m,[])) for r in fixed),fixed_jobs=len(fixed),missing_jobs=sum(m not in r.get('rankings',{}) for r in rows))
        results.append(result); print(result)
    out=a.report.parent/'ablation.csv'
    with out.open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(results[0])); w.writeheader(); w.writerows(results)
    print('Python candidate executions:',sum(r.get('candidate_python_executions',0) for r in rows)); print('Ambiguous proved models:',sum(g['ambiguous'] for r in rows for g in r.get('formal_groups',[])))
if __name__=='__main__': main()
