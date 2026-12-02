"""Fresh paired Python/Lean scalar generation, shared Z3, bounded replay. No proof claims."""
import argparse,json,time,random
from decimal import Decimal
from datetime import datetime
from .python_symbolic_model import parse_response

def main():
    from . import formal_localization_v6 as v6,gemini
    from .localize import prompt,definition
    from .gemini_response_parser import extract_text
    from .symbolic_constraints import search
    from .controlled_budget_evaluation import replay
    from .budget_analysis import summarize
    p=argparse.ArgumentParser(); p.add_argument('--cases',nargs='+',choices=sorted(v6.INTERFACES),default=['M12']); p.add_argument('--repeat',type=int,choices=[1,2,3],default=2); p.add_argument('--mode',choices=['mock','paid'],default='mock'); p.add_argument('--max-calls',type=int,default=4); p.add_argument('--budget',type=Decimal,default=Decimal('0.50')); p.add_argument('--max-tokens',type=int,default=2048); p.add_argument('--seeds',type=int,default=10); p.add_argument('--budgets',nargs='+',type=int,default=[1,2,4,8,16]); a=p.parse_args()
    if min(a.max_calls,a.max_tokens,a.seeds,*a.budgets)<1 or not a.budget.is_finite() or a.budget<=0 or len(set(a.budgets))!=len(a.budgets): p.error('Invalid limits')
    plan=json.loads((v6.BASE/'plan.json').read_text()); rp=v6.CONFIG/'public_rules.json'; rules=json.loads(rp.read_text())
    if v6.digest(rp.read_bytes())!=plan['frozen']['localization/public_rules.json']: raise ValueError('Frozen rules changed')
    prepared=[]
    for j in plan['jobs']:
        if j['method']!='lean' or j['case'] not in a.cases or j['repeat']!=a.repeat: continue
        c=j['case']; path=v6.ROOT/j['source']; rows=list(dict.fromkeys(v6.grid(c))); names=v6.INTERFACES[c].parameters
        if v6.digest(path.read_bytes())!=j['source_sha256']: raise ValueError('Frozen source changed')
        common=prompt(c,path.read_text(),'python')+'\nOverride previous output instructions. Return only JSON {"expr": "..."}. Model observed behavior, retaining bugs. Use exact rational arithmetic (division by zero defined as zero), named inputs, integer literals, arithmetic, comparisons, conjunction/disjunction, conditional expressions. No calls or definitions. Domain rows: '+str(rows)
        for method,syntax in [('python_symbolic','Python expression syntax: a if condition else b; and/or.'),('lean_symbolic','Lean expression syntax: if condition then a else b; ∧/∨.')]:
            msg=common+'\n'+syntax; reserve=(Decimal(len(msg.encode())+1024)*gemini.INPUT+Decimal(a.max_tokens+2048)*gemini.OUTPUT)/Decimal(1000000); prepared.append((j,path,rows,names,method,msg,reserve))
    if not prepared: p.error('No jobs')
    if a.mode=='paid' and (len(prepared)>a.max_calls or sum(x[-1] for x in prepared)>a.budget): p.error('Reservation exceeds limits; no requests sent')
    out=v6.ROOT.parent/'results/symbolic-model-v72'/a.mode/datetime.now().strftime('%Y%m%d-%H%M%S-%f'); out.mkdir(parents=True); records=[]; jobs=[]; spent=Decimal(0); unknown=False; calls=0
    for j,path,rows,names,method,msg,reserve in prepared:
        c=j['case']; start=time.monotonic(); response=None; cost=None; expr=None; canonical=None; candidate=None; info={}; error=None
        dest=out/(j['id']+'-'+method+'.json'); receipt=dict(id=j['id'],method=method,prompt=msg,reserved_usd=str(reserve),status='reserved'); dest.write_text(json.dumps(receipt,indent=2))
        try:
            if a.mode=='paid':
                if unknown or spent+reserve>a.budget: raise RuntimeError('Budget guard stopped request')
                calls+=1
                try: response=gemini.google('interactions',{'model':gemini.MODEL,'input':msg,'store':False,'generation_config':{'max_output_tokens':a.max_tokens,'thinking_level':'low'}})
                except Exception: unknown=True; raise
                cost=gemini.estimate_usd(response.get('usage')); unknown=cost is None
                if cost is not None: spent+=Decimal(cost)
            else: response={'status':'completed','steps':[{'type':'model_output','content':[{'type':'text','text':'{"expr":"0"}'}]}]}
            if method=='python_symbolic': expr,canonical=parse_response(response,names)
            else:
                import re
                raw=extract_text(response); m=re.fullmatch(r'```(?:json)?\s*(.*?)\s*```',raw,re.S|re.I); obj=json.loads(m.group(1) if m else raw)
                if not isinstance(obj,dict) or set(obj)!={'expr'}: raise ValueError('Expected expr only')
                expr=obj['expr']; definition(c,'subject',expr); canonical=expr
        except Exception as e: error=str(e)
        generation=time.monotonic()-start; start=time.monotonic()
        if error is None:
            try: candidate,info=search(names,canonical,rules[c]['expected'],rows)
            except Exception as e: error=str(e)
        solver=time.monotonic()-start; receipt.update(status='error' if error else 'parsed',response=response,expr=expr,canonical=canonical,error=error,cost_usd=cost,generation_seconds=generation,solver_seconds=solver,solver_info=info); dest.write_text(json.dumps(receipt,indent=2)); jobs.append({k:v for k,v in receipt.items() if k not in ('prompt','response')})
        for seed in range(a.seeds):
            order=rows.copy(); random.Random(seed).shuffle(order)
            if candidate is not None: order=[candidate]+[r for r in order if r!=candidate]
            for b in a.budgets:
                r=replay(order,b,lambda:v6.pilot_function(c,path),v6.executable_rule(c)); records.append(dict(id=j['id'],case=c,version=j['version'],repeat=j['repeat'],seed=seed,budget=b,method=method,**r,preparation_seconds=generation+solver,total_seconds=generation+solver+r['seconds'],fallback=candidate is None))
        print(j['id'],method,'error:',error,'solver:',info.get('solver_status'),flush=True)
        (out/'report.json').write_text(json.dumps(dict(config={**vars(a),'budget':str(a.budget)},jobs=jobs,records=records,new_api_calls=calls,known_cost_usd=str(spent),unknown_cost=unknown),indent=2))
    summarize(records); print('API calls:',calls,'known USD:',spent,'unknown cost:',unknown); print(out/'report.json')
if __name__=='__main__': main()
