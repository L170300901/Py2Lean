"""Offline detection benchmark; one execution per attempted input, no oracle-guided ordering."""
import argparse,json,random,time
from fractions import Fraction
from .boundary_testing import boundary_order
from .python_guided_testing import guided_order

METHODS=('random','boundary','python_guided','solver_guided')

def replay(order,budget,make_fn,rule):
    start=time.monotonic(); errors=[]; count=0; detected=False
    try: fn=make_fn()
    except Exception as e: return dict(executions=0,detected=False,errors=[str(e)],seconds=time.monotonic()-start)
    for row in order[:budget]:
        count+=1
        try:
            expected=Fraction(rule(row)); actual=Fraction(fn(row))
            if actual!=expected: detected=True; break
        except Exception as e: errors.append(type(e).__name__+': '+str(e))
    return dict(executions=count,detected=detected,errors=errors,seconds=time.monotonic()-start)

def main():
    from . import formal_localization_v6 as v6
    from .symbolic_constraints import search
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cases',nargs='+',choices=sorted(v6.INTERFACES),default=sorted(v6.INTERFACES)); p.add_argument('--repeat',type=int,choices=[0,1,2,3],default=2); p.add_argument('--budgets',nargs='+',type=int,default=[1,2,4,8,16]); p.add_argument('--seeds',type=int,default=10)
    a=p.parse_args()
    if min(a.budgets)<1 or a.seeds<1 or len(set(a.budgets))!=len(a.budgets): p.error('positive unique budgets and positive seeds required')
    out=v6.ROOT.parent/'results/controlled-budget-v70'; out.mkdir(parents=True,exist_ok=True)
    dest=out/('r'+str(a.repeat)+'-'+'-'.join(sorted(set(a.cases)))+'-b'+'-'.join(map(str,a.budgets))+'-s'+str(a.seeds)+'.json')
    if dest.exists(): raise FileExistsError(dest)
    plan=json.loads((v6.BASE/'plan.json').read_text()); scores={r['id']:r for r in json.loads((v6.BASE/'scores.json').read_text())}; rp=v6.CONFIG/'public_rules.json'
    if v6.digest(rp.read_bytes())!=plan['frozen']['localization/public_rules.json']: raise ValueError('Frozen requirements changed')
    rules=json.loads(rp.read_text()); records=[]; jobs=[]
    for j in plan['jobs']:
        if j['method']!='lean' or j['case'] not in a.cases or (a.repeat and j['repeat']!=a.repeat): continue
        c=j['case']; path=v6.ROOT/j['source']; rows=list(dict.fromkeys(v6.grid(c))); rule=v6.executable_rule(c)
        if v6.digest(path.read_bytes())!=j['source_sha256']: raise ValueError('Frozen source changed')
        source=path.read_text(); start=time.monotonic(); candidate=None; error=None; info={}; provenance={}
        try:
            expr,provenance=v6.load_expression(j,path,scores); candidate,info=search(v6.INTERFACES[c].parameters,expr,rules[c]['expected'],rows)
            if candidate is not None and candidate not in rows: raise ValueError('Candidate outside domain')
        except Exception as e: error=str(e); candidate=None
        solver_seconds=time.monotonic()-start
        jobs.append(dict(id=j['id'],case=c,version=j['version'],repeat=j['repeat'],solver_seconds=solver_seconds,solver_info=info,model_error=error,provenance=provenance,candidate_available=candidate is not None,domain_size=len(rows)))
        for seed in range(a.seeds):
            for method in METHODS:
                start=time.monotonic(); order=rows.copy(); random.Random(seed).shuffle(order)
                if method=='boundary': order=boundary_order(order)
                elif method=='python_guided': order=guided_order(order,source)
                elif method=='solver_guided' and candidate is not None: order=[candidate]+[r for r in order if r!=candidate]
                prep=time.monotonic()-start+(solver_seconds if method=='solver_guided' else 0)
                for budget in a.budgets:
                    r=replay(order,budget,lambda:v6.pilot_function(c,path),rule)
                    records.append(dict(id=j['id'],case=c,version=j['version'],repeat=j['repeat'],method=method,seed=seed,budget=budget,**r,preparation_seconds=prep,total_seconds=prep+r['seconds'],fallback=method=='solver_guided' and candidate is None))
        print(j['id'], 'solver:',info.get('solver_status'), 'fallback:',candidate is None,flush=True)
    with dest.open('x') as f: json.dump(dict(config=vars(a),jobs=jobs,records=records,new_api_calls=0),f,indent=2)
    from .budget_analysis import summarize
    summarize(records); print(dest)
if __name__=='__main__': main()
