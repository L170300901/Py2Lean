"""Batch evaluation with shared LLM inputs; fixture mode never calls API."""
import argparse,csv,json,time
from decimal import Decimal
from pathlib import Path
from .custom_case import load
from .custom_agent import generation_prompt,model_answer
from .gemini_response_parser import extract_text
from .evaluation_baselines import METHODS,run,complexity
from .evaluation_v90 import metrics

def ranking(raw,n):
    x=json.loads(raw.strip().removeprefix('```json').removesuffix('```').strip())['lines']
    if not isinstance(x,list) or len(x)>5 or any(type(i)!=int or not 1<=i<=n for i in x) or len(set(x))!=len(x): raise ValueError('Invalid ranking')
    return x

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--manifest',required=True); p.add_argument('--out',required=True); p.add_argument('--mode',choices=['mock','paid'],default='mock'); p.add_argument('--paid',action='store_true'); p.add_argument('--repeats',type=int,default=1); p.add_argument('--max-calls',type=int,default=4); p.add_argument('--budget',type=Decimal,default=Decimal('.4')); p.add_argument('--max-tokens',type=int,default=2048); p.add_argument('--max-executions',type=int,default=10000); p.add_argument('--max-mutations',type=int,default=12); p.add_argument('--rounds',type=int,default=3); p.add_argument('--timeout',type=int,default=15); a=p.parse_args()
    if (a.mode=='paid')!=a.paid or min(a.repeats,a.max_calls,a.max_tokens,a.max_executions,a.max_mutations,a.rounds,a.timeout)<1 or not a.budget.is_finite() or a.budget<=0: p.error('Invalid mode or limits')
    items=json.loads(Path(a.manifest).read_text()); out=Path(a.out); out.mkdir(parents=True,exist_ok=False); rows=[]; budget=None
    if a.paid:
        from .agent_live import Budget
        budget=Budget(a,out)
    seen=set()
    for item in items:
        c=load(item['case']); source=(c.root/'source.py').read_text(); n=len(source.splitlines()); truth=item['fault_lines']; buggy=item['buggy']
        if c.root in seen or type(buggy)!=bool or bool(truth)!=buggy or any(type(i)!=int or not 1<=i<=n for i in truth): raise ValueError('Invalid or duplicate case')
        seen.add(c.root)
        for repeat in range(1,a.repeats+1):
            lines=[]; expr=None; errors={}; start=time.monotonic(); calls=0 if budget is None else budget.calls
            try:
                raw=json.dumps({'lines':item['mock_lines']}) if not a.paid else extract_text(budget.request('Return only JSON {"lines": [up to five suspicious source line numbers]}, empty if no bug. Source lines start at 1. '+generation_prompt(c,item['function']).split('\n',1)[1]))
                lines=ranking(raw,n)
            except Exception as e: errors['ranking']=str(e)
            try:
                raw=json.dumps({'expr':item['mock_subject']}) if not a.paid else extract_text(budget.request(generation_prompt(c,item['function'])))
                expr=model_answer(raw,c)
            except Exception as e: errors['model']=str(e)
            shared_seconds=time.monotonic()-start
            for method in METHODS:
                start=time.monotonic(); folder=out/f'case-{len(seen)}-r{repeat}-{method}'
                r=run(c,item['function'],method,lines,expr,folder,a.max_mutations,a.max_executions,a.rounds,a.timeout)
                if 'ranking' in errors or (method in ('symbolic','proposed') and 'model' in errors): r.update(status='generation_incomplete',ranking=[])
                r.update(case=item['case'],fingerprint=c.fingerprint,repeat=repeat,mode=a.mode,buggy=buggy,hit_rank=next((i for i,x in enumerate(r['ranking'],1) if x in truth),0),seconds=time.monotonic()-start,shared_generation_seconds=shared_seconds,shared_api_calls=0 if budget is None else budget.calls-calls,generation_errors=errors,**complexity(source))
                rows.append(r); (out/'results.json').write_text(json.dumps(rows,indent=2,ensure_ascii=False))
            if budget and budget.unknown: break
        if budget and budget.unknown: break
    summary=[dict(method=m,**metrics([r for r in rows if r['method']==m])) for m in METHODS]
    (out/'summary.json').write_text(json.dumps(summary,indent=2)); (out/'budget.json').write_text(json.dumps(dict(api_calls=0 if budget is None else budget.calls,reserved_usd='0' if budget is None else str(budget.reserved),unknown_cost=False if budget is None else budget.unknown,planned_jobs=len(items)*a.repeats*4,completed_jobs=len(rows)),indent=2))
    for name,data in [('summary',summary),('localization',rows)]:
        if data:
            with (out/(name+'.csv')).open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=sorted(set().union(*(r.keys() for r in data)))); w.writeheader(); w.writerows(data)
    print(json.dumps(summary,indent=2))
if __name__=='__main__': main()
