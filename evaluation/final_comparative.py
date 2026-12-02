"""Frozen comparative runner. Trusted local fixtures only. No network unless --mode paid --paid."""
import argparse, csv, hashlib, json, time, copy
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from . import gemini, formal_localization_v62 as historical
from .formal_localization_v6 import ROOT, BASE, grid, INTERFACES, load_expression
from .localize import prompt, parse_answer
from .custom_case import load, typed, parse
from .custom_agent import generation_prompt, model_answer
from .gemini_response_parser import extract_text
from .symbolic_constraints import search
from .evidence_ranking import ALPHA,BETA,GAMMA,DELTA,formal_scores,rank
from . import final_evaluation_v92 as controlled
from .evaluation_baselines import run, METHODS

def digest(x): return hashlib.sha256(x).hexdigest()
def read(p): return json.loads(p.read_text())
def save(p,x):
    t=p.with_suffix(p.suffix+'.tmp'); t.write_text(json.dumps(x,indent=2,ensure_ascii=False)); t.replace(p)
def compatible(job,receipt,source,message,plan,tokens):
    return (receipt.get('id')==job['id'] and receipt.get('status')=='completed' and receipt.get('model')==gemini.MODEL==plan['model'] and plan['max_output_tokens']==tokens and plan['thinking_level']=='low' and digest(source.encode())==job['source_sha256'] and digest(message.encode())==job['prompt_sha256'] and receipt.get('prompt')==message)

class Ledger:
    def __init__(self,out,args): self.out=out; self.args=args
    def records(self): return [read(p) for p in sorted(self.out.glob('request-*.json'))]
    def request(self,key,message):
        p=self.out/('request-'+digest(key.encode())+'.json'); a=self.args
        if p.exists():
            r=read(p)
            if r['prompt']!=message or r['status']!='received': raise RuntimeError('existing unresolved receipt; no automatic retry')
            return extract_text(r['response'])
        rs=self.records(); reserve=((len(message.encode())+1024)*gemini.INPUT+(a.max_tokens+2048)*gemini.OUTPUT)/Decimal(1000000)
        if any(r['status']!='received' or r.get('cost_usd') is None or Decimal(r['cost_usd'])>Decimal(r['reserved_usd']) for r in rs): raise RuntimeError('unknown_cost_stop')
        if len(rs)>=a.max_calls or sum((Decimal(r['reserved_usd']) for r in rs),Decimal(0))+reserve>a.budget: raise RuntimeError('budget_guard')
        r=dict(key=key,prompt=message,status='reserved',reserved_usd=str(reserve)); save(p,r)
        try:
            response=gemini.google('interactions',dict(model=gemini.MODEL,input=message,store=False,generation_config=dict(max_output_tokens=a.max_tokens,thinking_level='low')))
            r.update(response=response,status='received',cost_usd=gemini.estimate_usd(response.get('usage'))); save(p,r)
        except Exception:
            r.update(status='request_error'); save(p,r); raise RuntimeError('request_failed_unknown_cost') from None
        return extract_text(response)

def symbolic_rank(record,case,expected):
    # Shared V6.2 Lean evaluation/mutation matching, but no proof gate in this arm.
    # Do not use proof_status to select candidates. Solver is finite-domain only.
    if record['original_violations']==0: return [],0,[]
    if record.get('formal_error'): raise ValueError(record['formal_error'])
    trials=copy.deepcopy(record['trials']); models=copy.deepcopy(record['lean_trials']); calls=0
    for t in models:
        t['proof_status']='unresolved'
        if not t.get('matched_python_candidates'): continue
        if not any(trials[i]['python_clears'] for i in t['matched_python_candidates']): continue
        _,info=search(INTERFACES[case].parameters,t['expr'],expected,list(grid(case))); calls+=1
        if info['solver_status']=='unsat': t['proof_status']='proved' # internal scoring flag, not a Lean proof
    g={int(l):ALPHA/i for i,l in enumerate(record['rankings']['gemini'],1)}
    cov={int(l):v for l,v in record['coverage'].items()}; exc={int(l):BETA*v for l,v in record['exception'].items() if v>0}
    d={t['line']:GAMMA for t in trials if t['python_clears']}; _,adj,groups=formal_scores(trials,models)
    return rank(g,cov,exc,d,{l:DELTA*v for l,v in adj.items()}),calls,groups

def blank(method,status='generation_incomplete'):
    return dict(method=method,status=status,seconds=0,ranking=[],python_executions=0,solver_calls=0,proof_attempts=0,consistent=None,proved=None,trials=[])

