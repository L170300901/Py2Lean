"""Restricted scalar Lean syntax to Z3; candidates only, never proof authority."""
import re
from fractions import Fraction
from itertools import product

TOKEN = re.compile(r'[A-Za-z_][A-Za-z_0-9]*|[0-9]+|<=|>=|!=|==|&&|\|\||[^\s]')
OPS = {'∨':1,'||':1,'∧':2,'&&':2,'=':3,'==':3,'≠':3,'!=':3,'<':3,'>':3,'≤':3,'≥':3,'<=':3,'>=':3,'+':4,'-':4,'*':5,'/':5}

def parse(expr, names):
    tokens = TOKEN.findall(expr); pos = 0
    def take():
        nonlocal pos
        if pos == len(tokens): raise ValueError('Unexpected end')
        t = tokens[pos]; pos += 1; return t
    def expect(t):
        if take() != t: raise ValueError('Expected '+t)
    def read(minimum=0):
        nonlocal pos
        t = take()
        if t == 'if':
            c = read(); expect('then'); a = read(); expect('else'); b = read(); node = ('if',c,a,b)
        elif t == '(':
            node = read(); expect(')')
        elif t == '-': node = ('neg',read(6))
        elif t.isdecimal(): node = ('num',int(t))
        elif t in names: node = ('var',t)
        else: raise ValueError('Unsupported token '+t)
        while pos < len(tokens) and OPS.get(tokens[pos],-1) >= minimum:
            op = take(); node = (op,node,read(OPS[op]+1))
        return node
    result = read()
    if pos != len(tokens): raise ValueError('Trailing tokens')
    return result

def translate(node, variables):
    import z3
    op,*args = node
    if op == 'num': return z3.RealVal(args[0])
    if op == 'var': return variables[args[0]]
    a = translate(args[0],variables)
    if op == 'neg': return -a
    b = translate(args[1],variables)
    if op == 'if': return z3.If(a,b,translate(args[2],variables))
    if op == '/': return z3.If(b == 0,z3.RealVal(0),a/b)
    return {'+':lambda:a+b,'-':lambda:a-b,'*':lambda:a*b,'=':lambda:a==b,'==':lambda:a==b,'!=':lambda:a!=b,'≠':lambda:a!=b,'<':lambda:a<b,'>':lambda:a>b,'<=':lambda:a<=b,'≤':lambda:a<=b,'>=':lambda:a>=b,'≥':lambda:a>=b,'∧':lambda:z3.And(a,b),'&&':lambda:z3.And(a,b),'∨':lambda:z3.Or(a,b),'||':lambda:z3.Or(a,b)}[op]()

def search(names, expr, expected, rows, timeout_ms=5000):
    import z3
    names = names.split() if isinstance(names,str) else list(names)
    if not rows or any(len(r)!=len(names) for r in rows): raise ValueError('Invalid domain')
    # Preserve original Python types for replay; encode exact finite domain.
    lookup = {tuple(map(Fraction,r)):r for r in rows}
    vs = {n:z3.Real(n) for n in names}; xs = list(vs.values())
    def val(v): return z3.RealVal(str(v))
    cols = [sorted(set(c)) for c in zip(*lookup)]
    from math import prod
    solver = z3.Solver(); solver.set(timeout=timeout_ms)
    if prod(map(len,cols)) == len(lookup):
        solver.add(*[z3.Or(*[x==val(v) for v in col]) for x,col in zip(xs,cols)])
        encoding='cartesian'
    else:
        solver.add(z3.Or(*[z3.And(*[x==val(v) for x,v in zip(xs,r)]) for r in lookup]))
        encoding='exact_tuples'
    a=translate(parse(expr,names),vs); b=translate(parse(expected,names),vs)
    if not z3.is_arith(a) or not z3.is_arith(b): raise ValueError('Expected scalar arithmetic')
    solver.add(a!=b); result=solver.check()
    info=dict(solver_status=str(result),domain_encoding=encoding,solver_calls=1)
    if result != z3.sat:
        if result == z3.unknown: info['solver_reason']=solver.reason_unknown()
        return None,info
    model=solver.model()
    key=tuple(Fraction(model.eval(x,model_completion=True).as_fraction()) for x in xs)
    return lookup[key],info
