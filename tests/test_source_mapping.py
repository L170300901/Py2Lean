import pytest
from py2lean.source_mapping import discover, mutate
S='def contains(bound, x):\n    return int(bound <= x)\n'
E='if bound <= x then 1 else 0'
N=('bound','x')
def test_mapping():
    m=discover(S,E,N); assert len(m)==1 and m[0]['line']==2 and m[0]['path']==[1]
def test_mutation():
    r=mutate(S,E,N,discover(S,E,N)[0]); assert 'bound < x' in r['python_source']; assert '(bound < x)' in r['lean_expr']
def test_stale():
    with pytest.raises(ValueError): mutate(S+'\n',E,N,discover(S,E,N)[0])
def test_wrong_path():
    m=discover(S,E,N)[0]; m['path']=[2]
    with pytest.raises(ValueError): mutate(S,E,N,m)
def test_ambiguous():
    assert not discover(S+'\nother = bound <= x\n',E,N)
def test_mismatch():
    assert not discover(S,'if bound < x then 1 else 0',N)
