from .python_symbolic_model import convert

def search(names,expr,expected,rows):
    from .symbolic_constraints import search as shared_search
    return shared_search(names,convert(expr,names),expected,rows)
