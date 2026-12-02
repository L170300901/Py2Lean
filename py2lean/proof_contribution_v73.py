"""Offline retrospective scalar-model validation; not Python repair certification."""
import argparse
import json
import random
import time
from pathlib import Path
from fractions import Fraction
from collections import Counter


def split_rows(rows, budget, seed):
    rows = list(dict.fromkeys(tuple(r) for r in rows))
    if len(rows) < 2 or budget < 1:
        raise ValueError('Need two distinct rows and positive budget')
    random.Random(seed).shuffle(rows)
    n = min(budget, len(rows)-1)
    return rows[:n], rows[n:]


def classify(proved, witness_checked):
    if proved and witness_checked:
        raise ValueError('Contradictory formal evidence')
    return 'proven' if proved else 'refuted' if witness_checked else 'unresolved'


def summarize(records):
    result = Counter(total=len(records))
    for r in records:
        result[r['status']] += 1
        if r.get('test_pass'):
            result['test_pass'] += 1
            if r.get('heldout_violation') is True:
                result['test_pass_heldout_violation'] += 1
            if r.get('solver_status') == 'sat': result['z3_sat'] += 1
            if r.get('solver_status') == 'unsat': result['z3_unsat'] += 1
            if r.get('heldout_violation') is not None: result['heldout_evaluated'] += 1
    return dict(result)


def main():
    from . import formal_localization_v6 as v6
    from .symbolic_constraints import search
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('report',type=Path)
    p.add_argument('--cases',nargs='+',default=['M04','M12','M15','M19'])
    p.add_argument('--repeat',type=int,default=2)
    p.add_argument('--budget',type=int,default=1)
    p.add_argument('--seed',type=int,default=42)
    p.add_argument('--max-candidates',type=int,default=5)
    p.add_argument('--max-strategies',type=int,default=9)
    p.add_argument('--timeout',type=int,default=15)
    args=p.parse_args()
    if min(args.budget,args.max_candidates,args.max_strategies,args.timeout)<1: p.error('positive limits required')
    rules=json.loads((v6.CONFIG/'public_rules.json').read_text())
    plan=json.loads((v6.BASE/'plan.json').read_text())
    if v6.digest((v6.CONFIG/'public_rules.json').read_bytes())!=plan['frozen']['localization/public_rules.json']: raise ValueError('Frozen requirements changed')
    out=v6.ROOT.parent/'results/proof-contribution-v73'/str(time.time_ns()); out.mkdir(parents=True)
    records=[]
    def save():
        (out/'report.json').write_text(json.dumps({'config':vars(args)|{'report':str(args.report)},'summary':summarize(records),'records':records,'new_api_calls':0},indent=2,default=str))
    for job in json.loads(args.report.read_text()):
        case=job['case']
        if job['version']!='buggy' or case not in args.cases or (args.repeat and job['repeat']!=args.repeat): continue
        names=v6.INTERFACES[case].parameters.split(); expected=rules[case]['expected']; train,hold=split_rows(v6.grid(case),args.budget,args.seed)
        seen=set(); count=0
        for i,c in enumerate(job.get('lean_trials',[])):
            expr=c['expr']
            if expr in seen: continue
            seen.add(expr)
            if count>=args.max_candidates: break
            count+=1
            r=dict(job=job['id'],candidate=i,expr=expr,status='error',test_pass=False,heldout_violation=None,train_rows=train,heldout_rows=hold,proof_attempts=[]); records.append(r)
            start=time.monotonic()
            try:
                program=v6.program_for(case,expr,expected)
                vals=v6.evaluate_model(program,train)
                if len(vals)!=len(train): raise ValueError('Incomplete train evaluation')
                r['test_pass']=all(a==b for a,b in vals)
                if not r['test_pass']: r['status']='test_rejected'
                else:
                    spec=v6.FormalSpec(case=case,parameters=tuple(names),subject=expr,required=expected,precondition='True')
                    proof_start=time.monotonic(); proved=False
                    for strategy,proof in list(v6.STRATEGIES.items())[:args.max_strategies]:
                        body=spec.program(proof.strip()); check=v6.check_proof(body,'correctness',timeout=args.timeout)
                        r['proof_attempts'].append(dict(strategy=strategy,status=check['status'],seconds=check['seconds']))
                        if check['proved']:
                            proved=True; r['axioms']=check['axioms']; (out/f"{job['id']}-{i}-proof.lean").write_text(body+'\n#print axioms correctness\n'); break
                    r['proof_seconds']=time.monotonic()-proof_start
                    solver_start=time.monotonic(); row,info=search(names,expr,expected,train+hold); r.update(info); r['solver_seconds']=time.monotonic()-solver_start
                    witness=False
                    if row is not None:
                        args_lean=' '.join(f'({Fraction(x).numerator} / {Fraction(x).denominator} : ℚ)' for x in row)
                        body=spec.definitions()+f'\ntheorem counterexample : subject {args_lean} ≠ required {args_lean} := by\n  norm_num [subject, required]\n'
                        check=v6.check_proof(body,'counterexample',timeout=args.timeout); witness=check['proved']; r['witness']=row; r['witness_checked']=witness
                        if witness: (out/f"{job['id']}-{i}-witness.lean").write_text(body+'\n#print axioms counterexample\n')
                    r['status']=classify(proved,witness)
                    vals=v6.evaluate_model(program,hold)
                    if len(vals)!=len(hold): raise ValueError('Incomplete heldout evaluation')
                    r['heldout_violation']=any(a!=b for a,b in vals)
                    if proved and r['heldout_violation']: raise ValueError('Proof and heldout model disagree')
            except Exception as e: r['status']='error'; r['error']=str(e)[:1000]
            r['seconds']=time.monotonic()-start; print(job['id'],i,r['status'],r.get('heldout_violation'),flush=True); save()
    save(); print(summarize(records)); print('Results:',out,'New API calls: 0')

if __name__=='__main__': main()
