import pytest
from py2lean import feedback_study_v2 as f
from py2lean import feedback_mock

def test_mock_parse():
    assert f.extract(feedback_mock.google('interactions',{'model':'mock'}),'x=1')['lines']==[1]

def test_incomplete():
    with pytest.raises(ValueError): f.extract({'status':'incomplete'},'x=1')

def test_invalid():
    with pytest.raises(ValueError): f.extract(feedback_mock.google('interactions',{'model':'mock'}),'')

def test_metrics():
    m=f.metrics([{'version':'buggy','hit_rank':2},{'version':'buggy','hit_rank':None},{'version':'fixed','ranking':[1]}]); assert m['top1']==0 and m['top3']==.5 and m['mrr5']==.25 and m['fixed_alarms']==1

def test_mock_no_network(tmp_path,monkeypatch):
    monkeypatch.setattr(f,'OUT',tmp_path)
    def forbidden(*args): raise AssertionError('Network forbidden')
    monkeypatch.setattr(f.gemini,'google',forbidden)
    args=['--cases','M14','--repeat','2','--mode','mock']
    f.main(args+['--limit','1']); assert len(list(tmp_path.rglob('*.json')))==1
    f.main(args); assert len(list(tmp_path.rglob('report-*.json')))==1
    f.main(args+['--limit','1'])

def test_failed_receipt(tmp_path,monkeypatch):
    monkeypatch.setattr(f,'OUT',tmp_path)
    def fail(*args): raise TimeoutError('synthetic timeout')
    monkeypatch.setattr(f.feedback_mock,'google',fail)
    args=['--cases','M14','--repeat','2','--mode','mock']
    with pytest.raises(SystemExit,match='Failed'): f.main(args)
    with pytest.raises(SystemExit,match='no automatic retry'): f.main(args)

def test_recovery_mock(tmp_path,monkeypatch):
    monkeypatch.setattr(f,'OUT',tmp_path)
    f.main(['--cases','M15','--repeat','1','--recover','--mode','mock'])
    p=next(tmp_path.rglob('*-recovery.json')); assert f.load(p)['recovery_status']=='synthetic_not_verified'
