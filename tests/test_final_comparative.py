import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from py2lean import final_comparative as f

def args(): return SimpleNamespace(max_tokens=2048,max_calls=1,budget=Decimal('.4'))
def test_cache_exact():
    source='x'; msg='prompt'; j=dict(id='x',source_sha256=f.digest(source.encode()),prompt_sha256=f.digest(msg.encode())); r=dict(id='x',status='completed',model=f.gemini.MODEL,prompt=msg); p=dict(model=f.gemini.MODEL,max_output_tokens=2048,thinking_level='low')
    assert f.compatible(j,r,source,msg,p,2048)
    assert not f.compatible(j,r,source,msg,p,1024)
    assert not f.compatible(j,r,source,'different',p,2048)
def test_budget_no_network(tmp_path):
    a=args(); a.budget=Decimal('.00001')
    with patch.object(f.gemini,'google') as api:
        with pytest.raises(RuntimeError,match='budget_guard'): f.Ledger(tmp_path,a).request('a','hello')
        api.assert_not_called()
def test_resume_unknown(tmp_path):
    with patch.object(f.gemini,'google',side_effect=TimeoutError) as api:
        with pytest.raises(RuntimeError,match='unknown_cost'): f.Ledger(tmp_path,args()).request('a','hello')
        with pytest.raises(RuntimeError,match='unresolved'): f.Ledger(tmp_path,args()).request('a','hello')
        with pytest.raises(RuntimeError,match='unknown_cost'): f.Ledger(tmp_path,args()).request('b','hello')
        assert api.call_count==1

def test_resume_receipt(tmp_path):
    response=dict(status='completed',steps=[dict(type='model_output',content=[dict(type='text',text='ok')])])
    with patch.object(f.gemini,'google',return_value=response) as api, patch.object(f.gemini,'estimate_usd',return_value='0.01'):
        assert f.Ledger(tmp_path,args()).request('a','hello')=='ok'
        assert f.Ledger(tmp_path,args()).request('a','hello')=='ok'
        assert api.call_count==1
        with pytest.raises(RuntimeError,match='budget_guard'): f.Ledger(tmp_path,args()).request('b','hello')

def test_symbolic_no_proof_gate():
    r=dict(original_violations=1,trials=[dict(candidate=0,line=2,python_clears=True)],lean_trials=[dict(expr='1',matched_python_candidates=[0],proof_status='unresolved')],rankings={'gemini':[1]},coverage={},exception={})
    with patch.object(f,'search',return_value=(None,{'solver_status':'unsat'})):
        ranking,calls,groups=f.symbolic_rank(r,'M12','1')
    assert ranking==[2,1] and calls==1 and groups
    assert r['lean_trials'][0]['proof_status']=='unresolved'

def test_general_mock(tmp_path):
    item=next(i for i in f.controlled.read('evaluation/controlled_inputs.json') if i['case'].endswith('L3_01_buggy'))
    a=SimpleNamespace(mode='mock',max_executions=10000,max_mutations=12,current_repeat=1)
    with patch.object(f.gemini,'google') as api:
        rows,_=f.controlled_job(item,a,None,tmp_path); api.assert_not_called()
    assert [r['status'] for r in rows]==['ranked','violation_observed','unsupported','unsupported']
