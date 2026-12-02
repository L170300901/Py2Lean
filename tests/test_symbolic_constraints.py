import pytest
from py2lean.symbolic_constraints import parse, search

def test_precedence():
    assert parse('a + b * 2',['a','b']) == ('+',('var','a'),('*',('var','b'),('num',2)))

def test_reject_unknown():
    with pytest.raises(ValueError): parse('sorry',[])

def test_solver_exact_domain():
    pytest.importorskip('z3')
    row,info=search('a b','if a = b then 0 else 1','1',[(1,2),(2,2)])
    assert row == (2,2) and info['solver_status']=='sat'

def test_solver_no_witness():
    pytest.importorskip('z3')
    row,info=search('a b','if a = b then 0 else 1','1',[(1,2),(2,1)])
    assert row is None and info['solver_status']=='unsat'
