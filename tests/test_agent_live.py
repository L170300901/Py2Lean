from py2lean.agent_live import classify

def test_missing_model():
    assert classify(False,False,False,None,False)=='generation_incomplete'
def test_mismatch():
    assert classify(False,False,True,False,False)=='translation_mismatch'
def test_python_violation_not_hidden():
    assert classify(True,False,True,True,True)=='python_violation_observed'
def test_replay():
    assert classify(True,True,True,True,False)=='bug_reproduced'
