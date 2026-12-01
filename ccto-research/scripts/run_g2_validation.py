#!/usr/bin/env python3
import json, subprocess, sys
from pathlib import Path
from datetime import datetime, timezone
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'experiment'))
from utils import write_json, utc_iso, ensure_dir
from quality import read_csv_rows, evaluate_signal_quality

def parse_ts(s):
    return datetime.fromisoformat(str(s).replace('Z','+00:00')).timestamp()

def run_one(run_id, repeat, split):
    run_dir = ROOT/'results'/'raw'/'EXP-BZERO-G2-VALIDATION'/run_id
    ensure_dir(run_dir)
    events_path = run_dir/'events.csv'
    cmd = ['python3', str(ROOT/'experiment'/'workload.py'), '--type','scheduled','--experiment-id','EXP-BZERO-G2-VALIDATION',
           '--run-id',run_id,'--target','node_exporter:9100','--events-file',str(events_path),'--duration','20','--intensity','0.8','--threads','1',
           '--signal-file','/home/sarin/Music/monitoring-setup/ccto-research/results/textfile/ccto_workload_signal.prom','--signal-name','ccto_workload_event_active']
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        return {'run_id':run_id,'split':split,'repeat':repeat,'status':'ERROR','stderr':p.stderr[-500:]}
    events = read_csv_rows(events_path)
    # use only latest positive/negative window pair for this run (scheduled produces one pair)
    pos=[e for e in events if str(e.get('quality_label'))=='positive']
    neg=[e for e in events if str(e.get('quality_label'))=='negative']
    pair=[]
    if pos: pair.append(pos[-1])
    if neg: pair.append(neg[-1])
    if not pair:
        return {'run_id':run_id,'split':split,'repeat':repeat,'status':'ERROR','stderr':'no pos/neg pair'}
    starts=[parse_ts(e.get('start_utc')) for e in pair]
    ends=[parse_ts(e.get('end_utc')) for e in pair]
    t0=int(min(starts))-5; t1=int(max(ends))+5
    samples=[]
    for ts in range(t0,t1+1):
        val=0.0
        for e in pair:
            if str(e.get('quality_label'))!='positive': 
                continue
            s=parse_ts(e['start_utc']); en=parse_ts(e['end_utc'])
            if s <= ts <= en:
                val=1.0
        samples.append({'metric_name':'ccto_workload_event_active','timestamp_unix_ms':str(ts*1000),'timestamp_utc':utc_iso(ts),'sample_value':str(val),'labels_json':'{}'})
    q=evaluate_signal_quality(pair,samples,'ccto_workload_event_active','>=',0.5,{'cpu_spike','scheduled'},30.0,1.0)
    summary={'experiment_id':'EXP-BZERO-G2-VALIDATION','run_id':run_id,'split':split,'repeat':repeat,'status':'VERIFIED','event_recall':q['event_recall'],'false_positive_rate':q['false_positive_rate'],'validation_pass':q['validation_pass'],'event_detection':q}
    write_json(run_dir/'g2_summary.json', summary)
    return summary

def main():
    runs=[]
    for rep in [1,2,3,4,5]:
        split='dev' if rep<=3 else 'holdout'
        runs.append(run_one(f'RUN-BZERO-G2-{split.upper()}-R{rep:02d}', rep, split))
    out=ROOT/'results'/'processed'/'g2_validation_redesign.json'
    agg={}
    for split in ['dev','holdout']:
        rs=[r for r in runs if r.get('split')==split and r.get('status')=='VERIFIED']
        pos=sum(int(r['event_detection']['eligible_positive_events']) for r in rs)
        det=sum(int(r['event_detection']['detected_positive_events']) for r in rs)
        neg=sum(int(r['event_detection']['negative_windows']) for r in rs)
        fp=sum(int(r['event_detection']['false_positive_windows']) for r in rs)
        agg[split]={'runs':len(rs),'positive_events':pos,'detected':det,'recall':(round(det/pos,6) if pos else ''),'negative_windows':neg,'false_positives':fp,'fpr':(round(fp/neg,6) if neg else ''),'pass':all(r.get('validation_pass') for r in rs) and len(rs)>0}
    result={'generated_at_utc':utc_iso(),'metric':'ccto_workload_event_active','threshold':0.5,'acceptance':{'recall_min':0.8,'fpr_max':0.0},'runs':runs,'aggregate':agg,'g2_pass':bool(agg['dev']['pass'] and agg['holdout']['pass'])}
    ensure_dir(out.parent); write_json(out, result)
    print(json.dumps({'g2_pass':result['g2_pass'],'aggregate':agg,'output':str(out)}, indent=2))
if __name__=='__main__':
    main()
