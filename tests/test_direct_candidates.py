import pytest
from py2lean.direct_candidates import parse_candidates,prioritize

def response(text,status='completed'):
    return {'status':status,'steps':[{'type':'model_output','content':[{'type':'text','text':text}]}]}

def test_valid():
    assert parse_candidates(response('```json\n{"indices":[2,0]}\n```'),3,2)==[2,0]
    assert parse_candidates(response('{"indices":[]}'),3,2)==[]
@pytest.mark.parametrize('text',['{"indices":[true]}','{"indices":[3]}','{"indices":[1,1]}','{"indices":[0,1,2]}','{"indices":[-1]}','{"indices":[],"code":"x"}'])
def test_invalid(text):
    with pytest.raises(ValueError): parse_candidates(response(text),3,2)
def test_incomplete():
    with pytest.raises(ValueError): parse_candidates(response('{"indices":[]}','incomplete'),3,2)
def test_order():
    assert prioritize([(0,),(1,),(2,)],[2,0],[(1,),(0,),(2,)])==[(2,),(0,),(1,)]
