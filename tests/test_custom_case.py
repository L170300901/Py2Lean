import json
from pathlib import Path
import pytest
from py2lean.custom_case import load, evaluate
from py2lean.symbolic_constraints import parse

EXAMPLE=Path(__file__).resolve().parents[1]/'cases/example_boundary'

def test_load():
    c=load(EXAMPLE)
    assert len(c.rows)==6
    assert all(row[0]>=0 for row in c.rows)
    assert c.spec('if bound <= x then 1 else 0').precondition=='(bound ≥ 0)'

def test_domain_limit():
    with pytest.raises(ValueError): load(EXAMPLE,5)

def test_subject_type():
    with pytest.raises(ValueError): load(EXAMPLE).spec('bound < x')

def test_fingerprint():
    assert load(EXAMPLE).fingerprint==load(EXAMPLE).fingerprint

def test_division():
    assert evaluate(parse('1 / 0',()),{})==0
