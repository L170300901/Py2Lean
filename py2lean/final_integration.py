"""Offline retrospective integration. Never calls a model or changes rankings."""
import argparse, ast, csv, hashlib, json
from collections import Counter
from decimal import Decimal
from pathlib import Path

# V6.2 has no solver-only matched arm: never fabricate one.
METHODS={'gemini':'gemini','execution':'python_diagnostic','symbolic':None,'proposed':'formal_ambiguity'}

def read(p): return json.loads(p.read_text())
def digest(b): return hashlib.sha256(b).hexdigest()
def write(p,x): p.write_text(json.dumps(x,indent=2,ensure_ascii=False))
def csvout(p,rows):
    keys=list(dict.fromkeys(k for r in rows for k in r))
    with p.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys); w.writeheader(); w.writerows(rows)
def unique(rows,key):
    d={}
    for r in rows:
        k=key(r)
        if k in d: raise ValueError(f'Duplicate: {k}')
        d[k]=r
    return d

def audit(root,plan):
    base=root/'results/localization-v2'; out=[]
    for j in plan['jobs']:
        p=base/'calls'/f"{j['id']}.json"; c=read(p) if p.exists() else None
        source=root/'py2lean'/j['source']; source_ok=source.exists() and digest(source.read_bytes())==j['source_sha256']
        prompt_ok=bool(c and digest(c.get('prompt','').encode())==j['prompt_sha256'])
        model_ok=bool(c and c.get('model')==plan['model']); id_ok=bool(c and c.get('id')==j['id'])
        status='missing_receipt' if c is None else 'incompatible' if not all([source_ok,prompt_ok,model_ok,id_ok]) else 'incomplete' if c.get('status')!='completed' or not c.get('answer') else 'verified_historical'
        out.append(dict(id=j['id'],case=j['case'],version=j['version'],method=j['method'],repeat=j['repeat'],status=status,source_ok=source_ok,prompt_ok=prompt_ok,model_ok=model_ok,id_ok=id_ok,usd=c.get('usd') if c else None,api_seconds=c.get('seconds') if c else None,usage=c.get('usage') if c else None))
    return out

def hit(ranking,truth): return next((i for i,l in enumerate(ranking,1) if l in truth),0)
def metrics(rows):
    bugs=[r for r in rows if r['buggy']]; fixed=[r for r in rows if not r['buggy']]; supported=[r for r in rows if r['status'] not in ('unsupported','not_available')]; b=[r for r in supported if r['buggy']]; f=[r for r in supported if not r['buggy']]
    def avg(xs): return sum(xs)/len(xs) if xs else None
    return dict(planned=len(rows),supported=len(supported),unsupported=sum(r['status']=='unsupported' for r in rows),not_available=sum(r['status']=='not_available' for r in rows),buggy=len(bugs),fixed=len(fixed),top1=avg([r['hit_rank']==1 for r in b]),top3=avg([0<r['hit_rank']<=3 for r in b]),top5=avg([0<r['hit_rank']<=5 for r in b]),mrr=avg([1/r['hit_rank'] if r['hit_rank'] else 0 for r in b]),top1_all=None if any(r['status']=='not_available' for r in bugs) else avg([r['hit_rank']==1 for r in bugs]),fpr=avg([bool(r['ranking']) for r in f]))

