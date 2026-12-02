"""Offline exploratory behavioral alignment; finite-grid evidence, not source equivalence."""
import argparse, ast, json, time
from pathlib import Path
from fractions import Fraction
from tempfile import TemporaryDirectory
from . import formal_localization_v6 as v6


def python_edits(source):
    seen=set()
    lines=source.splitlines(keepends=True)
    for n in ast.walk(ast.parse(source)):
        if not isinstance(n,ast.expr) or n.lineno!=n.end_lineno: continue
        replacements=[]
        if isinstance(n,ast.Compare) and len(n.ops)==1:
            op={ast.Lt:'<=',ast.LtE:'<',ast.Gt:'>=',ast.GtE:'>',ast.Eq:'!=',ast.NotEq:'=='}.get(type(n.ops[0]))
            if op: replacements.append(f'{ast.unparse(n.left)} {op} {ast.unparse(n.comparators[0])}')
        if isinstance(n,ast.BoolOp):
            replacements.extend(ast.unparse(x) for x in n.values)
            replacements.append((' and ' if isinstance(n.op,ast.Or) else ' or ').join('('+ast.unparse(x)+')' for x in n.values))
        if isinstance(n,ast.BinOp) and isinstance(n.op,(ast.Add,ast.Sub)):
            replacements.append(f'{ast.unparse(n.left)} {"-" if isinstance(n.op,ast.Add) else "+"} {ast.unparse(n.right)}')
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.UAdd,ast.USub)):
            replacements.append(('-' if isinstance(n.op,ast.UAdd) else '+')+'('+ast.unparse(n.operand)+')')
        if isinstance(n,ast.IfExp): replacements.extend([ast.unparse(n.body),ast.unparse(n.orelse),f'{ast.unparse(n.orelse)} if {ast.unparse(n.test)} else {ast.unparse(n.body)}'])
        if isinstance(n,ast.Constant) and type(n.value) in (int,float) and n.value in (-1,0,1,2): replacements.extend(str(x) for x in (-1,0,1,2) if x!=n.value)
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='view':
            import copy
            m=copy.deepcopy(n); m.func.attr='reshape'; replacements.append(ast.unparse(m))
        for text in replacements:
            raw=lines[n.lineno-1].encode(); changed=lines.copy(); changed[n.lineno-1]=(raw[:n.col_offset]+('('+text+')').encode()+raw[n.end_col_offset:]).decode(); s=''.join(changed)
            if s in seen or s==source: continue
            try: compile(s,'candidate.py','exec')
            except SyntaxError: continue
            seen.add(s); yield dict(line=n.lineno,column=n.col_offset,before=ast.unparse(n),after=text,source=s)


def lean_edits(expr,names):
    tree=v6.normalize(v6.parse(expr,names)); seen=set()
    for path,n in v6.nodes(tree):
        op=n[0]; options=[]
        flip={**v6.FLIP,'=':'≠','≠':'=','+':'-','-':'+','∧':'∨','∨':'∧'}
        if op in flip: options.append((flip[op],*n[1:]))
        if op in ('∧','∨'): options.extend(n[1:])
        if op=='if': options.extend([n[2],n[3],('if',n[1],n[3],n[2])])
        if op=='num' and n[1] in (0,1,2): options.extend(('num',x) for x in (0,1,2) if x!=n[1]); options.append(('neg',('num',1)))
        if op=='neg': options.append(n[1])
        for new in options:
            s=v6.render(v6.replace(tree,path,new))
            if s not in seen: seen.add(s); yield dict(expr=s,path=list(path),before=v6.render(n),after=v6.render(new))


