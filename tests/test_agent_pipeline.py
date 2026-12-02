from py2lean.agent_pipeline import final_status

def test_confirmed_witness():
    assert final_status([0],True,True,False)=='bug_reproduced'

def test_proof_cannot_hide_python_violation():
    assert final_status([0],False,True,True)=='python_violation_observed'

def test_mismatch_cannot_be_proven():
    assert final_status([],False,False,True)=='translation_mismatch'

def test_scalar_proof_scope():
    assert final_status([],False,True,True)=='scalar_model_proved'

def test_no_observed_violation_not_proof():
    assert final_status([],False,True,False)=='no_observed_violation'
