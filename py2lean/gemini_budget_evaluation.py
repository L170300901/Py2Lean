"""V7.1 paired direct-generation vs cached formal-model pilot."""
import argparse,json,random,time
from pathlib import Path
from decimal import Decimal
from fractions import Fraction
from datetime import datetime
from .direct_candidates import parse_candidates,prioritize

def main():
    from . import formal_localization_v6 as v6, gemini
    from .localize import prompt
    from .symbolic_constraints import search
    from .controlled_budget_evaluation import replay
    from .budget_analysis import summarize
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cases',nargs='+',choices=sorted(v6.INTERFACES),default=['M12']); p.add_argument('--repeat',type=int,choices=[0,1,2,3],default=2)
    p.add_argument('--budgets',nargs='+',type=int,default=[1,2,4,8,16]); p.add_argument('--seeds',type=int,default=10)
    p.add_argument('--mode',choices=['mock','paid'],default='mock'); p.add_argument('--max-calls',type=int,default=2); p.add_argument('--budget',type=Decimal,default=Decimal('0.25')); p.add_argument('--max-tokens',type=int,default=2048)
    a=p.parse_args()
    if min(a.budgets)<1 or min(a.seeds,a.max_calls,a.max_tokens)<1 or not a.budget.is_finite() or a.budget<=0: p.error('positive limits required')
    plan=json.loads((v6.BASE/'plan.json').read_text()); scores={r['id']:r for r in json.loads((v6.BASE/'scores.json').read_text())}; rp=v6.CONFIG/'public_rules.json'
    if v6.digest(rp.read_bytes())!=plan['frozen']['localization/public_rules.json']: raise ValueError('Frozen requirements changed')
    rules=json.loads(rp.read_text()); jobs=[j for j in plan['jobs'] if j['method']=='lean' and j['case'] in a.cases and (not a.repeat or j['repeat']==a.repeat)]
    if not jobs: raise ValueError('No jobs')
    if a.mode=='paid' and len(jobs)>a.max_calls: p.error('Selected jobs exceed max-calls; no requests sent')
    prepared=[]
    for j in jobs:
        c=j['case']; path=v6.ROOT/j['source']; rows=list(dict.fromkeys(v6.grid(c)))
        if v6.digest(path.read_bytes())!=j['source_sha256']: raise ValueError('Frozen source changed')
        domain='\n'.join(f'{i}: '+', '.join(str(Fraction(x)) for x in r) for i,r in enumerate(rows))
        msg=prompt(c,path.read_text(),'python')+f'\nOverride output format: return only JSON {{"indices": [...]}}. Select up to {max(a.budgets)} distinct domain row indices in priority order likely to violate the requirement. If no violation is suspected return an empty list. Do not return line rankings or code.\nDomain rows (zero-based):\n'+domain
        reserve=(Decimal(len(msg.encode())+1024)*gemini.INPUT+Decimal(a.max_tokens+2048)*gemini.OUTPUT)/Decimal(1000000)
        prepared.append((j,path,rows,msg,reserve))
    total=sum(x[4] for x in prepared)
    if a.mode=='paid' and total>a.budget: p.error(f'Estimated reservation {total} exceeds budget; no requests sent')
    out=v6.ROOT.parent/'results/gemini-budget-v71'/a.mode/datetime.now().strftime('%Y%m%d-%H%M%S-%f'); out.mkdir(parents=True,exist_ok=False)
    records=[]; meta=[]; calls=0; spent=Decimal(0); unknown=False
    for j,path,rows,msg,reserve in prepared:
        c=j['case']; start=time.monotonic(); ids=[]; error=None; cost=None; response=None
        receipt=dict(id=j['id'],prompt=msg,reserved_usd=str(reserve),mode=a.mode,status='reserved')
        dest=out/(j['id']+'.json'); dest.write_text(json.dumps(receipt,indent=2))
        try:
            if a.mode=='paid':
                if unknown or spent+reserve>a.budget: raise RuntimeError('Budget guard stopped request')
                calls+=1
                try: response=gemini.google('interactions',{'model':gemini.MODEL,'input':msg,'store':False,'generation_config':{'max_output_tokens':a.max_tokens,'thinking_level':'low'}})
                except Exception: unknown=True; raise
                cost=gemini.estimate_usd(response.get('usage'))
                if cost is None: unknown=True
                else: spent+=Decimal(cost)
            else:
                response={'status':'completed','steps':[{'type':'model_output','content':[{'type':'text','text':json.dumps({'indices':[0]})}]}]}
            ids=parse_candidates(response,len(rows),max(a.budgets))
        except Exception as e: error=type(e).__name__+': '+str(e)
        direct_seconds=time.monotonic()-start
        receipt.update(status='error' if error else 'parsed',response=response,error=error,cost_usd=cost,indices=ids,seconds=direct_seconds); dest.write_text(json.dumps(receipt,indent=2))
        start=time.monotonic(); candidate=None; solver_error=None; info={}; provenance={}
        try:
            expr,provenance=v6.load_expression(j,path,scores); candidate,info=search(v6.INTERFACES[c].parameters,expr,rules[c]['expected'],rows)
        except Exception as e: solver_error=str(e)
        solver_seconds=time.monotonic()-start
        meta.append(dict(id=j['id'],direct_error=error,direct_indices=ids,direct_seconds=direct_seconds,cost_usd=cost,solver_error=solver_error,solver_info=info,provenance=provenance,solver_seconds=solver_seconds))
        rule=v6.executable_rule(c)
        for seed in range(a.seeds):
            order=rows.copy(); random.Random(seed).shuffle(order)
            for method,seq,prep,fallback in [('random',order,0,False),('gemini_mock' if a.mode=='mock' else 'gemini_guided',prioritize(rows,ids,order),direct_seconds,not ids),('solver_guided',([candidate]+[r for r in order if r!=candidate]) if candidate is not None else order,solver_seconds,candidate is None)]:
                for b in a.budgets:
                    r=replay(seq,b,lambda:v6.pilot_function(c,path),rule)
                    records.append(dict(id=j['id'],case=c,version=j['version'],repeat=j['repeat'],seed=seed,budget=b,method=method,**r,preparation_seconds=prep,total_seconds=prep+r['seconds'],fallback=fallback))
        print(j['id'], 'direct:',ids,'error:',error,'solver:',info.get('solver_status'),flush=True)
        (out/'report.json').write_text(json.dumps(dict(config={**vars(a),'budget':str(a.budget)},jobs=meta,records=records,new_api_calls=calls,known_cost_usd=str(spent),unknown_cost=unknown,estimated_reservation_usd=str(total)),indent=2))
    summarize(records); print('API calls:',calls,'known USD:',spent,'unknown cost:',unknown); print(out/'report.json')
if __name__=='__main__': main()
