"""Synthetic transport for plumbing tests only; never a performance measurement."""
import json

def google(endpoint, payload):
    assert endpoint == 'interactions'
    answer = {'lines': [1], 'reason': 'Synthetic fixture, not a prediction', 'expr': '0'}
    return {'status':'completed','model':payload['model'], 'steps':[{'type':'model_output','content':[{'type':'text','text':json.dumps(answer)}]}], 'usage':{'total_input_tokens':100,'total_output_tokens':20,'total_tokens':120}}