def integrate(root,out):
    base=root/'results/localization-v2'; plan=read(base/'plan.json'); jobs=unique(plan['jobs'],lambda r:r['id']); labels=read(root/'py2lean/localization/line_labels.json'); scores=unique(read(base/'scores.json'),lambda r:r['id']); audits=audit(root,plan); csvout(out/'cache_audit.csv',audits)
    frozen={p:(root/'py2lean'/p).exists() and digest((root/'py2lean'/p).read_bytes())==h for p,h in plan['frozen'].items()}; write(out/'audit.json',dict(receipts=dict(Counter(r['status'] for r in audits)),frozen=frozen,note='Historical prompt identity only; not V9.2 prompt compatibility. Missing receipts cannot be independently verified.'))
    if not all(frozen.values()) or not all(r['source_ok'] for r in audits): raise ValueError('Frozen source or specification mismatch')
    v62=root/'results/formal-v62'/('-'.join(sorted(plan['cases']))+'-r0-p12-l20-round_robin')/'report.json'; hist=unique(read(v62),lambda r:r['id']); formal=unique(read(root/'results/formal-v41/all-rall-b1/report.json'),lambda r:r['id']); rows=[]; complexity=[]; failures=[]; proofs=[]
    for j in jobs.values():
        if j['method']!='lean': continue
        k=j['id']; h=hist.get(k,{}); f=formal.get(k,{}); buggy=j['version']=='buggy'; truth=labels[j['case']]['lines'] if buggy else []; src=(root/'py2lean'/j['source']).read_text(); tree=ast.parse(src); pyid=k.replace('-lean-','-python-');
        complexity.append(dict(case=j['case'],version=j['version'],repeat=j['repeat'],sloc=sum(bool(l.strip()) for l in src.splitlines()),ast_nodes=sum(1 for _ in ast.walk(tree)),branch_proxy=sum(isinstance(n,(ast.If,ast.IfExp,ast.For,ast.While,ast.BoolOp)) for n in ast.walk(tree)),domain_size=f.get('domain_size')))
        for method,field in METHODS.items():
            ranking=h.get('rankings',{}).get(field) if field else None
            status='not_available' if ranking is None else 'recorded'
            rows.append(dict(dataset='historical_v62',case=j['case'],repeat=j['repeat'],buggy=buggy,method=method,status=status,ranking=ranking or [],hit_rank=hit(ranking or [],truth),origin=field,cache_status=scores.get(pyid,{}).get('call_status')))
        proofs.append(dict(case=j['case'],repeat=j['repeat'],buggy=buggy,status=f.get('status','missing'),symbolic_identity=f.get('symbolic_identity'),bounded_proof=f.get('bounded_proof'),reproduced=f.get('status')=='counterexample_reproduced',mutation_proved=sum(t.get('proof_status')=='proved' for t in h.get('lean_trials',[])),ranking_changed=h.get('rankings',{}).get('python_diagnostic')!=h.get('rankings',{}).get('formal_ambiguity'),formal_error=h.get('formal_error')))
        for reason,flag in [('generation_incomplete',f.get('status')=='generation_incomplete'),('formal_error',bool(h.get('formal_error'))),('localization_miss',buggy and hit(h.get('rankings',{}).get('formal_ambiguity',[]),truth)==0),('top1_miss',buggy and hit(h.get('rankings',{}).get('formal_ambiguity',[]),truth)!=1)]:
            if flag: failures.append(dict(dataset='historical',case=j['case'],repeat=j['repeat'],version=j['version'],reason=reason))
    original=[]
    for r in scores.values():
        buggy=r['version']=='buggy'; ranking=r.get('ranking',[]); original.append(dict(case=r['case'],repeat=r['repeat'],buggy=buggy,method=r['method'],status=r['status'],ranking=ranking,hit_rank=hit(ranking,labels[r['case']]['lines'] if buggy else [])))
    csvout(out/'original_localization_summary.csv',[dict(method=m,**metrics([r for r in original if r['method']==m])) for m in ('python','lean')])
    controlled=read(root/'results/final-v92/mock-01/results.json'); unique(controlled,lambda r:(r['case'],r['repeat'],r['method']))
    for r in controlled:
        rows.append(dict(dataset='controlled_mock',**{k:r[k] for k in ('case','repeat','buggy','method','status','ranking','hit_rank','level')}))
        if r['status'] in ('unsupported','error','generation_incomplete','translation_mismatch'): failures.append(dict(dataset='controlled_mock',case=r['case'],repeat=r['repeat'],method=r['method'],reason=r['status']))
    summary=[dict(dataset=d,method=m,**metrics([r for r in rows if r['dataset']==d and r['method']==m])) for d in ('historical_v62','controlled_mock') for m in METHODS]; csvout(out/'localization.csv',rows); csvout(out/'summary.csv',summary); csvout(out/'historical_complexity.csv',complexity); csvout(out/'proof_details.csv',proofs); csvout(out/'failures.csv',failures); csvout(out/'scalability.csv',read(root/'results/final-v92/mock-01/summary.json')); write(out/'controlled_proof.json',read(root/'results/final-v92/mock-01/proof_contribution.json'))
    write(out/'historical_proof.json',dict(fixed_symbolic_proved=sum(not r['buggy'] and r['symbolic_identity']=='proved' for r in proofs),fixed_total=sum(not r['buggy'] for r in proofs),buggy_reproduced=sum(r['buggy'] and r['reproduced'] for r in proofs),buggy_total=sum(r['buggy'] for r in proofs),ranking_changes=sum(r['ranking_changed'] for r in proofs),note='V4.1 original proofs and V6.2 mutation proofs are distinct retrospective experiments. No matched solver-only arm.'))
    write(out/'cost.json',dict(new_api_calls=0,historical_score_estimated_usd=str(sum((Decimal(str(r['usd'])) for r in scores.values() if r.get('usd') is not None),Decimal(0))),available_receipt_estimated_usd=str(sum((Decimal(str(r['usd'])) for r in audits if r['usd'] is not None),Decimal(0))),missing_receipts=sum(r['status']=='missing_receipt' for r in audits),controlled=read(root/'results/final-v92/mock-01/cost.json'),historical_v62_seconds=sum(r.get('seconds',0) for r in hist.values()),note='Historical score costs and receipt costs overlap; do not add. Not lifetime project cost. V6.2 runtime shared across ablations.'))
    write(out/'provenance.json',dict(historical=str(v62.relative_to(root)),formal='results/formal-v41/all-rall-b1/report.json',controlled='results/final-v92/mock-01/results.json',limitations=['Historical execution arm uses cached Gemini and Python diagnostics; proposed uses V6.2 formal ambiguity ranking, not V9.2 runner.','Symbolic historical arm unavailable: no matched solver-only experiment.','Controlled rankings are mock and not accuracy evidence.','Historical data reused during development; no held-out generalization claim.','Historical receipts missing for some jobs; recorded rankings are not independently authenticated.']))
    return summary

