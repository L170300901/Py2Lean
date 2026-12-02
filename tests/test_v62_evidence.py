from py2lean.candidate_selection import select_candidates
from py2lean.evidence_ranking import formal_scores,evidence,rank

def test_round_robin():
    pool=[dict(line=l,column=i,after=str(i)) for l in [5,6,8] for i in range(5)]
    assert [c['line'] for c in select_candidates(pool,{5:2,6:1},4)]==[5,6,8,5]
    assert [c['line'] for c in select_candidates(pool,{5:2},4,'sequential')]==[5]*4

def test_ambiguity_counts_lines_not_mutations():
    ts=[dict(candidate=i,line=l,python_clears=True) for i,l in enumerate([5,5,6])]
    raw,adj,groups=formal_scores(ts,[dict(expr='1',proof_status='proved',matched_python_candidates=[0,1,2])])
    assert raw=={5:1,6:1} and adj=={5:.5,6:.5} and groups[0]['ambiguous']

def test_evidence():
    c,e=evidence([dict(passed=False,executed=[5,6],exceptions=[{'line':6}]),dict(passed=True,executed=[5],exceptions=[])])
    assert c[6]==1 and e[6]==1 and rank(c,e)[0]==6
