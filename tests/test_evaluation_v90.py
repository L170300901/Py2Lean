from py2lean.evaluation_v90 import metrics, rankings

def test_empty():
    assert metrics([])['top1'] is None

def test_misses_in_denominator():
    r=metrics([dict(buggy=True,hit_rank=1,ranking=[2]),dict(buggy=True,hit_rank=0,ranking=[]),dict(buggy=False,hit_rank=0,ranking=[1])])
    assert r['top1']==.5 and r['mrr']==.5 and r['fpr']==1

def test_ablation():
    r={'ranking':[3],'trials':[{'edit':{'line':2},'result':{'consistent':True,'violations':[],'proof':{'proved':False}}},{'edit':{'line':3},'result':{'consistent':True,'violations':[],'proof':{'proved':True}}}]}
    assert rankings(r)=={'symbolic_replay':[2,3],'proposed':[3]}
