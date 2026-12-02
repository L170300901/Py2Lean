"""Fixed development weights; ambiguity is an optional ablation."""
import math
ALPHA,BETA,GAMMA,DELTA=.75,.5,1.,1.

def evidence(details):
    failed=sum(not d['passed'] for d in details); passed=len(details)-failed
    lines={n for d in details for n in d['executed']}
    coverage={}
    for n in lines:
        hits=[d for d in details if n in d['executed']]; bad=sum(not d['passed'] for d in hits)
        if bad: coverage[n]=bad/math.sqrt(failed*len(hits))
    exceptions={}
    for n in {e['line'] for d in details for e in d['exceptions']}:
        a=sum(not d['passed'] and any(e['line']==n for e in d['exceptions']) for d in details)
        b=sum(d['passed'] and any(e['line']==n for e in d['exceptions']) for d in details)
        exceptions[n]=max(0,(a/failed if failed else 0)-(b/passed if passed else 0))
    return coverage,exceptions

def formal_scores(trials,lean_trials):
    by_id={t['candidate']:t for t in trials}; raw={}; adjusted={}; groups=[]
    for m in lean_trials:
        if m.get('proof_status')!='proved': continue
        lines=sorted({by_id[i]['line'] for i in m['matched_python_candidates'] if by_id[i].get('python_clears')})
        if not lines: continue
        groups.append(dict(expr=m['expr'],lines=lines,ambiguous=len(lines)>1))
        for l in lines: raw[l]=1.; adjusted[l]=max(adjusted.get(l,0),1/len(lines))
    return raw,adjusted,groups

def rank(*components):
    keys=set().union(*(set(c) for c in components))
    return sorted(keys,key=lambda l:(-sum(c.get(l,0) for c in components),l))[:5]
