"""Matched scalar evidence experiment; trusted local sources only."""
import ast
from dataclasses import replace
from .custom_case import evaluate, parse
from .custom_pipeline import observations, lean_values, prove
from .source_mapping import comparisons, discover, mutate, FLIP, PYOPS
from .symbolic_constraints import search

METHODS=('gemini','execution','symbolic','proposed')

def complexity(source):
    nodes=list(ast.walk(ast.parse(source)))
    return dict(sloc=sum(bool(s.strip()) and not s.lstrip().startswith('#') for s in source.splitlines()), ast_nodes=len(nodes), branch_proxy=1+sum(isinstance(n,(ast.If,ast.IfExp,ast.For,ast.While,ast.ExceptHandler)) for n in nodes)+sum(len(n.values)-1 for n in nodes if isinstance(n,ast.BoolOp)))

def candidates(source,names,limit):
    from .source_mapping import lean_expr
    for p in sorted(comparisons(source,names),key=lambda p:(p['line'],p['column']))[:limit]:
        node=parse(p['lean'],names); op=node[0]
        if op not in FLIP or p['line']!=p['end_line']: continue
        lines=source.encode().splitlines(keepends=True); i=p['line']-1
        new=f'{node[1][1]} {PYOPS[FLIP[op]]} {node[2][1]}'.encode()
        lines[i]=lines[i][:p['column']]+new+lines[i][p['end_column']:]
        yield p,b''.join(lines).decode()

def rank(lines, supported):
    return sorted(set(supported))+[x for x in lines if x not in supported]

def run(case,function,method,lines,expr,out,max_mutations=12,max_executions=10000,rounds=3,timeout=15):
    out.mkdir(parents=True,exist_ok=False)
    r=dict(method=method,ranking=[],status='unresolved',python_executions=0,solver_calls=0,proof_attempts=0,consistent=None,proved=None,trials=[])
    source=(case.root/'source.py').read_text()
    def observe(src,rows):
        if r['python_executions']+len(rows)>max_executions: raise RuntimeError('execution_budget')
        r['python_executions']+=len(rows)
        return observations(replace(case,rows=tuple(rows)),src,function)
    def values(e,rows):
        node=parse(e,case.names); return [evaluate(node,dict(zip(case.names,row))) for row in rows]
    def verify(e,actual,expected,folder):
        spec=case.spec(e)
        if method=='proposed':
            model,required=lean_values(case,spec,timeout)
            return model==actual and required==expected
        return values(spec.subject,case.rows)==actual
    def proof(e,folder):
        folder.mkdir(parents=True,exist_ok=True)
        p=prove(case.spec(e),folder,rounds,timeout); r['proof_attempts']+=len(p['attempts']); return p['proved']
    try:
        if method=='gemini':
            r.update(ranking=lines,status='ranked' if lines else 'no_alarm'); return r
        expected=values(case.expected,case.rows); actual=observe(source,case.rows); bad=actual!=expected
        if method in ('symbolic','proposed'):
            expr=case.spec(expr).subject
            r['consistent']=verify(expr,actual,expected,out)
            if not r['consistent']: r['status']='translation_mismatch'; return r
            row,info=search(case.names,expr,case.expected,case.rows); r['solver_calls']+=1; r['solver']=info
            if row is not None:
                a=observe(source,[row])[0]; b=values(case.expected,[row])[0]
                r['solver_reproduced']=a!=b
            if method=='proposed': r['proved']=proof(expr,out/'original')
        if not bad:
            r['status']='no_observed_violation'; return r
        supported=[]
        for p,changed in candidates(source,case.names,max_mutations):
            actual_mut=observe(changed,case.rows); ok=actual_mut==expected
            trial=dict(line=p['line'],clears=ok,supported=False)
            r['trials'].append(trial)
            if ok and method in ('symbolic','proposed'):
                maps=[m for m in discover(source,expr,case.names) if all(m[k]==p[k] for k in p)]
                if len(maps)!=1: continue
                edit=mutate(source,expr,case.names,maps[0]); e=edit['lean_expr']
                ok=verify(e,actual_mut,expected,out)
                if ok:
                    _,info=search(case.names,e,case.expected,case.rows); r['solver_calls']+=1; ok=info['solver_status']=='unsat'
                if ok and method=='proposed': ok=proof(e,out/f'mutation-{len(r["trials"])}')
            trial['supported']=ok
            if ok: supported.append(p['line'])
        r.update(ranking=rank(lines,supported),status='violation_observed')
    except Exception as exc:
        r.update(status='error',error=str(exc),ranking=[])
    return r
