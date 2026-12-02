from py2lean.integrated_localization import integrate

ROW=dict(case='X',version='buggy',status='witness_checked',coverage_scores={'1':.5,'2':.5},proposed=[1,2])
E={('X','buggy'):{'exception_scores':{2:1}}}

def test_exception():
    assert integrate(ROW,E)[0]==[2,1]

def test_gate():
    assert integrate(dict(ROW,status='unresolved'),E)[0]==[]

def test_recovery():
    rec=dict(recovery_status='witness_checked',evidence=ROW,proof='cached proof')
    assert integrate(dict(ROW,status='unresolved'),E,rec)[0]==[2,1]

def test_feedback():
    assert integrate(ROW,{},feedback={'answer':{'lines':[2,1]}})[0]==[2,1]
    assert ROW['proposed']==[1,2]
