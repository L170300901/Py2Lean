"""Offline paper figures and tables; input is final result directory or ZIP."""
import argparse, json, zipfile, csv, statistics
from pathlib import Path
from collections import Counter
from decimal import Decimal
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap, BoundaryNorm

METHODS = ['gemini','execution','symbolic','proposed']
LABELS = ['Gemini','Execution','Symbolic','Proposed']
COLORS = ['#A7C7E7','#F2C9A5','#C6B6E3','#A4CDB5']
ERRORS = {'error','formal_error','generation_incomplete','translation_mismatch'}
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'pdf.fonttype':42,'svg.fonttype':'none','axes.labelsize':10,'figure.facecolor':'white'})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,default=Path('results/final-comparative/final-paid-r123-complete'))
    p.add_argument('--out',type=Path,default=Path('results/paper-analysis'))
    a=p.parse_args(); out=a.out; out.mkdir(parents=True,exist_ok=True)
    z=zipfile.ZipFile(a.input) if a.input.is_file() else None
    def read(n): return json.loads(z.read(n) if z else (a.input/n).read_text())
    rows=read('results.json'); proof=read('proof_contribution.json'); cost=read('cost.json')
    keys=[(r['dataset'],r['case'],r['version'],r['repeat'],r['method']) for r in rows]
    assert len(rows)==960 and len(set(keys))==960 and all(r['mode']=='paid' for r in rows), 'Expected complete unique paid r123 records'
    assert Counter((r['dataset'],r['method'],r['repeat'],r['buggy']) for r in rows)=={(d,m,k,b):20 for d in ['historical','controlled'] for m in METHODS for k in [1,2,3] for b in [True,False]}
    def select(d,m=None,repeat=None): return [r for r in rows if r['dataset']==d and (m is None or r['method']==m) and (repeat is None or r['repeat']==repeat)]
    def metrics(g):
        s=[r for r in g if r['status']!='unsupported']; b=[r for r in s if r['buggy']]; f=[r for r in s if not r['buggy'] and r['status'] not in ERRORS]; hits=lambda k:sum(0<r['hit_rank']<=k for r in b)
        div=lambda x,y:x/y if y else None
        return dict(jobs=len(g),supported=len(s),errors=sum(r['status'] in ERRORS for r in s),buggy_supported=len(b),top1_hits=hits(1),top1=div(hits(1),len(b)),top3=div(hits(3),len(b)),top5=div(hits(5),len(b)),mrr=div(sum(1/r['hit_rank'] for r in b if r['hit_rank']),len(b)),top1_all=div(hits(1),sum(r['buggy'] for r in g)),fixed_completed=len(f),false_alarms=sum(bool(r['ranking']) for r in f),fpr=div(sum(bool(r['ranking']) for r in f),len(f)))
    def table(name, records):
        fields=list(records[0]);
        with (out/(name+'.csv')).open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(records)
        def fmt(v):
            if v is None:return '--'
            if isinstance(v,float):return f'{v:.4f}'
            return str(v).replace('_',r'\_').replace('%',r'\%').replace('&',r'\&').replace('$',r'\$')
        lines=[r'\begin{tabular}{'+'l'+'r'*(len(fields)-1)+'}',r'\toprule',' & '.join(map(fmt,fields))+r' \\',r'\midrule']
        lines += [' & '.join(fmt(r[k]) for k in fields)+r' \\' for r in records];lines += [r'\bottomrule',r'\end{tabular}']
        (out/(name+'.tex')).write_text('\n'.join(lines)+'\n',encoding='utf-8')
    def save(fig,name):
        fig.tight_layout()
        for ext in ['png','pdf','svg']:fig.savefig(out/(name+'.'+ext),dpi=600 if ext=='png' else None,bbox_inches='tight')
        plt.close(fig)
    def bars(ax,values,groups,labels,colors,ylabel='Accuracy (%)'):
        x=np.arange(len(groups)); width=.8/len(labels)
        for i,(v,l,c) in enumerate(zip(values,labels,colors)):
            bb=ax.bar(x+(i-(len(labels)-1)/2)*width,v,width,label=l,color=c,edgecolor='#48515a',linewidth=.5)
            ax.bar_label(bb,labels=[f'{n:g}' for n in v],padding=2,fontsize=8)
        ax.set_xticks(x,groups);ax.set_ylim(0,116);ax.set_yticks(np.arange(0,101,20));ax.set_ylabel(ylabel);ax.legend(frameon=False,ncol=min(len(labels),4),loc='upper center',bbox_to_anchor=(.5,1.15));ax.grid(axis='y',alpha=.18);ax.set_axisbelow(True)
    H=[metrics(select('historical',m)) for m in METHODS]; C=[metrics(select('controlled',m)) for m in METHODS]
    for name,rr in [('historical',H),('controlled',C)]:table('table_'+name,[dict(method=l,**r) for l,r in zip(LABELS,rr)])
    fig,ax=plt.subplots(figsize=(7,3.4));bars(ax,[[100*r[k] for k in ['top1','top3','top5']] for r in H],['Top-1','Top-3','Top-5'],LABELS,COLORS);save(fig,'fig01_historical_accuracy')
    rep=[]
    for m,l in zip(METHODS,LABELS):
        v=[100*metrics(select('historical',m,k))['top1'] for k in [1,2,3]];rep.append(dict(method=l,repeat1=v[0],repeat2=v[1],repeat3=v[2],mean=statistics.mean(v),sample_sd=statistics.stdev(v)))
    table('table_repeats',rep)
    fig,ax=plt.subplots(figsize=(7,3.4));bars(ax,[[r['repeat1'],r['repeat2'],r['repeat3']] for r in rep],['Repeat 1','Repeat 2','Repeat 3'],LABELS,COLORS);save(fig,'fig02_repeat_accuracy')
    fig,ax=plt.subplots(figsize=(7,3.4));bars(ax,[[100*r['top1'],100*r['top1_all']] for r in C],['Supported cases','All cases'],LABELS,COLORS);save(fig,'fig03_controlled_accuracy')
    levels=[]
    for m,l in zip(METHODS,LABELS):
        for k in range(1,5):
            g=[r for r in select('controlled',m) if Path(r['case']).name.startswith(f'L{k}_')];assert len(g)==30
            levels.append(dict(method=l,level=f'L{k}',**metrics(g)))
    table('table_levels',levels)
    fig,ax=plt.subplots(figsize=(7,3.4));bars(ax,[[100*r['supported']/r['jobs'] for r in levels if r['method']==l] for l in LABELS],['L1 Scalar','L2 Conditional','L3 Array/loop','L4 Tensor'],LABELS,COLORS,'Support (%)');save(fig,'fig04_applicability')
    pr=[]
    for b in [False,True]:
        g=[r for r in select('controlled','proposed') if r['buggy']==b and r['status']!='unsupported'];pr.append(dict(model='Buggy' if b else 'Fixed',supported=len(g),proved=sum(r['proved'] is True for r in g),not_proved=sum(r['proved'] is False for r in g),unknown=sum(r['proved'] is None for r in g)))
    table('table_proof',pr)
    fig,ax=plt.subplots(figsize=(4.6,3.4));bb=ax.bar([r['model'] for r in pr],[100*r['proved']/r['supported'] for r in pr],color=[COLORS[3],COLORS[1]],edgecolor='#48515a',width=.55);ax.bar_label(bb,labels=[f"{r['proved']}/{r['supported']}" for r in pr],padding=4);ax.set_ylim(0,116);ax.set_ylabel('Correctness proof success (%)');ax.set_yticks(range(0,101,20));save(fig,'fig05_proof_success')
    h=[r for r in select('historical') if r['buggy']]; lookup={(r['case'],r['method'],r['repeat']):r['hit_rank'] for r in h};cases=sorted({r['case'] for r in h}); cols=[(m,k) for m in METHODS for k in [1,2,3]]; raw=np.array([[lookup[c,m,k] for m,k in cols] for c in cases]);cat=np.where(raw==0,4,np.minimum(raw,3)-1);fig,ax=plt.subplots(figsize=(8,7));ax.imshow(cat,aspect='auto',cmap=ListedColormap(['#A4CDB5','#F2C9A5','#C6B6E3','#DCE2E8','#D7A0A0']),norm=BoundaryNorm(np.arange(-.5,5.5),5));ax.set_xticks(range(12),[f'{l}\nR{k}' for l in LABELS for k in [1,2,3]],fontsize=8);ax.set_yticks(range(len(cases)),cases);ax.tick_params(length=0)
    for i in range(len(cases)):
        for j in range(12):ax.text(j,i,str(raw[i,j]) if raw[i,j] else '–',ha='center',va='center',fontsize=8)
    for x in [2.5,5.5,8.5]:ax.axvline(x,color='white',lw=2)
    save(fig,'fig06_rank_heatmap')
    changes=[]
    for c in cases:
        for k in [1,2,3]:
            g,p=lookup[c,'gemini',k],lookup[c,'proposed',k];changes.append(dict(case=c,repeat=k,gemini_rank=g,proposed_rank=p,top1_change=int(p==1)-int(g==1)))
    table('table_rank_changes',changes);cnt=Counter(r['top1_change'] for r in changes)
    fig,ax=plt.subplots(figsize=(5,3.4));bb=ax.bar(['Improved','Unchanged','Worsened'],[cnt[1],cnt[0],cnt[-1]],color=[COLORS[3],'#DCE2E8',COLORS[1]],edgecolor='#48515a');ax.bar_label(bb,padding=3);ax.set_ylim(0,65);ax.set_ylabel('Buggy program evaluations (n=60)');save(fig,'fig07_top1_transitions')
    pairs=proof['pairs'];table('table_ablation',[dict(dataset=d,paired=len(g),jointly_supported=sum(r['symbolic_status']!='unsupported' and r['proposed_status']!='unsupported' for r in g),ranking_changed=sum(r['changed'] for r in g)) for d in ['historical','controlled'] for g in [[r for r in pairs if r['dataset']==d]]])
    names=z.namelist() if z else [str(p.relative_to(a.input)) for p in a.input.rglob('*.json')]; failed=[read(n) for n in names if n.startswith('failed_request_audit') and '/request-' in n and n.endswith('.json')];reserve=sum((Decimal(r['reserved_usd']) for r in failed),Decimal(0));table('table_cost',[dict(metric=k,value=v) for k,v in [('Successful API receipts',cost['api_calls']),('Archived failed attempts',len(failed)),('Known estimated USD',cost['known_estimated_usd']),('Active reserved USD',cost['reserved_usd']),('Archived reserved USD',str(reserve)),('Total reserved USD',str(reserve+Decimal(cost['reserved_usd'])))]])
    (out/'NOTES.txt').write_text('Historical: 20 buggy and 20 fixed programs, three repeats. Repeats are not independent bugs. FPR excludes incomplete fixed evaluations; supported accuracy includes supported errors as misses. Controlled: unsupported cases count as misses only in all-case accuracy. Proof concerns scalar models, not original Python correctness. Historical Symbolic shares Lean candidate evaluation; no standalone runtime comparison. Archived failed API costs unknown. Figure 7 shows Top-1 transitions, not all rank changes. LaTeX tables require booktabs.\n')
    if z:z.close()
    print(f'Validated {len(rows)} rows. Saved {len(list(out.iterdir()))} files to {out}')

if __name__=='__main__':main()
