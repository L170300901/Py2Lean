"""Offline paired comparison mutation pilot; no labels, fixed sources or API calls."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from fractions import Fraction

from .symbolic_constraints import parse
from .symbolic_verification_v41 import BASE, load_expression, program_for, evaluate_model
from .localize import ROOT, CONFIG
from .verify import INTERFACES, grid, pilot_function
from .replay_baseline import executable_rule
from .formal_preconditions import FormalSpec
from .general_proof_strategies import STRATEGIES
from .mathlib_backend import check_proof

OPS = {'<':'<','<=':'≤','≤':'≤','>':'>','>=':'≥','≥':'≥','==':'=','=':'=','!=':'≠','≠':'≠','&&':'∧','||':'∨'}
FLIP = {'<':'≤','≤':'<','>':'≥','≥':'>'}
PYOPS = {ast.Lt:('<','<='),ast.LtE:('≤','<'),ast.Gt:('>','>='),ast.GtE:('≥','>')}

def digest(data):
    return hashlib.sha256(data).hexdigest()

def render(node):
    op,*a = node
    if op in ('num','var'): return str(a[0])
    if op == 'neg': return f'(-{render(a[0])})'
    if op == 'if': return f'(if {render(a[0])} then {render(a[1])} else {render(a[2])})'
    return f'({render(a[0])} {OPS.get(op,op)} {render(a[1])})'

def normalize(node):
    if node[0] in ('num','var'): return node
    return (OPS.get(node[0],node[0]),*(normalize(x) for x in node[1:]))

def nodes(tree,path=()):
    yield path,tree
    if tree[0] not in ('num','var'):
        for i,child in enumerate(tree[1:],1):
            yield from nodes(child,path+(i,))

def replace(tree,path,new):
    if not path: return new
    items=list(tree); items[path[0]]=replace(items[path[0]],path[1:],new)
    return tuple(items)

def operand(node,aliases,names):
    text=ast.unparse(node)
    if text in aliases: return ('var',aliases[text])
    if isinstance(node,ast.Name) and text in names: return ('var',text)
    if isinstance(node,ast.Constant) and type(node.value) is int: return ('num',node.value)
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.USub):
        child=operand(node.operand,aliases,names)
        if child is not None: return ('neg',child)
    return None

def canonical(op,a,b):
    if op in ('>','≥'): return ('<' if op=='>' else '≤',b,a)
    return (op,a,b)

def candidates(source,expr,names,aliases):
    tree=normalize(parse(expr,names)); lines=source.splitlines(keepends=True)
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node,ast.Compare) or len(node.ops)!=1 or type(node.ops[0]) not in PYOPS: continue
        if node.lineno!=node.end_lineno: continue
        op,py_new=PYOPS[type(node.ops[0])]
        a=operand(node.left,aliases,names); b=operand(node.comparators[0],aliases,names)
        if a is None or b is None: continue
        matches=[(p,n) for p,n in nodes(tree) if n[0] in FLIP and canonical(*n)==canonical(op,a,b)]
        if len(matches)!=1: continue
        path,old=matches[0]
        new=(FLIP[old[0]],*old[1:]); changed=render(replace(tree,path,new))
        raw=lines[node.lineno-1].encode(); text=f'({ast.unparse(node.left)} {py_new} {ast.unparse(node.comparators[0])})'
        updated=lines.copy(); updated[node.lineno-1]=(raw[:node.col_offset]+text.encode()+raw[node.end_col_offset:]).decode()
        yield dict(line=node.lineno,python_before=ast.unparse(node),python_after=text,lean_before=render(old),lean_after=render(new),lean_path=list(path),source=''.join(updated),expr=changed)

def run_job(job,scores,rules,out,max_candidates):
    case=job['case']; path=ROOT/job['source']; source=path.read_text()
    if digest(path.read_bytes())!=job['source_sha256']: raise ValueError('Frozen source changed')
    expr,provenance=load_expression(job,path,scores); expected=rules[case]['expected']; names=INTERFACES[case].parameters.split()
    # Explicit development-only alias map, not inferred from ground truth.
    aliases={'self.lower_bound':'bound','value':'x'} if case=='M12' else {}
    rows=list(grid(case)); rule=executable_rule(case); wanted=[rule(r) for r in rows]
    original=pilot_function(case,path); observed=[Fraction(original(r)) for r in rows]
    values=evaluate_model(program_for(case,expr,expected),rows)
    result=dict(id=job['id'],case=case,version=job['version'],repeat=job['repeat'],domain_size=len(rows),original_python_executions=len(rows),candidate_python_executions=0,original_violations=sum(a!=b for a,b in zip(observed,wanted)),trials=[],new_api_calls=0,**provenance)
    if values!=list(zip(observed,wanted)):
        result['status']='translation_mismatch'; return result
    if observed==wanted:
        result['status']='no_observed_violation'; return result
    baseline=scores[job['id']].get('proposed',[]); coverage=scores[job['id']].get('coverage_scores',{})
    base={int(k):float(v) for k,v in coverage.items()}
    for i,line in enumerate(baseline,1): base[line]=base.get(line,0)+.75/i
    pool=sorted(candidates(source,expr,names,aliases),key=lambda c:(-base.get(c['line'],0),c['line'],c['lean_path']))
    result['candidate_count']=len(pool)
    for i,c in enumerate(pool[:max_candidates]):
        t={k:v for k,v in c.items() if k not in ('source','expr')}; t.update(candidate=i,proof_status='not_attempted',python_clears=False,compatible=False)
        result['trials'].append(t)
        folder=out/job['id']/str(i); folder.mkdir(parents=True,exist_ok=True)
        (folder/'candidate.py').write_text(c['source']); (folder/'model.txt').write_text(c['expr'])
        try:
            with TemporaryDirectory() as tmp:
                variant=Path(tmp)/'candidate.py'; variant.write_text(c['source']); run=pilot_function(case,variant)
                actual=[]
                for row in rows:
                    result['candidate_python_executions']+=1; actual.append(Fraction(run(row)))
            t.update(python_clears=actual==wanted,repaired=sum(a!=w and b==w for a,b,w in zip(observed,actual,wanted)),regressed=sum(a==w and b!=w for a,b,w in zip(observed,actual,wanted)))
            vals=evaluate_model(program_for(case,c['expr'],expected),rows)
            t['compatible']=vals==list(zip(actual,wanted))
            if not t['compatible']: continue
            spec=FormalSpec(case=case,parameters=tuple(names),subject=c['expr'],required=expected,precondition='True')
            t['proof_status']='unresolved'; t['proof_attempts']=[]
            for strategy,proof in STRATEGIES.items():
                program=spec.program(proof.strip()); check=check_proof(program,'correctness',timeout=15)
                t['proof_attempts'].append(dict(strategy=strategy,status=check['status'],seconds=check['seconds']))
                if check['proved']:
                    t.update(proof_status='proved',proof_strategy=strategy,axioms=check['axioms'],proof_scope='all_rational_scalar_inputs'); (folder/'proof.lean').write_text(program+'\n#print axioms correctness\n'); break
        except Exception as exc: t['error']=str(exc)[:2000]
    def ranking(mode):
        bonus={}
        for t in result['trials']:
            if t['python_clears']:
                val=1 if mode=='python' else 1+int(t['compatible'] and t['proof_status']=='proved')
                bonus[t['line']]=max(bonus.get(t['line'],0),val)
        return sorted(set(base)|set(bonus),key=lambda n:(-(base.get(n,0)+bonus.get(n,0)),n))[:5]
    result.update(status='evaluated' if pool else 'no_supported_mapping',baseline_ranking=sorted(base,key=lambda n:(-base[n],n))[:5],python_edit_ranking=ranking('python'),formal_edit_ranking=ranking('formal'))
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--cases',nargs='+',default=['M12'],choices=sorted(INTERFACES)); p.add_argument('--repeat',type=int,choices=[1,2,3],default=2); p.add_argument('--max-candidates',type=int,default=5); args=p.parse_args()
    if args.max_candidates<1: p.error('positive candidate budget required')
    plan=json.loads((BASE/'plan.json').read_text()); rules_path=CONFIG/'public_rules.json'
    if digest(rules_path.read_bytes())!=plan['frozen']['localization/public_rules.json']: raise ValueError('Frozen requirements changed')
    rules=json.loads(rules_path.read_text()); scores={r['id']:r for r in json.loads((BASE/'scores.json').read_text())}
    out=ROOT.parent/'results/formal-v6-pilot'/('-'.join(sorted(args.cases))+f'-r{args.repeat}-c{args.max_candidates}'); out.mkdir(parents=True,exist_ok=True); records=[]
    for job in plan['jobs']:
        if job['method']!='lean' or job['case'] not in args.cases or job['repeat']!=args.repeat: continue
        try: r=run_job(job,scores,rules,out,args.max_candidates)
        except Exception as exc: r=dict(id=job['id'],status='error',error=str(exc),new_api_calls=0)
        records.append(r); print(json.dumps(r,ensure_ascii=False,indent=2)); (out/'report.json').write_text(json.dumps(records,ensure_ascii=False,indent=2))
    print('Results:',out,'New API calls: 0')
if __name__=='__main__': main()
