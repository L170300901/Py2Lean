"""V8 offline benchmark pipeline. No network calls; scalar proofs are not source proofs."""
import argparse
import json
import random
import time
from collections import Counter
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from . import formal_localization_v6 as v6
from . import formal_localization_v62 as diagnostic
from .symbolic_constraints import search
from .symbolic_verification_v41 import ModelLoadError
from .exception_replay import collect_exceptions
from .verify import rat


def final_status(violations, witness, consistent, proved):
    if violations:
        return 'bug_reproduced' if witness else 'python_violation_observed'
    if not consistent:
        return 'translation_mismatch'
    return 'scalar_model_proved' if proved else 'no_observed_violation'


def run(job, scores, rules, out, args):
    start=time.monotonic(); case=job['case']; folder=out/job['id']; folder.mkdir(parents=True)
    r={k:job[k] for k in ('id','case','version','repeat')}
    r.update(stages={},new_api_calls=0,ranking=[],status='unresolved',proof_scope='scalar rational model; True precondition',mapping_scope='finite behavioral alignment, not source equivalence')
    def stage(name, status, **data):
        r['stages'][name]=dict(status=status,**data)
        print(job['id'],name,status,flush=True)
    def finish():
        r['seconds']=time.monotonic()-start
        (folder/'result.json').write_text(json.dumps(r,indent=2,default=str))
        return r
    path=v6.ROOT/job['source']; expected=rules[case]['expected']; names=v6.INTERFACES[case].parameters.split()
    if v6.digest(path.read_bytes())!=job['source_sha256']: raise ValueError('Frozen source changed')
    rows=list(v6.grid(case)); rule=v6.executable_rule(case)
    # Full grid is explicitly used for localization, not a limited-budget evaluation.
    ev=collect_exceptions(case,str(path.resolve()),job['source_sha256'])
    observed=[Fraction(d['actual']) for d in ev['details']]; wanted=[Fraction(rule(row)) for row in rows]
    bad=[i for i,(a,b) in enumerate(zip(observed,wanted)) if a!=b]
    stage('python_observation','violation_observed' if bad else 'no_observed_violation',executions=len(rows),violations=len(bad))
    consistent=False; proved=False; witness=False; expr=None
    try:
        expr,prov=v6.load_expression(job,path,scores)
        v6.parse(expr,names) # restricted grammar before constructing Mathlib programs
        stage('autoformalization','cached_model_loaded',expr=expr,**prov)
    except Exception as exc:
        stage('autoformalization',getattr(exc,'status','model_load_error'),error=str(exc))
    if expr is not None and r['stages']['autoformalization']['status']=='cached_model_loaded':
        try:
            indices=list(range(len(rows))); random.Random(args.seed).shuffle(indices); indices=indices[:args.test_budget]
            program=v6.program_for(case,expr,expected)
            vals=v6.evaluate_model(program,[rows[i] for i in indices])
            consistent=vals==[(observed[i],wanted[i]) for i in indices]
            stage('translation_validation','consistent_on_sample' if consistent else 'mismatch',indices=indices,checked=len(indices))
            if consistent:
                spec=v6.FormalSpec(case=case,parameters=tuple(names),subject=expr,required=expected,precondition='True')
                attempts=[]
                for name,body in list(v6.STRATEGIES.items())[:args.max_proof_rounds]:
                    code=spec.program(body.strip()); check=v6.check_proof(code,'correctness',timeout=args.timeout)
                    attempts.append(dict(strategy=name,status=check['status'],seconds=check['seconds'],output=check['output'][:2000]))
                    if check['proved']:
                        proved=True; (folder/'correctness.lean').write_text(code+'\n#print axioms correctness\n'); break
                stage('formal_verification','proved' if proved else 'unresolved',attempts=attempts,mode='static_strategy_search')
                candidate,info=search(names,expr,expected,rows)
                stage('counterexample_search',info['solver_status'],**info)
                if candidate is not None:
                    a,b=v6.evaluate_model(program,[candidate])[0]; text=' '.join(map(rat,candidate))
                    code=program+f'\ntheorem witness : subject {text} ≠ required {text} := by decide\n'
                    check=v6.check_proof(code,'witness',timeout=args.timeout)
                    # Fresh execution, not just a lookup of previous observations.
                    actual=Fraction(v6.pilot_function(case,path)(candidate)); required=Fraction(rule(candidate))
                    witness=check['proved'] and a==actual and b==required and actual!=required
                    if witness: (folder/'witness.lean').write_text(code+'\n#print axioms witness\n')
                    stage('counterexample_replay','reproduced' if witness else 'not_confirmed',inputs=list(map(str,candidate)),model=str(a),python=str(actual),required=str(required),lean_checked=check['proved'],executions=1)
                else: stage('counterexample_replay','not_applicable')
        except Exception as exc:
            stage('formal_pipeline_error','error',error=str(exc))
    # Existing V6.2 re-executes mutations; original observations are memoized in-process.
    if bad:
        try:
            d=diagnostic.run(job,scores,rules,out/'diagnostics',SimpleNamespace(max_candidates=args.max_mutations,max_lean=args.max_lean,selection='round_robin'))
            r['diagnostic']=d; r['ranking']=d['rankings']['formal_ambiguity']
            stage('diagnostic_mutation','evaluated' if d.get('trials') else 'no_python_candidates',python_candidates=len(d.get('trials',[])),lean_candidates=len(d.get('lean_trials',[])),formal_error=d.get('formal_error'))
            stage('fault_localization','ranked' if r['ranking'] else 'unresolved',lines=r['ranking'])
        except Exception as exc: stage('diagnostic_mutation','error',error=str(exc))
    else:
        stage('diagnostic_mutation','not_applicable'); stage('fault_localization','not_applicable')
    # A model proof cannot override observed Python violations.
    r['status']=final_status(bad,witness,consistent,proved)
    if proved and bad: r['model_python_conflict']=True
    return finish()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cases','--case',nargs='+',choices=sorted(v6.INTERFACES),default=['M12'])
    p.add_argument('--version',choices=['buggy','fixed','both'],default='both'); p.add_argument('--repeat',type=int,choices=[0,1,2,3],default=2)
    p.add_argument('--mode',choices=['cached'],default='cached'); p.add_argument('--test-budget',type=int,default=4,help='translation sample size only; localization uses full grid')
    p.add_argument('--max-mutations',type=int,default=12); p.add_argument('--max-lean',type=int,default=20); p.add_argument('--max-proof-rounds',type=int,default=3); p.add_argument('--timeout',type=int,default=15); p.add_argument('--seed',type=int,default=42); p.add_argument('--plan',action='store_true')
    args=p.parse_args()
    if min(args.test_budget,args.max_mutations,args.max_lean,args.max_proof_rounds,args.timeout)<1: p.error('positive limits required')
    plan=json.loads((v6.BASE/'plan.json').read_text()); rp=v6.CONFIG/'public_rules.json'
    if v6.digest(rp.read_bytes())!=plan['frozen']['localization/public_rules.json']: raise ValueError('Frozen requirements changed')
    rules=json.loads(rp.read_text()); scores={r['id']:r for r in json.loads((v6.BASE/'scores.json').read_text())}
    jobs=[j for j in plan['jobs'] if j['method']=='lean' and j['case'] in args.cases and (args.version=='both' or j['version']==args.version) and (not args.repeat or j['repeat']==args.repeat)]
    print('Jobs:',len(jobs),'New API calls: 0')
    if args.plan:
        for j in jobs: print(j['id'])
        return
    out=v6.ROOT.parent/'results/agent-v80'/str(time.time_ns()); out.mkdir(parents=True); records=[]
    for job in jobs:
        try: r=run(job,scores,rules,out,args)
        except Exception as exc: r=dict(id=job['id'],case=job['case'],version=job['version'],repeat=job['repeat'],status='error',error=str(exc),new_api_calls=0)
        records.append(r); print(job['id'],r['status'],flush=True)
        report=dict(config=vars(args),records=records,summary={v:dict(Counter(r['status'] for r in records if r['version']==v)) for v in ('buggy','fixed')},new_api_calls=0)
        tmp=out/'report.tmp'; tmp.write_text(json.dumps(report,indent=2,default=str)); tmp.replace(out/'report.json')
    print(report['summary'] if records else {},'Results:',out,'New API calls: 0')

if __name__=='__main__': main()
