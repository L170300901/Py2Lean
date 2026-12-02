"""Generic AST literal/relational heuristic; no case-specific aliases or execution."""
import ast
from fractions import Fraction
from itertools import combinations

def literal(node):
    if isinstance(node,ast.Constant) and type(node.value) in (int,float): return Fraction(str(node.value))
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
        x=literal(node.operand)
        if x is not None: return -x if isinstance(node.op,ast.USub) else x
    return None

def guided_order(rows,source):
    tree=ast.parse(source); constants=set(); relational=False
    for n in ast.walk(tree):
        if isinstance(n,ast.Compare):
            for x in [n.left,*n.comparators]:
                v=literal(x)
                if v is not None: constants.add(v)
            relational |= any(literal(a) is None and literal(b) is None for a,b in zip([n.left,*n.comparators],n.comparators))
    if not rows: return []
    cols=[sorted(set(map(Fraction,c))) for c in zip(*rows)]
    targets=[{min(col,key=lambda x:(abs(x-k),x)) for k in constants} for col in cols]
    def score(row):
        r=list(map(Fraction,row)); hits=sum(x in t for x,t in zip(r,targets)); equal=sum(a==b for a,b in combinations(r,2)) if relational else 0
        return (-hits,-equal)
    return sorted(rows,key=score)
