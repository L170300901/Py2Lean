"""Translate a restricted Python expression to the existing scalar grammar; never eval."""
import ast,json,re

def convert(expr,names):
    if not isinstance(expr,str) or len(expr)>1500: raise ValueError('Invalid expression size')
    tree=ast.parse(expr,mode='eval'); names=set(names.split() if isinstance(names,str) else names)
    ops={ast.Add:'+',ast.Sub:'-',ast.Mult:'*',ast.Div:'/',ast.Lt:'<',ast.LtE:'<=',ast.Gt:'>',ast.GtE:'>=',ast.Eq:'=',ast.NotEq:'!='}
    def walk(n):
        if isinstance(n,ast.Constant) and type(n.value) is int and abs(n.value)<=10**12: return str(n.value)
        if isinstance(n,ast.Name) and n.id in names: return n.id
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.USub): return '(-'+walk(n.operand)+')'
        if isinstance(n,ast.BinOp) and type(n.op) in ops: return '('+walk(n.left)+' '+ops[type(n.op)]+' '+walk(n.right)+')'
        if isinstance(n,ast.Compare) and all(type(o) in ops for o in n.ops):
            return '('+' ∧ '.join('('+walk(l)+' '+ops[type(o)]+' '+walk(r)+')' for l,o,r in zip([n.left]+n.comparators,n.ops,n.comparators))+')'
        if isinstance(n,ast.BoolOp) and isinstance(n.op,(ast.And,ast.Or)): return '('+(' ∧ ' if isinstance(n.op,ast.And) else ' ∨ ').join(map(walk,n.values))+')'
        if isinstance(n,ast.IfExp): return '(if '+walk(n.test)+' then '+walk(n.body)+' else '+walk(n.orelse)+')'
        raise ValueError('Unsupported AST: '+type(n).__name__)
    return walk(tree.body)

def parse_response(response,names):
    from .gemini_response_parser import extract_text
    raw=extract_text(response); match=re.fullmatch(r'```(?:json)?\s*(.*?)\s*```',raw,re.S|re.I)
    obj=json.loads(match.group(1) if match else raw)
    if not isinstance(obj,dict) or set(obj)!={'expr'}: raise ValueError('Expected expr only')
    return obj['expr'],convert(obj['expr'],names)