def figures(out,summary):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    for dataset in ('historical_v62','controlled_mock'):
        rs=[r for r in summary if r['dataset']==dataset]; fig,ax=plt.subplots(figsize=(7,4)); ax.bar([r['method'] for r in rs],[r['supported']/r['planned'] for r in rs]); ax.set_ylim(0,1.1); ax.set_ylabel('Recorded / planned'); ax.set_title(dataset+' — evaluation coverage'); fig.tight_layout(); fig.savefig(out/f'{dataset}_coverage.png',dpi=180); plt.close(fig)
    rs=[r for r in summary if r['dataset']=='historical_v62' and r['top1'] is not None]; fig,ax=plt.subplots(figsize=(7,4)); ax.bar([r['method'] for r in rs],[r['top1'] for r in rs]); ax.set_ylim(0,1.1); ax.set_ylabel('Top-1 (repeat-level)'); ax.set_title('Historical V6.2 retrospective (not held-out)'); fig.tight_layout(); fig.savefig(out/'historical_top1.png',dpi=180); plt.close(fig)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=Path.cwd()); p.add_argument('--out',type=Path,required=True); p.add_argument('--no-figures',action='store_true'); a=p.parse_args(); a.out.mkdir(parents=True,exist_ok=False); s=integrate(a.root,a.out)
    if not a.no_figures: figures(a.out,s)
    print(json.dumps(s,indent=2)); print('New API calls: 0')
if __name__=='__main__': main()
