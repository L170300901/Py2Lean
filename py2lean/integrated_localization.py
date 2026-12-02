"""Offline integration of existing verified receipts; never submits API calls."""
import hashlib
from .exception_reranking import exception_ranker
from .feedback_study_v2 import message, source_for
from .localize import prompt
from .gemini import MODEL
import json


def validate_receipt(rec, row, baseline, job, arm):
    if any(rec.get(k) != v for k,v in dict(id=row['id'], arm=arm, mode='paid', status='completed').items()):
        raise ValueError('Invalid receipt identity/status')
    msg = prompt(row['case'], source_for(job).read_text(), 'lean') if arm == 'recovery' else message(job,row,baseline,arm)
    signature = hashlib.sha256(json.dumps([msg,MODEL,8192 if arm=='recovery' else 2048]).encode()).hexdigest()
    if rec.get('signature') != signature:
        raise ValueError('Receipt signature mismatch')


def integrate(row, evidence, recovery=None, feedback=None):
    updated = dict(row)
    used = []
    if updated['status']=='unresolved' and recovery is not None:
        if recovery.get('recovery_status')=='witness_checked' and recovery.get('evidence',{}).get('status')=='witness_checked' and recovery.get('proof'):
            updated.update(recovery['evidence'])
            used.append('recovery')
    if updated['status']=='witness_checked' and feedback is not None:
        updated['proposed'] = feedback['answer']['lines']
        used.append('lean_feedback')
    ranking, candidates = exception_ranker(updated,evidence,.5)
    return ranking,candidates,used
