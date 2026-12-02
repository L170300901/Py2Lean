from py2lean.boundary_testing import boundary_order
from py2lean.python_guided_testing import guided_order
from py2lean.controlled_budget_evaluation import replay

def test_boundary():
    assert boundary_order([(2,),(1,),(3,)])==[(1,),(3,),(2,)]
def test_guided():
    assert guided_order([(9,),(11,),(10,)],'def f(x): return x >= 10')[0]==(10,)
def test_replay_budget():
    r=replay([(0,),(1,),(2,)],2,lambda:lambda x:x[0],lambda x:0)
    assert r['detected'] and r['executions']==2
def test_replay_error():
    def fn(x):
        if x[0]==0: raise ValueError('bad')
        return 1
    r=replay([(0,),(1,)],2,lambda:fn,lambda x:0)
    assert r['detected'] and r['executions']==2 and len(r['errors'])==1
