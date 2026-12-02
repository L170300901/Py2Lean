"""Explicit structural mapping of simple scalar comparisons; not semantic equivalence."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
from .custom_case import lean_expr, load, typed
from .symbolic_constraints import parse

OPS = {ast.Lt:'<', ast.LtE:'≤', ast.Gt:'>', ast.GtE:'≥', ast.Eq:'=', ast.NotEq:'≠'}
FLIP = {'<':'≤','≤':'<','>':'≥','≥':'>'}
PYOPS = {'<':'<','≤':'<=','>':'>','≥':'>='}

def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

def walk(node, path=()):
    yield path, node
    for i, child in enumerate(node[1:], 1):
        if isinstance(child, tuple):
            yield from walk(child, path+(i,))

def comparisons(source, names):
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.Compare) and len(n.ops)==1 and type(n.ops[0]) in OPS:
            if all(isinstance(x, ast.Name) and x.id in names for x in [n.left,n.comparators[0]]):
                yield dict(line=n.lineno, column=n.col_offset, end_line=n.end_lineno, end_column=n.end_col_offset, python=ast.get_source_segment(source,n), lean=lean_expr((OPS[type(n.ops[0])],('var',n.left.id),('var',n.comparators[0].id))))

def discover(source, expr, names):
    tree=parse(expr,names)
    if typed(tree)!='rat': raise ValueError('Expected scalar model')
    out=[]
    for p in comparisons(source,names):
        matches=[path for path,n in walk(tree) if n[0] in OPS.values() or n[0] in ('<=','>=','==','!=') if lean_expr(n)==p['lean']]
        # Do not infer a unique correspondence for duplicate expressions.
        if len(matches)==1 and sum(q['lean']==p['lean'] for q in comparisons(source,names))==1:
            out.append(dict(p, path=list(matches[0]), source_sha256=digest(source), model_sha256=digest(expr)))
    return out

def replace(node,path,new):
    if not path: return new
    parts=list(node); i=path[0]; parts[i]=replace(parts[i],path[1:],new); return tuple(parts)

def mutate(source,expr,names,mapping):
    if mapping not in discover(source,expr,names): raise ValueError('Invalid, ambiguous or stale mapping')
    tree=parse(expr,names); path=tuple(mapping['path']); node=dict(walk(tree))[path]
    op={'<=':'≤','>=':'≥'}.get(node[0],node[0])
    if op not in FLIP: raise ValueError('Unsupported mutation')
    new=FLIP[op]; lines=source.encode().splitlines(keepends=True)
    if mapping['line']!=mapping['end_line']: raise ValueError('Multiline mutation unsupported')
    i=mapping['line']-1; a=mapping['column']; b=mapping['end_column']
    replacement=f'{node[1][1]} {PYOPS[new]} {node[2][1]}'.encode()
    lines[i]=lines[i][:a]+replacement+lines[i][b:]; changed=b''.join(lines).decode(); ast.parse(changed)
    return dict(line=mapping['line'], python_source=changed, lean_expr=lean_expr(replace(tree,path,(new,*node[1:]))), mapping=mapping)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('case'); p.add_argument('--subject',required=True); a=p.parse_args(); c=load(a.case); source=(c.root/'source.py').read_text(); maps=discover(source,a.subject,c.names)
    print(json.dumps(dict(case=c.name,mappings=maps,mutations=[mutate(source,a.subject,c.names,m) for m in maps if any(x in m['lean'] for x in ('<','>','≤','≥'))]),indent=2,ensure_ascii=False))

if __name__=='__main__': main()
