"""Domain-only ordering, with seeded tie breaking supplied by caller."""
from fractions import Fraction

def boundary_order(rows):
    if not rows: return []
    cols = [sorted(set(map(Fraction,c))) for c in zip(*rows)]
    def score(row):
        return sum(min(col.index(Fraction(x)),len(col)-1-col.index(Fraction(x))) for x,col in zip(row,cols))
    return sorted(rows,key=score)
