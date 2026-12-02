"""Offline final evaluation preparation. Execute only reviewed, trusted local code."""
import argparse, ast, copy, csv, hashlib, itertools, json, re, time
from pathlib import Path
from statistics import mean
from decimal import Decimal
from .evaluation_baselines import METHODS, complexity, run, rank
from .custom_case import load, parse, evaluate
from .custom_pipeline import observations
from .evaluation_v90 import metrics


def read(p): return json.loads(Path(p).read_text())
def write(p,x): Path(p).write_text(json.dumps(x,indent=2,ensure_ascii=False))
def fingerprint(root):
    return hashlib.sha256(json.dumps({n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in ('source.py','adapter.py','assumptions.json','requirements.json')},sort_keys=True).encode()).hexdigest()

def public_input(root,function):
    return dict(function=function,source=(root/'source.py').read_text(),assumptions=read(root/'assumptions.json'),requirements=read(root/'requirements.json'))

def general_fixture(root):
    a=read(root/'assumptions.json'); req=read(root/'requirements.json')['expected']; names=a['parameters']
    if len(names)!=1 or a.get('precondition','True')!='True': raise ValueError('Unsupported general fixture schema')
    domain=a['domain'][names[0]]
    if not domain or len(domain)>10000: raise ValueError('Invalid domain')
    m=re.fullmatch(r'weighted sum of all elements with multiplier (\d+)',req)
    if m:
        k=int(m[1]); return [(v,sum(v)*k) for v in domain],False
    m=re.fullmatch(r'row-wise tensor sum plus (\d+)',req)
    if m:
        k=int(m[1]); return [(v,[sum(row)+k for row in v]) for v in domain],True
    raise ValueError('Unsupported oracle; supply reviewed fixture')

def observe_general(root,source,function,fixtures,tensor):
    ns={}; adapter={}; exec(compile(source,str(root/'source.py'),'exec'),ns); exec(compile((root/'adapter.py').read_text(),str(root/'adapter.py'),'exec'),adapter)
    result=[]
    for value,expected in fixtures:
        value=copy.deepcopy(value)
        if tensor:
            import torch
            value=torch.tensor(value,dtype=torch.int64)
        actual=adapter['observe'](ns[function],[value])
        if tensor:
            actual=actual.detach().cpu().tolist()
        result.append(actual==expected)
    return result

def general_candidates(source):
    # Baseline-only operators, fixed before evaluation; no ground truth access.
    for node in ast.walk(ast.parse(source)):
        replacement=None
        if isinstance(node,ast.BinOp) and isinstance(node.op,ast.Sub) and isinstance(node.right,ast.Constant) and node.right.value==1:
            replacement=ast.unparse(node.left)
        elif isinstance(node,ast.keyword) and node.arg=='dim' and isinstance(node.value,ast.Constant) and type(node.value.value)==int and node.value.value in (0,1):
            replacement='dim='+str(1-node.value.value)
        if replacement is not None and node.lineno==node.end_lineno:
            lines=source.encode().splitlines(keepends=True); i=node.lineno-1; lines[i]=lines[i][:node.col_offset]+replacement.encode()+lines[i][node.end_col_offset:]; yield node.lineno,b''.join(lines).decode()

def general_execution(root,source,function,lines,fixtures,tensor,max_executions,max_mutations):
    r=dict(ranking=[],status='unresolved',python_executions=0,trials=[])
    def observe(s):
        if r['python_executions']+len(fixtures)>max_executions: raise RuntimeError('execution_budget')
        r['python_executions']+=len(fixtures); return observe_general(root,s,function,fixtures,tensor)
    try:
        if all(observe(source)): r['status']='no_observed_violation'; return r
        supported=[]
        for line,changed in itertools.islice(general_candidates(source),max_mutations):
            try: ok=all(observe(changed)); error=None
            except RuntimeError as e:
                if str(e)=='execution_budget': raise
                ok=False; error=str(e)
            except Exception as e: ok=False; error=str(e)
            r['trials'].append(dict(line=line,clears=ok,supported=ok,error=error))
            if ok: supported.append(line)
        r.update(status='violation_observed',ranking=rank(lines,supported))
    except Exception as e: r.update(status='error',error=str(e))
    return r

def validate(item,label):
    root=Path(item['case']); source=(root/'source.py').read_text(); truth=label['fault_lines']; buggy=label['buggy']
    if type(buggy)!=bool or bool(truth)!=buggy or any(type(i)!=int or not 1<=i<=len(source.splitlines()) for i in truth) or item['level']!=label['level']: raise ValueError('Invalid labels')
    if item['unsupported_reason']:
        fixtures,tensor=general_fixture(root); actual=observe_general(root,source,item['function'],fixtures,tensor); bad=not all(actual); n=len(fixtures)
    else:
        c=load(root); actual=observations(c,source,item['function']); expected=[evaluate(parse(c.expected,c.names),dict(zip(c.names,row))) for row in c.rows]; bad=actual!=expected; n=len(c.rows)
        model=[evaluate(parse(c.spec(item['mock_subject']).subject,c.names),dict(zip(c.names,row))) for row in c.rows]
        if model!=actual: raise ValueError('Mock model mismatch')
    if bad!=buggy: raise ValueError('Oracle/label mismatch')
    return dict(case=item['case'],fingerprint=fingerprint(root),rows=n,violation=bad,status='validated')