def historical_job(j,plan,scores,rules,a,ledger,folder):
    source=(ROOT/j['source']).read_text(); case=j['case']; pj=next(x for x in plan['jobs'] if x['case']==case and x['version']==j['version'] and x['repeat']==j['repeat'] and x['method']=='python')
    if digest(source.encode())!=j['source_sha256']: raise ValueError('source changed')
    answers={}; audit={}
    for job in (pj,j):
        m=job['method']; msg=prompt(case,source,m); p=BASE/'calls'/f"{job['id']}.json"; receipt=read(p) if p.exists() else {}
        ok=compatible(job,receipt,source,msg,plan,a.max_tokens); audit[m]='compatible' if ok else 'missing_or_incompatible'
        try:
            if a.mode=='paid': raw=ledger.request(job['id'],msg); answers[m]=parse_answer(raw,source); audit[m]='fresh_or_resumed_receipt'
            elif ok: answers[m]=parse_answer(receipt['answer'],source)
            elif a.mode=='mock':
                if m=='python': answers[m]={'lines':scores[job['id']]['ranking']}; audit[m]='derived_ranking_fixture'
                else: answers[m]={'expr':load_expression(job,ROOT/j['source'],scores)[0]}; audit[m]='derived_model_fixture'
        except Exception as e:
            if a.mode=='paid' and str(e) in ('budget_guard','unknown_cost_stop','request_failed_unknown_cost','existing unresolved receipt; no automatic retry'): raise
            audit[m]+=':'+type(e).__name__
    lines=answers.get('python',{}).get('lines'); expr=answers.get('lean',{}).get('expr'); rows={m:blank(m) for m in METHODS}
    if lines is None: return list(rows.values()),audit
    rows['gemini'].update(ranking=lines,status='ranked' if lines else 'no_alarm')
    if expr is not None:
        try:
            if typed(parse(expr,INTERFACES[case].parameters.split()))!='rat': expr=None
        except ValueError: expr=None
    local=dict(scores); local[pj['id']]={'ranking':lines}; local[j['id']]={'ranking':[]}
    def loader(*_):
        if expr is None: raise ValueError('missing model')
        return expr,{'model_origin':audit['lean']}
    start=time.monotonic()
    with patch.object(historical.v6,'load_expression',loader):
        r=historical.run(j,local,rules,folder,SimpleNamespace(max_candidates=12,max_lean=20,selection='round_robin'))
    elapsed=time.monotonic()-start
    rows['execution'].update(ranking=r['rankings']['python_diagnostic'],status='violation_observed' if r['original_violations'] else 'no_observed_violation',python_executions=r['original_python_executions']+r['candidate_python_executions'],seconds=r.get('python_stage_seconds'),trials=r['trials'])
    rows['proposed'].update(ranking=r['rankings']['formal_ambiguity'],status='generation_incomplete' if expr is None else 'formal_error' if r.get('formal_error') else r['status'],seconds=elapsed,python_executions=rows['execution']['python_executions'],trials=r['trials'],formal_record=r,proof_attempts=None,proved=None)
    if expr is not None:
        try:
            start=time.monotonic(); ranking,calls,groups=symbolic_rank(r,case,rules[case]['expected']); rows['symbolic'].update(ranking=ranking,status=r['status'],solver_calls=calls,seconds=time.monotonic()-start,shared_lean_evaluation=True,groups=groups)
        except Exception as e: rows['symbolic'].update(status='error',error=str(e))
    return list(rows.values()),audit

def controlled_job(item,a,ledger,folder):
    root=Path(item['case']); source=(root/'source.py').read_text(); general=bool(item['unsupported_reason']); c=None if general else load(root)
    msg='Return JSON {"lines": []} with up to five distinct suspicious original source line numbers; empty if correct. '+json.dumps(controlled.public_input(root,item['function']),ensure_ascii=False)
    lines=None; expr=None; errors={}
    try: lines=item['mock_lines'] if a.mode=='mock' else parse_answer(ledger.request(item['case']+f'-{a.current_repeat}-rank',msg),source)['lines'] if a.mode=='paid' else None
    except Exception as e:
        if isinstance(e,RuntimeError): raise
        errors['ranking']=str(e)
    if not general:
        try: expr=item['mock_subject'] if a.mode=='mock' else model_answer(ledger.request(item['case']+f'-{a.current_repeat}-model',generation_prompt(c,item['function'])),c) if a.mode=='paid' else None
        except Exception as e:
            if isinstance(e,RuntimeError): raise
            errors['model']=str(e)
    rows=[]
    for m in METHODS:
        start=time.monotonic(); r=blank(m)
        if general and m in ('symbolic','proposed'): r['status']='unsupported'
        elif lines is None or (m in ('symbolic','proposed') and expr is None): pass
        elif m=='gemini': r.update(ranking=lines,status='ranked' if lines else 'no_alarm')
        elif general:
            fixtures,tensor=controlled.general_fixture(root); r.update(controlled.general_execution(root,source,item['function'],lines,fixtures,tensor,a.max_executions,a.max_mutations))
        else: r.update(run(c,item['function'],m,lines,expr,folder/m,a.max_mutations,a.max_executions,a.rounds,a.timeout))
        r['seconds']=time.monotonic()-start; rows.append(r)
    return rows,errors

