"""Aggregate trial and case-level detection without treating seeds as independent bugs."""
import argparse,json,statistics
from pathlib import Path

def summarize(records):
    for b in sorted({r['budget'] for r in records}):
        for m in sorted({r['method'] for r in records}):
            rs=[r for r in records if r['budget']==b and r['method']==m]; bug=[r for r in rs if r['version']=='buggy']; fixed=[r for r in rs if r['version']=='fixed']; cases={r['case'] for r in bug}
            rates=[statistics.mean(r['detected'] for r in bug if r['case']==c) for c in sorted(cases)]
            print(dict(budget=b,method=m,detected=sum(r['detected'] for r in bug),buggy_trials=len(bug),case_macro_rate=statistics.mean(rates) if rates else None,executions=sum(r['executions'] for r in bug),fixed_detections=sum(r['detected'] for r in fixed),fixed_trials=len(fixed),error_trials=sum(bool(r['errors']) for r in rs),fallback_trials=sum(r['fallback'] for r in rs),mean_online_seconds=statistics.mean(r['total_seconds'] for r in bug) if bug else None))

def main():
    p=argparse.ArgumentParser(); p.add_argument('report',type=Path); a=p.parse_args(); summarize(json.loads(a.report.read_text())['records'])
if __name__=='__main__': main()