def reports(rows):
    groups=[]
    for level in [None]+sorted({r['level'] for r in rows}):
        for method in METHODS:
            g=[r for r in rows if r['method']==method and (level is None or r['level']==level)]; s=[r for r in g if r['status']!='unsupported']; fixed=[r for r in s if not r['buggy']]; bugs=[r for r in g if r['buggy']]
            groups.append(dict(level=level,method=method,planned=len(g),supported=len(s),unsupported=len(g)-len(s),errors=sum(r['status'] in ('error','generation_incomplete','translation_mismatch') for r in s),**metrics(s),top1_all=mean([r['hit_rank']==1 for r in bugs]) if bugs else None,fixed_completed=sum(r['status'] not in ('error','generation_incomplete','translation_mismatch') for r in fixed),seconds=sum(r['seconds'] or 0 for r in s),python_executions=sum(r['python_executions'] for r in s),solver_calls=sum(r['solver_calls'] for r in s),proof_attempts=sum(r['proof_attempts'] for r in s)))
    p=[r for r in rows if r['method']=='proposed' and r['status']!='unsupported']; sym={(r['case'],r['repeat']):r for r in rows if r['method']=='symbolic' and r['status']!='unsupported'}; pairs=[(r,sym[(r['case'],r['repeat'])]) for r in p if (r['case'],r['repeat']) in sym]; fixed=[r for r in p if not r['buggy']]; buggy=[r for r in p if r['buggy']]
    proof=dict(fixed_proved=sum(r['proved'] is True for r in fixed),fixed_total=len(fixed),buggy_proved=sum(r['proved'] is True for r in buggy),buggy_total=len(buggy),paired=len(pairs),ranking_changes=sum(a['ranking']!=b['ranking'] for a,b in pairs),top1_improved=sum(a['hit_rank']==1 and b['hit_rank']!=1 for a,b in pairs),top1_worsened=sum(b['hit_rank']==1 and a['hit_rank']!=1 for a,b in pairs),mutation_support_changes=[dict(case=a['case'],repeat=a['repeat'],symbolic=b['trials'],proposed=a['trials']) for a,b in pairs if a['trials']!=b['trials']])
    return groups,proof

def cost_report(rows,receipts=()):
    known=Decimal(0); reserved=Decimal(0); unknown=0
    for r in receipts:
        reserved+=Decimal(r.get('reserved_usd','0')); c=r.get('cost_usd')
        if c is None: unknown+=1
        else: known+=Decimal(c)
    return dict(api_calls=len(receipts),known_estimated_usd=str(known),reserved_usd=str(reserved),unknown_cost_calls=unknown,method_seconds={m:sum(r['seconds'] or 0 for r in rows if r['method']==m) for m in METHODS},shared_generation_seconds=None,note='Mock generation excluded; receipts counted once, not per method. Validation time excluded.')

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--out',required=True); p.add_argument('--validate-only',action='store_true'); p.add_argument('--repeats',type=int,default=1); p.add_argument('--rounds',type=int,default=3); p.add_argument('--timeout',type=int,default=15); p.add_argument('--max-executions',type=int,default=10000); p.add_argument('--max-mutations',type=int,default=12); a=p.parse_args()
    if min(a.repeats,a.rounds,a.timeout,a.max_executions,a.max_mutations)<1: p.error('Positive limits required')
    items=read('evaluation/controlled_inputs.json'); labels=read('evaluation/controlled_ground_truth.json'); by={r['case']:r for r in labels}
    if len(by)!=len(labels) or len({i['case'] for i in items})!=len(items) or set(by)!={i['case'] for i in items}: raise ValueError('Manifest mismatch')
    out=Path(a.out); out.mkdir(parents=True,exist_ok=False); checks=[validate(i,by[i['case']]) for i in items]; write(out/'validation.json',checks); print('Validated:',len(checks),flush=True)
    if a.validate_only: return
    rows=[]
    for index,item in enumerate(items):
        root=Path(item['case']); source=(root/'source.py').read_text(); label=by[item['case']]; lines=item['mock_lines']; general=bool(item['unsupported_reason'])
        if fingerprint(root)!=checks[index]['fingerprint']: raise ValueError('Fixture changed')
        if len(set(lines))!=len(lines) or len(lines)>5 or any(type(i)!=int or not 1<=i<=len(source.splitlines()) for i in lines): raise ValueError('Invalid mock ranking')
        for repeat in range(1,a.repeats+1):
            for method in METHODS:
                start=time.monotonic(); r=dict(ranking=[],status='unsupported',python_executions=0,solver_calls=0,proof_attempts=0,consistent=None,proved=None,trials=[])
                if method=='gemini': r.update(ranking=lines,status='ranked' if lines else 'no_alarm')
                elif general and method=='execution':
                    fixtures,tensor=general_fixture(root); r.update(general_execution(root,source,item['function'],lines,fixtures,tensor,a.max_executions,a.max_mutations))
                elif general: r['reason']=item['unsupported_reason']
                else: r.update(run(load(root),item['function'],method,lines,item['mock_subject'],out/f'case-{index}-r{repeat}-{method}',a.max_mutations,a.max_executions,a.rounds,a.timeout))
                r.update(case=item['case'],level=item['level'],method=method,repeat=repeat,mode='mock',buggy=label['buggy'],fingerprint=checks[index]['fingerprint'],hit_rank=next((j for j,x in enumerate(r['ranking'],1) if x in label['fault_lines']),0),seconds=None if r['status']=='unsupported' else time.monotonic()-start,**complexity(source)); rows.append(r); write(out/'results.json',rows)
    summary,proof=reports(rows); write(out/'summary.json',summary); write(out/'proof_contribution.json',proof); write(out/'cost.json',cost_report(rows)); write(out/'budget.json',dict(planned_jobs=len(items)*a.repeats*4,recorded_jobs=len(rows),api_calls=0));
    with (out/'summary.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(summary[0])); w.writeheader(); w.writerows(summary)
    print(json.dumps(proof,indent=2)); print('Recorded jobs:',len(rows))
if __name__=='__main__': main()
