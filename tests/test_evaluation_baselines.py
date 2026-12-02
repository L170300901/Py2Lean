from pathlib import Path
from py2lean.custom_case import load
from py2lean.evaluation_baselines import run,complexity,candidates
from py2lean.evaluation_runner import ranking
import pytest

def test_execution(tmp_path):
    c=load('cases/example_boundary'); r=run(c,'contains','execution',[2],None,tmp_path/'run')
    assert r['ranking']==[2] and r['python_executions']==12 and r['proof_attempts']==0

def test_budget(tmp_path):
    c=load('cases/example_boundary'); r=run(c,'contains','execution',[2],None,tmp_path/'run',max_executions=1)
    assert r['status']=='error' and r['python_executions']==0

def test_fixed(tmp_path):
    c=load('cases/example_boundary_fixed'); r=run(c,'contains','execution',[2],None,tmp_path/'run')
    assert r['ranking']==[]

def test_rank_validation():
    assert ranking('{"lines":[2]}',2)==[2]
    with pytest.raises(ValueError): ranking('{"lines":[3]}',2)

def test_complexity():
    assert complexity('def f(x):\n return 1 if x else 0')['branch_proxy']==2

def test_symbolic_no_lean(tmp_path,monkeypatch):
    import py2lean.evaluation_baselines as b
    c=load('cases/example_boundary')
    monkeypatch.setattr(b,'search',lambda names,e,expected,rows: (None,{'solver_status':'unsat'}) if e==expected else (rows[1],{'solver_status':'sat'}))
    def forbidden(*a,**k): raise AssertionError('Lean invoked')
    monkeypatch.setattr(b,'lean_values',forbidden); monkeypatch.setattr(b,'prove',forbidden)
    r=run(c,'contains','symbolic',[2],'if bound <= x then 1 else 0',tmp_path/'run')
    assert r['ranking']==[2] and r['trials'][0]['supported'] and r['solver_reproduced']
