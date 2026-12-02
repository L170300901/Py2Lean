"""V8.1 benchmark agent: mock or explicitly paid, bounded strategy refinement."""
import argparse, json, time, random
from pathlib import Path
from decimal import Decimal
from collections import Counter
from fractions import Fraction
from types import SimpleNamespace
from . import formal_localization_v6 as v6, gemini
from . import diagnostic_live as diagnostic
from .localize import prompt, parse_answer, definition
from .gemini_response_parser import extract_text, parse_response
from .general_proof_strategies import STRATEGIES, validate_response
from .symbolic_constraints import search
from .exception_replay import collect_exceptions
from .verify import rat

class Budget:
    def __init__(self,args,out):
        self.args=args; self.out=out; self.calls=0; self.reserved=Decimal(0); self.unknown=False
    def request(self,message):
        if self.unknown: raise RuntimeError('unknown_cost_stop')
        reserve=((len(message.encode())+1024)*gemini.INPUT+(self.args.max_tokens+2048)*gemini.OUTPUT)/Decimal(1000000)
        if self.calls>=self.args.max_calls or self.reserved+reserve>self.args.budget: raise RuntimeError('budget_guard')
        self.calls+=1; self.reserved+=reserve
        path=self.out/f'call-{self.calls:03}.json'; rec=dict(prompt=message,reserved_usd=str(reserve),status='reserved'); path.write_text(json.dumps(rec))
        try:
            response=gemini.google('interactions',dict(model=gemini.MODEL,input=message,store=False,generation_config=dict(max_output_tokens=self.args.max_tokens,thinking_level='low')))
            rec.update(response=response,status='received'); cost=gemini.estimate_usd(response.get('usage')); rec['cost_usd']=cost
            if cost is None or Decimal(cost)>reserve: self.unknown=True
            return response
        except Exception as exc:
            self.unknown=True; rec.update(status='request_error',error=type(exc).__name__); raise RuntimeError('request_failed_unknown_cost') from None
        finally: path.write_text(json.dumps(rec,indent=2))

def classify(bad,witness,model,consistent,proved):
    if bad: return 'bug_reproduced' if witness else 'python_violation_observed'
    if not model: return 'generation_incomplete'
    if consistent is False: return 'translation_mismatch'
    if consistent is None: return 'verification_error'
    return 'scalar_model_proved' if proved else 'no_observed_violation'

