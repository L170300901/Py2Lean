from py2lean.python_only_ablation import rank

def test_no_lean_gate():
    row={'ranking':[5,6], 'status':'ranked'}
    ev={'failed':4,'coverage':{5:2/3,6:2/3},'exception_scores':{6:1.0}}
    assert rank(row,ev)[0]==[6,5]

def test_no_violation():
    assert rank({'ranking':[5]}, {'failed':0})==([],set())

def test_exception_candidate():
    ev={'failed':1,'coverage':{},'exception_scores':{6:1.0}}
    assert rank({'ranking':[]},ev)[0]==[6]

def test_coverage_only():
    ev={'failed':1,'coverage':{2:.8,3:.9},'exception_scores':{2:1.0}}
    assert rank({'ranking':[2]},ev,False,True,False)[0]==[3,2]
