from pathlib import Path
from py2lean.custom_case import load
from py2lean.custom_pipeline import observations


def test_external_observations():
    c=load(Path(__file__).resolve().parents[1]/'cases/example_boundary')
    source=(c.root/'source.py').read_text()
    assert observations(c,source,'contains')==[0,1,1,0,0,1]
    assert observations(c,source.replace('<=','<'),'contains')==[0,0,1,0,0,0]