def run(job,scores,rules,out,args,budget):
    case=job['case']; path=v6.ROOT/job['source']; source=path.read_text(); names=v6.INTERFACES[case].parameters.split(); expected=rules[case]['expected']; folder=out/job['id']; folder.mkdir(); start=time.monotonic()
    if v6.digest(path.read_bytes())!=job['source_sha256']: raise ValueError('Frozen source changed')
    r=dict(id=job['id'],case=case,version=job['version'],repeat=job['repeat'],stages={},ranking=[],proof_scope='scalar rational model, True precondition',mapping_scope='LLM suspected lines, not semantic mapping')
    def stage(name,status,**kw):
        r['stages'][name]=dict(status=status,**kw); print(job['id'],name,status,flush=True)
    rows=list(v6.grid(case)); rule=v6.executable_rule(case); ev=collect_exceptions(case,str(path.resolve()),job['source_sha256']); observed=[Fraction(d['actual']) for d in ev['details']]; wanted=[Fraction(rule(row)) for row in rows]; bad=observed!=wanted
    stage('python_observation','violation_observed' if bad else 'no_observed_violation',executions=len(rows))
    expr=None; consistent=None; proved=False; witness=False; lines=[]
    try:
        if args.mode=='mock':
            candidate,_=v6.load_expression(job,path,scores); answer=dict(expr=candidate,lines=scores[job['id']].get('proposed',[]))
        else: answer=parse_answer(extract_text(budget.request(prompt(case,source,'lean'))),source)
        candidate=answer['expr']; definition(case,'subject',candidate); v6.parse(candidate,names); expr=candidate; lines=answer['lines']; stage('autoformalization','mock_cached_model' if args.mode=='mock' else 'fresh_model',expr=expr,lines=lines)
    except Exception as exc: stage('autoformalization','generation_incomplete',error=str(exc))
    if expr is not None:
        try:
            program=v6.program_for(case,expr,expected); indices=list(range(len(rows))); random.Random(args.seed).shuffle(indices); indices=indices[:args.test_budget]; consistent=v6.evaluate_model(program,[rows[i] for i in indices])==[(observed[i],wanted[i]) for i in indices]; stage('translation_validation','consistent_on_sample' if consistent else 'mismatch',indices=indices)
            if consistent:
                spec=v6.FormalSpec(case=case,parameters=tuple(names),subject=expr,required=expected); attempts=[]
                # One static attempt, then feedback-driven selection of unused trusted tactics.
                for i in range(args.max_proof_rounds+1):
                    unused=[k for k in STRATEGIES if k not in [a['strategy'] for a in attempts]]
                    if not unused: break
                    if i==0: strategy=unused[0]
                    else:
                        context=dict(theorem=spec.theorem_statement(),subject=expr,required=expected,precondition=spec.precondition,attempts=attempts,allowed=unused)
                        try:
                            strategy=unused[0] if args.mode=='mock' else parse_response(budget.request('Select one unused proof strategy. Return only JSON {"strategy":"name"}. Lean feedback and available strategies: '+json.dumps(context)))['strategy']
                            if strategy not in unused: raise ValueError('repeated strategy')
                        except Exception as exc: stage('proof_agent','stopped',error=str(exc)); break
                    body=validate_response({'strategy':strategy})['proof']; code=spec.program(body); check=v6.check_proof(code,'correctness',timeout=args.timeout); attempts.append(dict(strategy=strategy,status=check['status'],output=check['output'][:2000],seconds=check['seconds']))
                    if check['proved']: proved=True; (folder/'correctness.lean').write_text(code+'\n#print axioms correctness\n'); break
                stage('formal_verification','proved' if proved else 'unresolved',attempts=attempts)
                candidate,info=search(names,expr,expected,rows); stage('counterexample_search',info['solver_status'],**info)
                if candidate is not None:
                    a,b=v6.evaluate_model(program,[candidate])[0]; code=program+'\ntheorem witness : subject '+' '.join(map(rat,candidate))+' ≠ required '+' '.join(map(rat,candidate))+' := by decide\n'; check=v6.check_proof(code,'witness',timeout=args.timeout); actual=Fraction(v6.pilot_function(case,path)(candidate)); required=Fraction(rule(candidate)); witness=check['proved'] and a==actual and b==required and actual!=required
                    if witness: (folder/'witness.lean').write_text(code+'\n#print axioms witness\n')
                    stage('counterexample_replay','reproduced' if witness else 'not_confirmed',inputs=list(map(str,candidate)))
        except Exception as exc: stage('formal_pipeline_error','error',error=str(exc))
    if bad:
        # Inject the current model and ranking explicitly; no cached fallback in paid mode.
        local_scores=dict(scores); key=f"{case}-{job['version']}-python-{job['repeat']}"; local_scores[key]=dict(ranking=lines); local_scores[job['id']]=dict(ranking=lines)
        try:
            d=diagnostic.run(job,local_scores,rules,out/'diagnostics',SimpleNamespace(max_candidates=args.max_mutations,max_lean=args.max_lean,selection='round_robin',model_override=(expr,{'model_origin':args.mode}) if expr is not None and consistent else None)); r['diagnostic']=d; r['ranking']=d['rankings']['formal_ambiguity']; stage('fault_localization','ranked' if r['ranking'] else 'unresolved',lines=r['ranking'])
        except Exception as exc: stage('fault_localization','error',error=str(exc))
    r.update(status=classify(bad,witness,expr is not None,consistent,proved),seconds=time.monotonic()-start); (folder/'result.json').write_text(json.dumps(r,indent=2,default=str)); return r

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--cases',nargs='+',choices=sorted(v6.INTERFACES),default=['M12']); p.add_argument('--version',choices=['both','buggy','fixed'],default='both'); p.add_argument('--repeat',type=int,choices=[1,2,3],default=2); p.add_argument('--mode',choices=['mock','paid'],default='mock'); p.add_argument('--paid',action='store_true'); p.add_argument('--max-calls',type=int,default=4); p.add_argument('--budget',type=Decimal,default=Decimal('.5')); p.add_argument('--max-tokens',type=int,default=2048); p.add_argument('--test-budget',type=int,default=4); p.add_argument('--max-mutations',type=int,default=12); p.add_argument('--max-lean',type=int,default=20); p.add_argument('--max-proof-rounds',type=int,default=2); p.add_argument('--timeout',type=int,default=15); p.add_argument('--seed',type=int,default=42); args=p.parse_args()
    if args.mode=='paid' and not args.paid: p.error('explicit --paid required')
    if min(args.max_calls,args.max_tokens,args.test_budget,args.max_mutations,args.max_lean,args.timeout)<1 or args.max_proof_rounds<0 or args.budget<=0: p.error('invalid limits')
    plan=json.loads((v6.BASE/'plan.json').read_text()); rp=v6.CONFIG/'public_rules.json'
    if v6.digest(rp.read_bytes())!=plan['frozen']['localization/public_rules.json']: raise ValueError('Frozen requirements changed')
    rules=json.loads(rp.read_text()); scores={r['id']:r for r in json.loads((v6.BASE/'scores.json').read_text())}; out=v6.ROOT.parent/'results/agent-v81'/args.mode/str(time.time_ns()); out.mkdir(parents=True); budget=Budget(args,out); records=[]
    for job in plan['jobs']:
        if job['method']!='lean' or job['case'] not in args.cases or job['repeat']!=args.repeat or args.version not in ('both',job['version']): continue
        try: r=run(job,scores,rules,out,args,budget)
        except Exception as exc: r=dict(id=job['id'],status='error',error=str(exc))
        records.append(r); print(job['id'],r['status'],flush=True); report=dict(config=vars(args),records=records,summary=dict(Counter(x['status'] for x in records)),new_api_calls=budget.calls,reserved_usd=str(budget.reserved),unknown_cost=budget.unknown); tmp=out/'report.tmp'; tmp.write_text(json.dumps(report,indent=2,default=str)); tmp.replace(out/'report.json')
    print('Results:',out,'New API calls:',budget.calls)
if __name__=='__main__': main()
