from py2lean.controlled_v91 import prepare,aggregate

def test_fixtures():
    s,u=prepare(); assert len(s)==len(u)==20
    assert sum(r['buggy'] for r in s)==sum(r['buggy'] for r in u)==10
    assert {r['level'] for r in s}=={1,2}; assert {r['level'] for r in u}=={3,4}

def test_unsupported_not_success():
    r=dict(level=3,method='gemini',buggy=True,status='unsupported',ranking=[],hit_rank=0)
    m=aggregate([r])[0]; assert m['top1_all']==0 and m['top1_supported'] is None and m['unsupported']==1
