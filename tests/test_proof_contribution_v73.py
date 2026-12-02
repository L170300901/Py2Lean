import pytest
from py2lean.proof_contribution_v73 import split_rows, classify, summarize

def test_split():
    a,b=split_rows([(i,) for i in range(5)],2,42)
    assert len(a)==2 and len(b)==3 and not set(a)&set(b)
    assert (a,b)==split_rows([(i,) for i in range(5)],2,42)

def test_budget():
    assert len(split_rows([(0,),(1,)],99,42)[1])==1
    with pytest.raises(ValueError): split_rows([(0,)],1,42)

def test_classify():
    assert classify(True,False)=='proven'
    assert classify(False,True)=='refuted'
    assert classify(False,False)=='unresolved'
    with pytest.raises(ValueError): classify(True,True)

def test_summary():
    r=summarize([dict(status='refuted',test_pass=True,heldout_violation=True,solver_status='sat')])
    assert r['test_pass_heldout_violation']==1 and r['z3_sat']==1
