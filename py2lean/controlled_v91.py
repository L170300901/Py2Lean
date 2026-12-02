"""Offline controlled benchmark; no API path. Run from project root."""
import argparse,csv,json,sys,subprocess
from pathlib import Path
from statistics import mean
from .custom_case import load,parse,evaluate
from .custom_pipeline import observations
from .evaluation_baselines import METHODS,complexity
from .evaluation_v90 import metrics

def read(path): return json.loads(Path(path).read_text())
def write(path,obj): Path(path).write_text(json.dumps(obj,indent=2,ensure_ascii=False))
def prepare():
    inputs=read('evaluation/controlled_inputs.json'); labels=read('evaluation/controlled_ground_truth.json')
    by={r['case']:r for r in labels}
    if len(by)!=len(labels) or len({r['case'] for r in inputs})!=len(inputs) or set(by)!={r['case'] for r in inputs}: raise ValueError('Case mismatch')
    supported=[]; unsupported=[]
    for item in inputs:
        r=dict(item,**{k:by[item['case']][k] for k in ('buggy','fault_lines')}); source=(Path(r['case'])/'source.py').read_text()
        if r['level']!=by[r['case']]['level'] or bool(r['fault_lines'])!=r['buggy'] or any(not 1<=i<=len(source.splitlines()) for i in r['fault_lines']): raise ValueError('Invalid labels')
        if r['unsupported_reason']:
            unsupported.append(r); continue
        c=load(r['case']); actual=observations(c,source,r['function']); expected=[evaluate(parse(c.expected,c.names),dict(zip(c.names,row))) for row in c.rows]; model=[evaluate(parse(c.spec(r['mock_subject']).subject,c.names),dict(zip(c.names,row))) for row in c.rows]
        if actual!=model or (actual!=expected)!=r['buggy']: raise ValueError('Invalid fixture: '+r['case'])
        supported.append(r)
    return supported,unsupported

def aggregate(rows):
    out=[]
    for level in sorted({r['level'] for r in rows}):
        for method in METHODS:
            group=[r for r in rows if r['level']==level and r['method']==method]; valid=[r for r in group if r['status']!='unsupported']; fixed=[r for r in valid if not r['buggy']]; bugs=[r for r in group if r['buggy']]; m=metrics(valid)
            out.append(dict(level=level,method=method,planned=len(group),supported=len(valid),unsupported=len(group)-len(valid),errors=sum(r['status'] in ('error','generation_incomplete','translation_mismatch') for r in valid),top1_supported=m['top1'],top3_supported=m['top3'],mrr_supported=m['mrr'],top1_all=sum(r['hit_rank']==1 for r in bugs)/len(bugs) if bugs else None,fpr_supported=m['fpr'],fixed_alarm_count=sum(bool(r['ranking']) for r in fixed),mean_seconds=mean(r['seconds'] for r in valid) if valid else None,python_executions=sum(r['python_executions'] for r in valid),proof_attempts=sum(r['proof_attempts'] for r in valid)))
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--out',required=True); p.add_argument('--validate-only',action='store_true'); p.add_argument('--repeats',type=int,default=1); p.add_argument('--timeout',type=int,default=15); p.add_argument('--rounds',type=int,default=3); a=p.parse_args()
    if min(a.repeats,a.timeout,a.rounds)<1: p.error('positive limits required')
    supported,unsupported=prepare(); out=Path(a.out); out.mkdir(parents=True,exist_ok=False); write(out/'supported_manifest.json',supported); write(out/'unsupported.json',unsupported)
    print(f'Validated scalar fixtures: {len(supported)}; unsupported programs: {len(unsupported)}',flush=True)
    if a.validate_only: return
    subprocess.run([sys.executable,'-m','py2lean.evaluation_runner','--manifest',str(out/'supported_manifest.json'),'--out',str(out/'batch'),'--mode','mock','--repeats',str(a.repeats),'--timeout',str(a.timeout),'--rounds',str(a.rounds)],check=True)
    rows=read(out/'batch/results.json'); levels={r['case']:r['level'] for r in supported}
    for r in rows: r['level']=levels[r['case']]
    for r in unsupported:
        for repeat in range(1,a.repeats+1):
            for method in METHODS: rows.append(dict(case=r['case'],level=r['level'],buggy=r['buggy'],repeat=repeat,method=method,status='unsupported',reason=r['unsupported_reason'],ranking=[],hit_rank=0,seconds=None,python_executions=0,proof_attempts=0,**complexity((Path(r['case'])/'source.py').read_text())))
    if len(rows)!=(len(supported)+len(unsupported))*a.repeats*len(METHODS): raise RuntimeError('Incomplete batch')
    write(out/'results.json',rows); summary=aggregate(rows); write(out/'complexity.json',summary)
    with (out/'complexity.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(summary[0])); w.writeheader(); w.writerows(summary)
    print(json.dumps(summary,indent=2))
if __name__=='__main__': main()
