from pathlib import Path
import pytest
from py2lean.custom_case import load
from py2lean.custom_agent import model_answer, generation_prompt
from py2lean import custom_agent as agent
from types import SimpleNamespace

@pytest.fixture
def case(): return load(Path(__file__).resolve().parents[1]/'cases/example_boundary')

def test_model(case):
    assert model_answer('```json\n{"expr":"if bound <= x then 1 else 0"}\n```',case)== '(if (bound ≤ x) then 1 else 0)'

@pytest.mark.parametrize('raw',['{"expr":"bound < x"}','{"expr":"0","proof":"sorry"}','{"expr":"by sorry"}'])
def test_invalid(case,raw):
    with pytest.raises(ValueError): model_answer(raw,case)

def test_prompt(case):
    assert 'preserving bugs' in generation_prompt(case,'contains')

def test_mock_incomplete(case,tmp_path):
    args=SimpleNamespace(mode='mock',mock_subject='by sorry')
    r=agent.run(case,args,tmp_path/'run')
    assert r['status']=='generation_incomplete' and r['api_calls']==0
