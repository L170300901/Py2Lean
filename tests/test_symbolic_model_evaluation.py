import pytest
from py2lean.python_symbolic_model import convert

def test_conditional():
    assert convert('1 if x <= y else 0','x y')=='(if ((x <= y)) then 1 else 0)'
@pytest.mark.parametrize('expr',['f(x)','x.attr','x[0]','__import__("os")','1.5','unknown','[x]','True'])
def test_reject(expr):
    with pytest.raises(ValueError): convert(expr,'x')
def test_chain():
    assert '∧' in convert('1 if 0 < x <= 1 else 0','x')
