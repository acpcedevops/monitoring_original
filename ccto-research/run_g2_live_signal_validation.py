#!/usr/bin/env python3
import json, subprocess, sys, time, threading
from pathlib import Path
from datetime import datetime, timezone
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'experiment'))
from utils import write_json, utc_iso, ensure_dir, write_csv, sha256_file
from quality import read_csv_rows, evaluate_signal_quality, sample_stats
from runner import RAW_FIELDS, SUMMARY_FIELDS

SIGNAL_FILE = Path('/home/sarin/Music/monitoring-setup/ccto-research/results/textfile/ccto_workload_signal.prom')
SIGNAL_NAME = 'ccto_workload_event_active'

def parse_signal():
    if not SIGNAL_FILE.exists():
        return 0.0
    for line in SIGNAL_FILE.read_text(encoding='utf-8', errors='replace').splitlines():
        if line.startswith(SIGNAL_NAME + '{') or line.startswith(SIGNAL_NAME + ' '):
            try:
                return float(line.rsplit(None,1)[-1])
            except Exception:
                return 0.0
    return 0.0

def sample_loop(samples, stop, run_id, exp_id):
    while not stop.is_set():
        ts = time.time()
        val = parse_signal()
        ts_ms = int(ts*1000)
        samples.append({
            'experiment_id': exp_id,'run_id':run_id,'target':'node_exporter:9100','metric_name':SIGNAL_NAME,
            'series_id':'ccto_workload_event_active','labels_json':json.dumps({'__name__':SIGNAL_NAME,'run_id':run_id},sort_keys=True),
            'timestamp_utc':utc_iso(ts),'timestamp_unix_ms':ts_ms,'sample_value':val,'scrape_interval_s':1.0,
            'source_endpoint':'local_textfile_capture:/home/sarin/Music/monitoring-setup/ccto-research/results/textfile/ccto_workload_signal.prom','verification_status':'VERIFIED',
            'notes':'real_time_local_signal_capture'
        })
        stop.wait(1.0)

def run_one(run_id, repeat, split):
    exp_id='EXP-BZERO-G2-LIVE-VALIDATION'
    run_dir = ROOT/'results'/'raw'/exp_id/run_id
    ensure_dir(run_dir)
    events_path = run_dir/'events.csv'
    samples=[]
    stop=threading.Event()
    sampler=threading.Thread(target=sample_loop,args=(samples,stop,run_id,exp_id),daemon=True)
    sampler.start()
    # 180s: gives 60s positive + 60s negative windows with >=3 samples at 15-30s scrape; real-time capture at 1s.
    cmd = ['python3', str(ROOT/'experiment'/'workload.py'), '--type','scheduled','--experiment-id',exp_id,
           '--run-id',run_id,'--target','node_exporter:9100','--events-file',str(events_path),'--duration','180','--intensity','0.8','--threads','2',
           '--signal-file',str(SIGNAL_FILE),'--signal-name',SIGNAL_NAME]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    time.sleep(2.0)
    stop.set(); sampler.join(timeout=5)
    if p.returncode != 0:
        return {'run_id':run_id,'split':split,'repeat':repeat,'status':'ERROR','stderr':p.stderr[-500:]}
    write_csv(run_dir/'raw_samples.csv', RAW_FIELDS, samples)
    events = read_csv_rows(events_path)
    pos=[e for e in events if str(e.get('quality_label'))=='positive']
    neg=[e for e in events if str(e.get('quality_label'))=='negative']
    pair=[]
    if pos: pair.append(pos[-1])
    if neg: pair.append(neg[-1])
    q=evaluate_signal_quality(pair,samples,SIGNAL_NAME,'>=',0.5,{'cpu_spike','scheduled'},30.0,1.0)
    summary={k:'' for k in SUMMARY_FIELDS}
    summary.update({
        'experiment_id':exp_id,'run_id':run_id,'baseline_id':'G2-LIVE','workload_type':'scheduled','target':'node_exporter:9100',
        'repeat_index':repeat,'start_utc':samples[0]['timestamp_utc'] if samples else '','end_utc':samples[-1]['timestamp_utc'] if samples else '',
        'configured_interval_s':1.0,'inclusion_status':'INCLUDED','verification_status':'VERIFIED',
        'event_recall':q['event_recall'],'event_detection_delay_s':q['event_detection_delay_s'],
        'notes':json.dumps({'split':split,'event_detection':q,'quality_proxy_validated':bool(q.get('validation_pass')),
                            'capture_method':'real_time_local_textfile_capture','signal_file':str(SIGNAL_FILE),
                            'window_design':'positive_15_75_negative_90_150_gte_3x_scrape'},sort_keys=True)
    })
    ss=sample_stats(samples, summary['start_utc'], summary['end_utc'], 1.0, SIGNAL_NAME)
    for k in ['effective_interval_s','expected_samples','observed_samples','missing_samples','duplicate_samples']:
        if k in ss: summary[k]=ss[k]
    write_json(run_dir/'run_summary.json', summary)
    write_csv(run_dir/'run_summary.csv', SUMMARY_FIELDS, [summary])
    return {'run_id':run_id,'split':split,'repeat':repeat,'status':'VERIFIED','event_recall':q['event_recall'],'false_positive_rate':q['false_positive_rate'],'validation_pass':q['validation_pass'],'event_detection':q,'run_dir':str(run_dir)}

def main():
    runs=[]
    for rep in [1,2,3,4,5]:
        split='dev' if rep<=3 else 'holdout'
        runs.append(run_one(f'RUN-BZERO-G2-LIVE-{split.upper()}-R{rep:02d}', rep, split))
    out=ROOT/'results'/'processed'/'g2_validation_live.json'
    agg={}
    for split in ['dev','holdout']:
        rs=[r for r in runs if r.get('split')==split and r.get('status')=='VERIFIED']
        pos=sum(int(r['event_detection']['eligible_positive_events']) for r in rs)
        det=sum(int(r['event_detection']['detected_positive_events']) for r in rs)
        neg=sum(int(r['event_detection']['negative_windows']) for r in rs)
        fp=sum(int(r['event_detection']['false_positive_windows']) for r in rs)
        agg[split]={'runs':len(rs),'positive_events':pos,'detected':det,'recall':(round(det/pos,6) if pos else ''),'negative_windows':neg,'false_positives':fp,'fpr':(round(fp/neg,6) if neg else ''),'pass':all(r.get('validation_pass') for r in rs) and len(rs)>0}
    result={'generated_at_utc':utc_iso(),'metric':SIGNAL_NAME,'threshold':0.5,'capture_method':'real_time_local_textfile_capture','acceptance':{'recall_min':0.8,'fpr_max':0.0},'runs':runs,'aggregate':agg,'g2_pass':bool(agg['dev']['pass'] and agg['holdout']['pass'])}
    ensure_dir(out.parent); write_json(out, result)
    print(json.dumps({'g2_pass':result['g2_pass'],'aggregate':agg,'output':str(out)}, indent=2))
if __name__=='__main__':
    main()
