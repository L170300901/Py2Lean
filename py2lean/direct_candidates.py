"""Strict candidate parser: only supplied domain indices, never executable code."""
import json,re

def parse_candidates(response, size, limit):
    if response.get('status') != 'completed':
        raise ValueError('Incomplete response')
    steps=response.get('steps',response.get('outputs',[]))
    raw='\n'.join(c['text'] for s in steps if s.get('type')=='model_output' for c in s.get('content',[]) if c.get('type')=='text').strip()
    fence=re.fullmatch(r'```(?:json)?\s*(.*?)\s*```',raw,re.S|re.I)
    obj=json.loads(fence.group(1) if fence else raw)
    if not isinstance(obj,dict) or set(obj)!={'indices'}: raise ValueError('Expected indices object')
    ids=obj['indices']
    if not isinstance(ids,list) or len(ids)>limit or any(type(i) is not int or not 0<=i<size for i in ids) or len(set(ids))!=len(ids): raise ValueError('Invalid candidate indices')
    return ids

def prioritize(rows, ids, order):
    selected=[rows[i] for i in ids]
    return selected+[r for r in order if r not in selected]
