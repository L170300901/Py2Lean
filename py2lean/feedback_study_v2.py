"""Offline-first matched feedback pilot. No automatic retry of ambiguous paid calls."""
import argparse
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from . import gemini, feedback_mock
from .localize import ROOT, prompt, parse_answer, localize
from .ranking_ablation import rerank

BASE = ROOT.parent / 'results/localization-v2'
OUT = ROOT.parent / 'results/feedback-v2'
ARMS = ('gemini_self','lean_self','python_feedback','lean_feedback')

def load(p): return json.loads(p.read_text())
def save(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj, indent=2))
    tmp.replace(p)

def source_for(job):
    p = ROOT / job['source']
    if hashlib.sha256(p.read_bytes()).hexdigest() != job['source_sha256']:
        raise ValueError('Source hash mismatch: '+str(p))
    return p

def message(job, row, baseline, arm):
    source = source_for(job).read_text()
    initial = baseline if arm == 'gemini_self' else row
    msg = prompt(row['case'], source, 'python')
    msg += '\nReassess independently. Distinguish the causal operation from downstream symptoms. Trace the supplied inputs through the numbered source. Do not assume a bug exists. Return JSON with lines and reason. Initial ranking: '+json.dumps(initial.get('proposed', []))
    if arm in ('python_feedback','lean_feedback'):
        msg += '\nObserved evidence: '+json.dumps({k:row[k] for k in ('witness','coverage_scores','tested','violating_inputs') if k in row})
    if arm == 'lean_feedback':
        msg += '\nChecked scalar model and theorem:\n'+(BASE / row['proof']).read_text()
        msg += '\nThe theorem establishes a scalar-model violation, not the causal source line. Explain the connection to the Python operation; consider abstraction limitations.'
    return msg

def extract(response, source):
    if response.get('status') != 'completed': raise ValueError('Incomplete response')
    text = '\n'.join(p['text'] for s in response.get('steps',[]) if s['type']=='model_output' for p in s.get('content',[]) if p['type']=='text')
    return parse_answer(text, source)

def metrics(rows):
    buggy = [r for r in rows if r['version']=='buggy']
    fixed = [r for r in rows if r['version']=='fixed']
    ranks = [r['hit_rank'] for r in buggy]
    return dict(n_buggy=len(buggy), n_fixed=len(fixed), **{f'top{k}':sum(x is not None and x<=k for x in ranks)/len(ranks) if ranks else None for k in (1,3,5)}, mrr5=sum(1/x for x in ranks if x and x<=5)/len(ranks) if ranks else None, fixed_alarms=sum(bool(r['ranking']) for r in fixed))

