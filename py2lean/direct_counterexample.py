"""Strict JSON row-index proposals; no generated code execution."""
import json,re

def parse_candidates(response,n,limit):
    if response.get('status')!='completed': raise ValueError('Incomplete response')
    raw='\n'.join(p['text'] for s in response.get('steps',response.get('outputs',[])) if s.get('type')=='model_output' for p in s.get('content',[]) if p.get('type')=='text').strip()
    fence=re.fullmatch(r'```(?:json)?\s*(.*?)\s*```',raw,re.S|re.I)
    obj=json.loads(fence[1] if fence else raw)
    if not isinstance(obj,dict) or set(obj)!={'indices'}: raise ValueError('Expected indices object')
    ids=obj['indices']
    if not isinstance(ids,list) or len(ids)>limit or any(type(i) is not int or not 0<=i<n for i in ids) or len(set(ids))!=len(ids): raise ValueError('Invalid indices')
    return ids

def prioritize(rows,indices,order):
    chosen=[rows[i] for i in indices]
    return chosen+[r for r in order if r not in chosen]

def make_prompt(source,scope,api,names,rule,rows,limit):
    domain='\n'.join(f'{i}: '+', '.join(map(str,r)) for i,r in enumerate(rows))
    return f'''Analyze the supplied Python implementation against the requirement. It may be correct. Select up to {limit} distinct input row indices most likely to violate the requirement, ordered by likelihood. Return only JSON {{"indices": [0, 1]}} (example format), or {{"indices": []}} if no suspected violation. Do not generate code or assume any observed execution results.
Inputs in order: {names}
Scope: {scope}
API documentation: {api}
Requirement: {rule['description']}
Expected scalar observation: {rule['expected']}
Python source:\n{source}\nAdmissible input rows (zero-based indices):\n{domain}'''