def run(job,scores,rules,out,args):
    case=job['case']; path=v6.ROOT/job['source']; source=path.read_text(); expected=rules[case]['expected']; names=v6.INTERFACES[case].parameters.split()
    if v6.digest(path.read_bytes())!=job['source_sha256']: raise ValueError('Frozen source changed')
    rows=list(v6.grid(case)); rule=v6.executable_rule(case); wanted=tuple(rule(r) for r in rows); original=v6.pilot_function(case,path); observed=tuple(Fraction(original(r)) for r in rows)
    r=dict(id=job['id'],case=case,version=job['version'],repeat=job['repeat'],original_violations=sum(a!=b for a,b in zip(observed,wanted)),original_python_executions=len(rows),candidate_python_executions=0,lean_candidate_evaluations=0,trials=[],lean_trials=[],new_api_calls=0)
    if observed==wanted: r['status']='no_observed_violation'; return r
    score=scores[job['id']]; base={int(k):float(v) for k,v in score.get('coverage_scores',{}).items()}
    for i,l in enumerate(score.get('proposed',[]),1): base[l]=base.get(l,0)+.75/i
    pool=sorted(python_edits(source),key=lambda c:(-base.get(c['line'],0),c['line'],c['column'],c['after'])); r['candidate_count']=len(pool)
    folder=out/job['id']; folder.mkdir(parents=True,exist_ok=True); signatures={}
    for i,c in enumerate(pool[:args.max_candidates]):
        t={k:v for k,v in c.items() if k!='source'}; t.update(candidate=i,python_clears=False,formal_supported=False); r['trials'].append(t)
        try:
            p=folder/f'candidate-{i}.py'; p.write_text(c['source']); fn=v6.pilot_function(case,p); actual=[]
            for row in rows: r['candidate_python_executions']+=1; actual.append(Fraction(fn(row)))
            sig=tuple(actual); signatures.setdefault(sig,[]).append(t); t.update(python_clears=sig==wanted,repaired=sum(a!=w and b==w for a,b,w in zip(observed,sig,wanted)),regressed=sum(a==w and b!=w for a,b,w in zip(observed,sig,wanted)))
        except Exception as e: t['error']=str(e)[:500]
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
    def rank(mode):
        b=dict(base)
        for l in {t['line'] for t in r['trials']}:
            ts=[t for t in r['trials'] if t['line']==l]; bonus=int(any(t['python_clears'] for t in ts)) if mode else 0
            if mode==2: bonus+=int(any(t['formal_supported'] for t in ts))
            if bonus: b[l]=b.get(l,0)+bonus
        return sorted(b,key=lambda l:(-b[l],l))[:5]
    r.update(status='evaluated',baseline_ranking=rank(0),python_edit_ranking=rank(1),formal_edit_ranking=rank(2)); return r


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--cases',nargs='+',default=['M04','M12','M15','M19'],choices=sorted(v6.INTERFACES)); p.add_argument('--repeat',type=int,default=2,choices=[1,2,3]); p.add_argument('--max-candidates',type=int,default=12); p.add_argument('--max-lean',type=int,default=20); args=p.parse_args()
    if min(args.max_candidates,args.max_lean)<1: p.error('positive budgets required')
    plan=json.loads((v6.BASE/'plan.json').read_text()); rp=v6.CONFIG/'public_rules.json'
    if v6.digest(rp.read_bytes())!=plan['frozen']['localization/public_rules.json']: raise ValueError('Frozen requirements changed')
    rules=json.loads(rp.read_text()); scores={x['id']:x for x in json.loads((v6.BASE/'scores.json').read_text())}; out=v6.ROOT.parent/'results/formal-v61'/('-'.join(sorted(args.cases))+f'-r{args.repeat}-p{args.max_candidates}-l{args.max_lean}'); out.mkdir(parents=True,exist_ok=True); records=[]
    for job in plan['jobs']:
        if job['method']!='lean' or job['case'] not in args.cases or job['repeat']!=args.repeat: continue
        start=time.monotonic()
        try: r=run(job,scores,rules,out,args)
        except Exception as e: r=dict(id=job['id'],case=job['case'],version=job['version'],status='error',error=str(e),new_api_calls=0)
        r['seconds']=time.monotonic()-start; records.append(r); print(json.dumps(r,ensure_ascii=False)); (out/'report.json').write_text(json.dumps(records,indent=2,ensure_ascii=False))
    print('Results:',out,'New API calls: 0')
if __name__=='__main__': main()