def report(out,records,ledger,figures):
    rows=[r for rec in records for r in rec['rows']]; save(out/'results.json',rows); summary=[]; pairs=[]
    for dataset in sorted({r['dataset'] for r in rows}):
        for m in METHODS:
            g=[r for r in rows if r['dataset']==dataset and r['method']==m]; s=[r for r in g if r['status']!='unsupported']; b=[r for r in s if r['buggy']]; f=[r for r in s if not r['buggy']]; rate=lambda n,d:n/d if d else None
            summary.append(dict(dataset=dataset,method=m,recorded=len(g),supported=len(s),unsupported=len(g)-len(s),errors=sum(r['status'] in ('error','formal_error','generation_incomplete','translation_mismatch') for r in s),fixed_completed=sum(r['status'] not in ('error','formal_error','generation_incomplete','translation_mismatch') for r in f),top1=rate(sum(r['hit_rank']==1 for r in b),len(b)),top3=rate(sum(0<r['hit_rank']<=3 for r in b),len(b)),top5=rate(sum(0<r['hit_rank']<=5 for r in b),len(b)),mrr=rate(sum(1/r['hit_rank'] for r in b if r['hit_rank']),len(b)),fpr=rate(sum(bool(r['ranking']) for r in f),len(f)),top1_all=rate(sum(r['hit_rank']==1 for r in b),sum(r['buggy'] for r in g))))
    for rec in records:
        s,p=[next(r for r in rec['rows'] if r['method']==m) for m in ('symbolic','proposed')]; pairs.append(dict(dataset=p['dataset'],case=p['case'],repeat=p['repeat'],version=p['version'],symbolic_status=s['status'],proposed_status=p['status'],symbolic_rank=s['ranking'],proposed_rank=p['ranking'],changed=s['ranking']!=p['ranking'],proved=p.get('proved')))
    for name,data in [('summary',summary),('localization',rows),('paired',pairs)]:
        if data:
            with (out/(name+'.csv')).open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=sorted(set().union(*(r.keys() for r in data)))); w.writeheader(); w.writerows(data)
    save(out/'summary.json',summary); save(out/'proof_contribution.json',dict(pairs=pairs,controlled_fixed_proved=sum(r['dataset']=='controlled' and r['method']=='proposed' and not r['buggy'] and r['proved'] is True for r in rows),historical_note='V6.2 proves mutation models only; original fixed model proof not run here. Historical Symbolic shares Lean evaluation, not proof.'));  save(out/'cache_audit.json',[dict(key=r['key'],audit=r['audit']) for r in records]); save(out/'cost.json',dict(controlled.cost_report(rows,ledger.records()),note='Historical Proposed time includes shared candidate execution; Symbolic time is incremental solver time, not standalone. Mock generation excluded; reservation is estimated, not a hard billing cap.'))
    if figures and summary:
        import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
        for ds in sorted({r['dataset'] for r in summary}):
            g=[r for r in summary if r['dataset']==ds]; fig,ax=plt.subplots(); ax.bar([r['method'] for r in g if r['top1'] is not None],[r['top1'] for r in g if r['top1'] is not None]); ax.set_ylim(0,1); ax.set_ylabel('Top-1 (supported)'); ax.set_title(ds+' / '+rows[0]['mode']+' — see errors'); fig.tight_layout(); fig.savefig(out/(ds+'_top1.png'),dpi=160); plt.close(fig)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--out',type=Path,required=True); p.add_argument('--dataset',choices=['historical','controlled','both'],default='both'); p.add_argument('--mode',choices=['mock','cached','paid'],default='mock'); p.add_argument('--paid',action='store_true'); p.add_argument('--resume',action='store_true'); p.add_argument('--cases',nargs='+'); p.add_argument('--repeats',type=int,default=1); p.add_argument('--max-calls',type=int,default=4); p.add_argument('--budget',type=Decimal,default=Decimal('.4')); p.add_argument('--max-tokens',type=int,default=2048); p.add_argument('--max-executions',type=int,default=10000); p.add_argument('--max-mutations',type=int,default=12); p.add_argument('--rounds',type=int,default=3); p.add_argument('--timeout',type=int,default=15); p.add_argument('--no-figures',action='store_true'); a=p.parse_args()
    if (a.mode=='paid')!=a.paid or not 1<=a.repeats<=3 or min(a.max_calls,a.max_tokens,a.max_executions,a.max_mutations,a.rounds,a.timeout)<1 or not a.budget.is_finite() or a.budget<=0: p.error('Invalid limits or paid opt-in')
    if a.mode=='cached' and a.dataset!='historical': p.error('Cached mode is historical only')
    plan=read(BASE/'plan.json'); scores={r['id']:r for r in read(BASE/'scores.json')}; rules=read(ROOT/'localization/public_rules.json'); labels=read(ROOT/'localization/line_labels.json'); items=controlled.read('evaluation/controlled_inputs.json'); truth={r['case']:r for r in controlled.read('evaluation/controlled_ground_truth.json')}
    for path,h in plan['frozen'].items():
        if digest((ROOT/path).read_bytes())!=h: raise ValueError('Frozen input changed: '+path)
    jobs=[]
    if a.dataset!='controlled': jobs.extend(('historical',j,j['id']) for j in plan['jobs'] if j['method']=='lean' and j['repeat']<=a.repeats and (not a.cases or j['case'] in a.cases))
    if a.dataset!='historical': jobs.extend(('controlled',i,i['case']+f'-r{r}') for i in items if not a.cases or Path(i['case']).name in a.cases for r in range(1,a.repeats+1))
    if not jobs: p.error('No selected jobs')
    config={k:str(v) for k,v in vars(a).items() if k not in ('out','resume','no_figures')}; config['inputs']=digest(json.dumps([plan,scores,rules,labels,items,truth],sort_keys=True).encode()); config['controlled_fingerprints']={i['case']:controlled.fingerprint(Path(i['case'])) for i in items}; config['model']=gemini.MODEL; config['runner_sha256']=digest(Path(__file__).read_bytes()); config['historical_sources']={j['source']:digest((ROOT/j['source']).read_bytes()) for j in plan['jobs']}; config['frozen_algorithm']={n:digest((ROOT/n).read_bytes()) for n in ('formal_localization_v62.py','evidence_ranking.py','evaluation_baselines.py','final_evaluation_v92.py','formal_localization_v61.py','candidate_selection.py')}
    a.out.mkdir(parents=True,exist_ok=a.resume); cp=a.out/'config.json'
    if a.resume:
        if read(cp)!=config: raise ValueError('Resume configuration changed')
    else: save(cp,config)
    ledger=Ledger(a.out,a); records=[]
    for ds,item,key in jobs:
        f=a.out/('job-'+digest(key.encode())); f.mkdir(exist_ok=True); done=f/'done.json'
        if done.exists(): records.append(read(done)); continue
        work=f/('attempt-'+str(time.time_ns())); work.mkdir()
        try:
            if ds=='historical': rr,audit=historical_job(item,plan,scores,rules,a,ledger,work); case=item['case']; version=item['version']; repeat=item['repeat']; lines=labels[case]['lines'] if version=='buggy' else []
            else:
                case=item['case']; repeat=int(key.rsplit('-r',1)[1]); a.current_repeat=repeat; rr,audit=controlled_job(item,a,ledger,work); lines=truth[case]['fault_lines']; version='buggy' if truth[case]['buggy'] else 'fixed'
        except RuntimeError as e:
            print('Stopped:',str(e)); break
        for r in rr: r.update(dataset=ds,case=case,version=version,repeat=repeat,mode=a.mode,buggy=version=='buggy',hit_rank=next((i for i,x in enumerate(r['ranking'],1) if x in lines),0))
        rec=dict(key=key,rows=rr,audit=audit); save(done,rec); records.append(rec)
    report(a.out,records,ledger,not a.no_figures); save(a.out/'progress.json',dict(planned=len(jobs),completed=len(records),api_calls=len(ledger.records()))); print('Completed',len(records),'/',len(jobs))
if __name__=='__main__': main()
