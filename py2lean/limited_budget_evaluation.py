"""Detection-only pilot. No cached execution traces or full Python grid replay."""
import argparse,json,random,time
from fractions import Fraction
from . import formal_localization_v6 as v6
from .symbolic_constraints import search

def main():
    p=argparse.ArgumentParser(); p.add_argument('--cases',nargs='+',default=sorted(v6.INTERFACES)); p.add_argument('--repeat',type=int,default=2); p.add_argument('--budgets',nargs='+',type=int,default=[1,2,4,8,16]); p.add_argument('--seeds',type=int,default=10); a=p.parse_args()
    if min(a.budgets)<1 or a.seeds<1: p.error('positive budgets and seeds required')
    plan=json.loads((v6.BASE/'plan.json').read_text()); scores={r['id']:r for r in json.loads((v6.BASE/'scores.json').read_text())}; rp=v6.CONFIG/'public_rules.json'
    if v6.digest(rp.read_bytes())!=plan['frozen']['localization/public_rules.json']: raise ValueError('Frozen requirements changed')
    rules=json.loads(rp.read_text()); records=[]
    for j in plan['jobs']:
        if j['method']!='lean' or j['case'] not in a.cases or j['repeat']!=a.repeat: continue
        c=j['case']; path=v6.ROOT/j['source']; rows=list(v6.grid(c)); rule=v6.executable_rule(c)
        if v6.digest(path.read_bytes())!=j['source_sha256']: raise ValueError('Frozen source changed')
        start=time.monotonic(); candidate=None; error=None
        try:
            expr,_=v6.load_expression(j,path,scores); candidate,info=search(v6.INTERFACES[c].parameters,expr,rules[c]['expected'],rows)
        except Exception as e: error=str(e); info={}
        solver_seconds=time.monotonic()-start
        for seed in range(a.seeds):
            order=rows.copy(); random.Random(seed).shuffle(order)
            for budget in a.budgets:
                for method in ['random','solver_guided']:
                    start=time.monotonic(); seq=order.copy()
                    if method=='solver_guided' and candidate is not None: seq=[candidate]+[r for r in seq if r!=candidate]
                    count=0; detected=False; replay_error=None
                    try:
                        fn=v6.pilot_function(c,path)
                        for row in seq[:budget]:
                            count+=1
                            if Fraction(fn(row))!=Fraction(rule(row)): detected=True; break
                    except Exception as e: replay_error=str(e)
                    records.append(dict(id=j['id'],version=j['version'],method=method,seed=seed,budget=budget,executions=count,detected=detected,replay_error=replay_error,model_error=error if method=='solver_guided' else None,solver_status=info.get('solver_status') if method=='solver_guided' else None,seconds=time.monotonic()-start+(solver_seconds if method=='solver_guided' else 0)))
    out=v6.ROOT.parent/'results/limited-budget-v62'; out.mkdir(parents=True,exist_ok=True)
    dest=out/('r'+str(a.repeat)+'-'+'-'.join(sorted(a.cases))+'-b'+'-'.join(map(str,a.budgets))+'-s'+str(a.seeds)+'.json')
    dest.write_text(json.dumps(records,indent=2))
    for b in a.budgets:
        for m in ['random','solver_guided']:
            rs=[r for r in records if r['budget']==b and r['method']==m and r['version']=='buggy']; print(b,m,'detected',sum(r['detected'] for r in rs),'/',len(rs),'executions',sum(r['executions'] for r in rs))
    print(dest)
if __name__=='__main__': main()
