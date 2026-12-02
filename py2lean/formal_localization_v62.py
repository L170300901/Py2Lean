"""Offline exploratory behavioral alignment; finite-grid evidence, not source equivalence."""
import argparse, ast, json, time
from pathlib import Path
from fractions import Fraction
from tempfile import TemporaryDirectory
from . import formal_localization_v6 as v6


from .formal_localization_v61 import python_edits, lean_edits
from .candidate_selection import select_candidates
from .evidence_ranking import evidence, formal_scores, rank, ALPHA, BETA, GAMMA, DELTA
from .exception_replay import collect_exceptions

def run(job,scores,rules,out,args):
    started=time.monotonic()
    case=job['case']; path=v6.ROOT/job['source']; source=path.read_text(); expected=rules[case]['expected']; names=v6.INTERFACES[case].parameters.split()
    if v6.digest(path.read_bytes())!=job['source_sha256']: raise ValueError('Frozen source changed')
    rows=list(v6.grid(case)); rule=v6.executable_rule(case); wanted=tuple(rule(r) for r in rows); ev=collect_exceptions(case,str(path.resolve()),job["source_sha256"]); observed=tuple(Fraction(d["actual"]) for d in ev["details"])
    r=dict(id=job['id'],case=case,version=job['version'],repeat=job['repeat'],original_violations=sum(a!=b for a,b in zip(observed,wanted)),original_python_executions=len(rows),candidate_python_executions=0,lean_candidate_evaluations=0,trials=[],lean_trials=[],new_api_calls=0)
    py_score=scores[f"{case}-{job['version']}-python-{job['repeat']}"]
    g={int(l):ALPHA/i for i,l in enumerate(py_score.get('ranking',[]),1)}
    cov,exc=evidence(ev['details']); e={l:BETA*v for l,v in exc.items() if v>0}
    base={l:g.get(l,0)+cov.get(l,0)+e.get(l,0) for l in set(g)|set(cov)|set(e)}
    r.update(rankings={'gemini':list(py_score.get('ranking',[]))[:5], 'gemini_coverage':rank(g,cov) if observed!=wanted else [], 'gemini_exception':rank(g,e) if observed!=wanted else [], 'combined':rank(base) if observed!=wanted else [], 'original':scores[job['id']].get('ranking',[])[:5]}, coverage=cov, exception=exc)
    if observed==wanted:
        r['rankings'].update(python_diagnostic=[],formal_diagnostic=[],formal_ambiguity=[]); r['status']='no_observed_violation'; return r
    pool=list(python_edits(source)); r['candidate_count']=len(pool)
    selected=select_candidates(pool,base,args.max_candidates,args.selection)
    r['selected_lines']=[c['line'] for c in selected]
    folder=out/job['id']; folder.mkdir(parents=True,exist_ok=True); signatures={}
    for i,c in enumerate(selected):
        t={k:v for k,v in c.items() if k!='source'}; t.update(candidate=i,python_clears=False,formal_supported=False); r['trials'].append(t)
        try:
            p=folder/f'candidate-{i}.py'; p.write_text(c['source']); fn=v6.pilot_function(case,p); actual=[]
            for row in rows: r['candidate_python_executions']+=1; actual.append(Fraction(fn(row)))
            sig=tuple(actual); signatures.setdefault(sig,[]).append(t); t.update(python_clears=sig==wanted,repaired=sum(a!=w and b==w for a,b,w in zip(observed,sig,wanted)),regressed=sum(a==w and b!=w for a,b,w in zip(observed,sig,wanted)))
        except Exception as e: t['error']=str(e)[:500]
    r["python_stage_seconds"]=time.monotonic()-started
    formal_start=time.monotonic()
    try:
        expr,prov=v6.load_expression(job,path,scores); r.update(prov)
        if v6.evaluate_model(v6.program_for(case,expr,expected),rows)!=list(zip(observed,wanted)): raise ValueError('Original translation mismatch')
        # Candidate generation never reads the required expression.
        for i,c in enumerate(lean_edits(expr,names)):
            if i>=args.max_lean: break
            t=dict(c,proof_status='not_attempted'); r['lean_trials'].append(t)
            try:
                r['lean_candidate_evaluations']+=1
                vals=v6.evaluate_model(v6.program_for(case,c['expr'],expected),rows); sig=tuple(a for a,b in vals)
                matches=signatures.get(sig,[]); t['matched_python_candidates']=[x['candidate'] for x in matches]
                if not matches or sig!=wanted or tuple(b for a,b in vals)!=wanted: continue
                spec=v6.FormalSpec(case=case,parameters=tuple(names),subject=c['expr'],required=expected,precondition='True'); t['proof_status']='unresolved'
                for strategy,proof in v6.STRATEGIES.items():
                    program=spec.program(proof.strip()); check=v6.check_proof(program,'correctness',timeout=15)
                    if check['proved']:
                        t.update(proof_status='proved',strategy=strategy,axioms=check['axioms']); (folder/f'proof-{i}.lean').write_text(program+'\n#print axioms correctness\n')
                        for x in matches: x['formal_supported']=True
                        break
            except Exception as e: t['error']=str(e)[:500]
    except Exception as e: r['formal_error']=str(e)[:500]
    d={t['line']:GAMMA for t in r['trials'] if t['python_clears']}
    f,adj,groups=formal_scores(r['trials'],r['lean_trials'])
    r.update(status='evaluated',formal_groups=groups,formal_stage_seconds=time.monotonic()-formal_start)
    r['rankings'].update(python_diagnostic=rank(base,d),formal_diagnostic=rank(base,d,{l:DELTA*v for l,v in f.items()}),formal_ambiguity=rank(base,d,{l:DELTA*v for l,v in adj.items()}))
    return r


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--cases',nargs='+',default=['M04','M12','M15','M19'],choices=sorted(v6.INTERFACES)); p.add_argument('--repeat',type=int,default=2,choices=[0,1,2,3]); p.add_argument('--max-candidates',type=int,default=12); p.add_argument('--max-lean',type=int,default=20); p.add_argument('--selection',choices=['sequential','round_robin'],default='round_robin'); args=p.parse_args()
    if min(args.max_candidates,args.max_lean)<1: p.error('positive budgets required')
    plan=json.loads((v6.BASE/'plan.json').read_text()); rp=v6.CONFIG/'public_rules.json'
    if v6.digest(rp.read_bytes())!=plan['frozen']['localization/public_rules.json']: raise ValueError('Frozen requirements changed')
    rules=json.loads(rp.read_text()); scores={x['id']:x for x in json.loads((v6.BASE/'scores.json').read_text())}; out=v6.ROOT.parent/'results/formal-v62'/('-'.join(sorted(args.cases))+f'-r{args.repeat}-p{args.max_candidates}-l{args.max_lean}-{args.selection}'); out.mkdir(parents=True,exist_ok=True); records=[]
    if (out/"report.json").exists(): raise FileExistsError(f"Existing report: {out}")
    for job in plan['jobs']:
        if job['method']!='lean' or job['case'] not in args.cases or (args.repeat and job['repeat']!=args.repeat): continue
        start=time.monotonic()
        try: r=run(job,scores,rules,out,args)
        except Exception as e: r=dict(id=job['id'],case=job['case'],version=job['version'],repeat=job['repeat'],status='error',error=str(e),new_api_calls=0)
        r['seconds']=time.monotonic()-start; records.append(r); print(json.dumps(r,ensure_ascii=False)); (out/'report.json').write_text(json.dumps(records,indent=2,ensure_ascii=False))
    print('Results:',out,'New API calls: 0')
if __name__=='__main__': main()
