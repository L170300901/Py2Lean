"""External scalar case manifest. Adapters are trusted local Python code."""
import argparse
import hashlib
import json
import keyword
import re
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from pathlib import Path
from .symbolic_constraints import parse
from .formal_preconditions import FormalSpec


def typed(node):
    op,*a=node
    if op in ('num','var'): return 'rat'
    kinds=[typed(x) for x in a]
    if op=='if' and kinds==['bool','rat','rat']: return 'rat'
    if op in ('+','-','*','/','neg') and all(k=='rat' for k in kinds): return 'rat'
    if op in ('=','≠','!=','==','<','>','≤','≥','<=','>=') and kinds==['rat','rat']: return 'bool'
    if op in ('∧','∨','&&','||') and kinds==['bool','bool']: return 'bool'
    raise ValueError('Invalid expression types')


def evaluate(node, env):
    op,*a=node
    if op=='num': return Fraction(a[0])
    if op=='var': return env[a[0]]
    x=evaluate(a[0],env)
    if op=='neg': return -x
    if op=='if': return evaluate(a[1] if x else a[2],env)
    y=evaluate(a[1],env)
    return {'+':lambda:x+y,'-':lambda:x-y,'*':lambda:x*y,'/':lambda:x/y if y else Fraction(0),'=':lambda:x==y,'==':lambda:x==y,'≠':lambda:x!=y,'!=':lambda:x!=y,'<':lambda:x<y,'>':lambda:x>y,'≤':lambda:x<=y,'<=':lambda:x<=y,'≥':lambda:x>=y,'>=':lambda:x>=y,'∧':lambda:x and y,'&&':lambda:x and y,'∨':lambda:x or y,'||':lambda:x or y}[op]()


def lean_expr(node):
    op,*a=node
    if op=='num': return str(a[0])
    if op=='var': return a[0]
    if op=='neg': return '(-'+lean_expr(a[0])+')'
    if op=='if': return '(if '+lean_expr(a[0])+' then '+lean_expr(a[1])+' else '+lean_expr(a[2])+')'
    op={'<=':'≤','>=':'≥','!=':'≠','==':'=','&&':'∧','||':'∨'}.get(op,op)
    return '('+lean_expr(a[0])+' '+op+' '+lean_expr(a[1])+')'


@dataclass(frozen=True)
class CustomCase:
    root: Path
    name: str
    names: tuple
    rows: tuple
    precondition: str
    expected: str
    fingerprint: str
    def spec(self, subject):
        node=parse(subject,self.names)
        if typed(node)!='rat': raise ValueError('Subject must be scalar')
        return FormalSpec(self.name,self.names,lean_expr(node),self.expected,self.precondition)


def load(root, max_rows=10000):
    root=Path(root).resolve()
    files={n:(root/n).read_bytes() for n in ('source.py','adapter.py','assumptions.json','requirements.json')}
    a=json.loads(files['assumptions.json']); r=json.loads(files['requirements.json'])
    names=tuple(a['parameters'])
    reserved={'if','then','else','True','False','subject','required','valid_input','correctness','by','let','match','fun','theorem','def','import','h_valid','Type','Prop','Rat','where','in','do','end','open','namespace','variable','forall'}
    if not names or len(set(names))!=len(names) or any(not isinstance(n,str) or not re.fullmatch('[A-Za-z][A-Za-z0-9_]*',n) or keyword.iskeyword(n) or n in reserved for n in names): raise ValueError('Invalid parameter names')
    if set(a['domain'])!=set(names): raise ValueError('Domain keys must match parameters')
    cols=[]; count=1
    for n in names:
        values=a['domain'][n]
        if not isinstance(values,list) or not values or any(type(v) not in (int,str) for v in values): raise ValueError('Use integer or rational string domain values')
        col=tuple(dict.fromkeys(Fraction(v) for v in values)); count*=len(col)
        if count>max_rows: raise ValueError('Domain exceeds max_rows')
        cols.append(col)
    pre=a.get('precondition','True'); pn=None if pre=='True' else parse(pre,names)
    if pn is not None and typed(pn)!='bool': raise ValueError('Precondition must be Boolean')
    en=parse(r['expected'],names)
    if typed(en)!='rat': raise ValueError('Expected must be scalar')
    rows=tuple(row for row in product(*cols) if pn is None or evaluate(pn,dict(zip(names,row))))
    if not rows: raise ValueError('No valid inputs in finite domain')
    hashes={n:hashlib.sha256(b).hexdigest() for n,b in files.items()}
    fp=hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()
    return CustomCase(root,root.name,names,rows,'True' if pn is None else lean_expr(pn),lean_expr(en),fp)


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('case'); p.add_argument('--subject'); p.add_argument('--max-rows',type=int,default=10000); args=p.parse_args()
    c=load(args.case,args.max_rows)
    print(json.dumps(dict(case=c.name,parameters=c.names,valid_rows=len(c.rows),rows=[[str(v) for v in row] for row in c.rows],precondition=c.precondition,expected=c.expected,fingerprint=c.fingerprint),indent=2,ensure_ascii=False))
    if args.subject: print(c.spec(args.subject).theorem_statement())

if __name__=='__main__': main()
