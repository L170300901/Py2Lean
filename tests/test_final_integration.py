import json
from pathlib import Path
import pytest
from py2lean.final_integration import audit,digest,hit,metrics,unique,integrate

def test_hit():
    assert hit([9,2],[2])==2
    assert hit([], [2])==0

def test_missing_arm_not_zero_accuracy():
    r=metrics([dict(buggy=True,status='not_available',ranking=[],hit_rank=0)])
    assert r['top1'] is None and r['top1_all'] is None and r['not_available']==1

def test_unsupported_denominator():
    r=metrics([dict(buggy=True,status='recorded',ranking=[2],hit_rank=1),dict(buggy=True,status='unsupported',ranking=[],hit_rank=0)])
    assert r['top1']==1 and r['top1_all']==.5

def test_duplicate():
    with pytest.raises(ValueError): unique([{'id':1},{'id':1}],lambda r:r['id'])

def test_audit(tmp_path):
    p=tmp_path/'py2lean/source.py'; p.parent.mkdir(); p.write_text('x=1'); c=tmp_path/'results/localization-v2/calls'; c.mkdir(parents=True)
    j=dict(id='a',case='M01',version='buggy',method='python',repeat=1,source='source.py',source_sha256=digest(p.read_bytes()),prompt_sha256=digest(b'prompt'))
    plan=dict(model='model',jobs=[j]); assert audit(tmp_path,plan)[0]['status']=='missing_receipt'
    (c/'a.json').write_text(json.dumps(dict(id='a',model='model',prompt='prompt',status='completed',answer='answer')))
    assert audit(tmp_path,plan)[0]['status']=='verified_historical'
    p.write_text('x=2'); assert audit(tmp_path,plan)[0]['status']=='incompatible'

def test_uploaded_fixture_integration(tmp_path):
    root=Path(__file__).resolve().parents[1]
    if not (root/'results/final-v92/mock-01/results.json').exists(): pytest.skip('Archived experiment results required')
    s=integrate(root,tmp_path); assert len(s)==8
    assert sum(r['planned'] for r in s)==640
    assert json.loads((tmp_path/'historical_proof.json').read_text())['fixed_total']==60
