from collections import defaultdict, deque

def select_candidates(pool, scores, limit, mode='round_robin'):
    if limit < 1: raise ValueError('positive limit required')
    ordered=sorted(pool,key=lambda c:(-scores.get(c['line'],0),c['line'],c['column'],c['after']))
    if mode=='sequential': return ordered[:limit]
    if mode!='round_robin': raise ValueError('unknown mode')
    groups=defaultdict(deque)
    for c in ordered: groups[c['line']].append(c)
    result=[]
    while groups and len(result)<limit:
        for line in list(groups):
            result.append(groups[line].popleft())
            if not groups[line]: del groups[line]
            if len(result)==limit: break
    return result