def main(argv=None):
    p=argparse.ArgumentParser()
    p.add_argument('--cases',nargs='+',default=['M14','M15'])
    p.add_argument('--repeat',type=int)
    p.add_argument('--version',choices=['buggy','fixed','both'],default='buggy')
    p.add_argument('--mode',choices=['plan','mock','paid'],default='plan')
    p.add_argument('--limit',type=int,default=4)
    p.add_argument('--budget',type=Decimal,default=Decimal('0.35'))
    p.add_argument('--recover',action='store_true')
    a=p.parse_args(argv)
    if a.limit<1 or a.budget<=0: p.error('Positive limit and budget required')
    jobs={j['id']:j for j in load(BASE/'plan.json')['jobs']}
    rows=load(BASE/'scores.json'); lookup={(r['case'],r['version'],r['repeat'],r['method']):r for r in rows}
    selected=[r for r in rows if r['method']=='lean' and r['case'] in a.cases and (a.repeat is None or r['repeat']==a.repeat) and (a.version=='both' or r['version']==a.version)]
    tasks=[]; skipped=[]
    for r in selected:
        j=jobs[r['id']]; source_for(j)
        b=lookup[(r['case'],r['version'],r['repeat'],'python')]
        if a.recover:
            if r['status']=='unresolved': tasks.append((r,b,j,'recovery',prompt(r['case'],source_for(j).read_text(),'lean')))
        elif r['status']=='witness_checked' and b['status'] in ('ranked','no_alarm'):
            for arm in ARMS: tasks.append((r,b,j,arm,message(j,r,b,arm)))
        else: skipped.append(r['id'])
    print('Mode:',a.mode,'Tasks:',len(tasks),'Skipped:',skipped)
    if not tasks: return
    if a.mode=='plan':
        for r,b,j,arm,msg in tasks: print(r['id'],arm)
        return
    folder=OUT/a.mode/gemini.MODEL
    transport=feedback_mock.google if a.mode=='mock' else gemini.google
    labels=load(ROOT/'localization/line_labels.json'); results=[]; submitted=0; reserved=Decimal(0)
    for r,b,j,arm,msg in tasks:
        path=folder/(r['id']+'-'+arm+'.json'); source=source_for(j)
        max_tokens=8192 if arm=='recovery' else 2048
        reserve=((len(msg.encode())+1024)*gemini.INPUT+(max_tokens+2048)*gemini.OUTPUT)/1000000
        signature=hashlib.sha256(json.dumps([msg,gemini.MODEL,max_tokens]).encode()).hexdigest()
        if path.exists():
            rec=load(path)
            if rec['signature']!=signature or rec['status']!='completed': raise SystemExit('Inspect receipt; no automatic retry: '+str(path))
        else:
            if submitted>=a.limit or (a.mode=='paid' and reserved+reserve>a.budget):
                print('Limit reached; partial receipts saved. No aggregate reported.'); return
            rec=dict(signature=signature,status='reserved',mode=a.mode,arm=arm,id=r['id'],reserve_usd=str(reserve))
            save(path,rec); submitted+=1; reserved+=reserve
            try:
                response=transport('interactions',{'model':gemini.MODEL,'input':msg,'store':False,'generation_config':{'max_output_tokens':max_tokens,'thinking_level':'low'}})
                rec['response']=response
                answer=extract(response,source.read_text()); rec['answer']=answer
                rec['usd']=gemini.estimate_usd(response.get('usage',{}))
                if arm=='recovery':
                    if a.mode=='mock': rec['recovery_status']='synthetic_not_verified'; ranking=[]
                    else:
                        evidence,proof=localize(r['case'],source,answer)
                        rec['evidence']=evidence; rec['proof']=proof
                        rec['recovery_status']=evidence['status']; ranking=rerank(evidence,.75,True)[0]
                elif arm=='gemini_self': ranking=answer['lines']
                else: ranking=rerank(dict(r,proposed=answer['lines']),.75,True)[0]
                rec['ranking']=ranking; rec['status']='completed'; save(path,rec)
            except Exception as exc:
                rec.update(status='failed',error=type(exc).__name__,detail=str(exc)[:500]); save(path,rec); raise SystemExit('Failed; inspect '+str(path))
            if a.mode=='paid' and (rec['usd'] is None or Decimal(rec['usd'])>reserve): raise SystemExit('Unknown/excess estimated cost; inspect '+str(path))
        correct=set(labels[r['case']]['lines']); ranking=rec['ranking']
        results.append(dict(id=r['id'],arm=arm,version=r['version'],ranking=ranking,hit_rank=next((i for i,n in enumerate(ranking,1) if n in correct),None) if r['version']=='buggy' else None))
        print(r['id'],arm,ranking)
    if not a.recover:
        for r in selected:
            if not any(x['id']==r['id'] for x in results): continue
            b=lookup[(r['case'],r['version'],r['repeat'],'python')]
            for arm,ranking in [('gemini_original',b['ranking']),('original_union',rerank(r,.75,True)[0])]:
                correct=set(labels[r['case']]['lines']); results.append(dict(id=r['id'],arm=arm,version=r['version'],ranking=ranking,hit_rank=next((i for i,n in enumerate(ranking,1) if n in correct),None) if r['version']=='buggy' else None))
    report={arm:metrics([r for r in results if r['arm']==arm]) for arm in sorted({r['arm'] for r in results})}
    name=hashlib.sha256(json.dumps([a.cases,a.repeat,a.version,a.recover]).encode()).hexdigest()[:12]
    save(folder/('report-'+name+'.json'),dict(mode=a.mode,synthetic=a.mode=='mock',skipped=skipped,metrics=report,rows=results))
    print(json.dumps(report,indent=2))

if __name__=='__main__': main()
