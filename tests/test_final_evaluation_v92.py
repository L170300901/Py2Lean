import json
from pathlib import Path
import pytest
from py2lean.final_evaluation_v92 import (general_fixture, general_execution, validate, public_input, cost_report, reports, main)

@pytest.mark.parametrize('level',[3,4])
def test_general(level):
    if level==4: pytest.importorskip('torch')
    root=Path(f'cases/controlled/L{level}_01_buggy'); fixtures,tensor=general_fixture(root)
    r=general_execution(root,(root/'source.py').read_text(),'target',[],fixtures,tensor,100,12)
    assert r['status']=='violation_observed' and r['ranking']==([3] if level==3 else [2])
    assert r['python_executions']==2*len(fixtures)
    r=general_execution(root,(root/'source.py').read_text(),'target',[],fixtures,tensor,1,12)
    assert r['status']=='error' and r['python_executions']==0

def test_validate_all():
    pytest.importorskip('torch')
    labels={r['case']:r for r in json.loads(Path('evaluation/controlled_ground_truth.json').read_text())}
    for item in json.loads(Path('evaluation/controlled_inputs.json').read_text()):
        assert validate(item,labels[item['case']])['status']=='validated'
        assert set(public_input(Path(item['case']),item['function']))=={'source','function','assumptions','requirements'}

def test_cost():
    r=cost_report([], [{'reserved_usd':'.1','cost_usd':'.03'},{'reserved_usd':'.1'}])
    assert r['api_calls']==2 and r['unknown_cost_calls']==1 and r['known_estimated_usd']=='0.03'

def test_routing(monkeypatch,tmp_path):
    pytest.importorskip('torch')
    import py2lean.final_evaluation_v92 as m
    def fake(*args):
        return dict(status='no_observed_violation',ranking=[],python_executions=0,solver_calls=0,proof_attempts=0,consistent=True,proved=True,trials=[])
    monkeypatch.setattr(m,'run',fake)
    monkeypatch.setattr('sys.argv',['v92','--out',str(tmp_path/'out')]); main()
    rows=json.loads((tmp_path/'out/results.json').read_text()); assert len(rows)==160
    assert sum(r['status']=='unsupported' for r in rows)==40
    assert all(r['status']!='unsupported' for r in rows if r['method'] in ('gemini','execution'))
