"""Exploratory cached-receipt ablation, not a prospective evaluation."""
import hashlib
import json
from pathlib import Path
from decimal import Decimal
from .ranking_ablation import evaluate, rerank, original_ranker, original_lean_ranker, write_csv
from .exception_reranking import exception_ranker
from .integrated_localization import integrate, validate_receipt
from .feedback_study_v2 import source_for
from .gemini import MODEL

ROOT=Path(__file__).resolve().parent.parent

def load(p): return json.loads(p.read_text())

def main():
    base=ROOT/'results/localization-v2'
    rows=load(base/'scores.json'); jobs={j['id']:j for j in load(base/'plan.json')['jobs']}
    python=[r for r in rows if r['method']=='python']; lean=[r for r in rows if r['method']=='lean']
    lookup={(r['case'],r['version'],r['repeat']):r for r in python}
    raw=load(ROOT/'results/exception-ablation/exception_evidence.json')
    evidence={}; receipts={}; audit=[]
    folder=ROOT/'results/feedback-v2/paid'/MODEL
    for r in lean:
        key=(r['case'],r['version']); job=jobs[r['id']]; source=source_for(job)
        if key not in evidence and '-'.join(key) in raw:
            e=raw['-'.join(key)]
            if e['source_hash']!=hashlib.sha256(source.read_bytes()).hexdigest(): raise ValueError('Exception source mismatch')
            evidence[key]=dict(e,exception_scores={int(k):v for k,v in e['exception_scores'].items()})
        for arm in ('recovery','lean_feedback'):
            p=folder/(r['id']+'-'+arm+'.json')
            if p.exists():
                rec=load(p); validate_receipt(rec,r,lookup[(*key,r['repeat'])],job,arm); receipts[r['id'],arm]=rec
    results=[]; details=[]
    def add(name, data, ranker):
        result, d=evaluate(data,labels,ranker,name); results.append(result); details.extend(d)
    labels=load(ROOT/'py2lean/localization/line_labels.json')
    add('Gemini Only',python,original_ranker)
    add('Original Proposed',lean,original_lean_ranker)
    add('Candidate Union',lean,lambda r:rerank(r,.75,True))
    add('Exception Ranking',lean,lambda r:exception_ranker(r,evidence,.5))
    def combined(r, feedback):
        rank,candidates,used=integrate(r,evidence,receipts.get((r['id'],'recovery')),receipts.get((r['id'],'lean_feedback')) if feedback else None)
        if feedback: audit.append(dict(id=r['id'],used=used,ranking=rank))
        return rank,candidates
    add('Cached Recovery + Exception',lean,lambda r:combined(r,False))
    add('Cached Full Integration (exploratory)',lean,lambda r:combined(r,True))
    out=ROOT/'results/integrated-ablation'; out.mkdir(parents=True,exist_ok=True)
    write_csv(out/'comparison.csv',results); write_csv(out/'per_case.csv',details)
    used=[receipts[a['id'],arm] for a in audit for arm in a['used']]
    costs=[r.get('usd') for r in used]
    report=dict(exploratory=True,api_calls=0,used_cached_receipts=len(used),used_receipt_cost_usd=str(sum(map(Decimal,costs),Decimal(0))) if all(c is not None for c in costs) else None,results=results,audit=audit)
    (out/'summary.json').write_text(json.dumps(report,indent=2))
    print(f"{'Method':42} {'Case T1':>8} {'Rep T1':>8} {'T3':>8} {'T5':>8} {'MRR':>7} {'Alarms':>7}")
    for r in results: print(f"{r['method']:42} {r['case_top1']:8.1f} {r['repeat_top1']:8.1f} {r['case_top3']:8.1f} {r['case_top5']:8.1f} {r['mrr_at_5']:7.3f} {r['fixed_alarm_cases']:7}")
    print('Cached receipts used:',len(used),'New API calls: 0'); print('Results:',out)

if __name__=='__main__': main()
