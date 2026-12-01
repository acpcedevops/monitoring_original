#!/usr/bin/env python3
import argparse, json, os, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def load_plan(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--plan', required=True)
    ap.add_argument('--start-order', type=int, default=1)
    ap.add_argument('--end-order', type=int, default=10**9)
    ap.add_argument('--sudo-password', default=os.environ.get('CCTO_SUDO_PASSWORD',''))
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    plan = load_plan(args.plan)
    runs=[r for r in plan['runs'] if args.start_order <= r.get('run_order',0) <= args.end_order]
    results=[]
    for r in runs:
        run_id=r['run_id']; exp_id=r['experiment_id']
        run_dir=ROOT/'results'/'raw'/exp_id/run_id
        summary=run_dir/'run_summary.json'
        if summary.exists():
            try:
                existing=json.loads(summary.read_text())
                if existing.get('inclusion_status')=='INCLUDED':
                    results.append({'run_id':run_id,'status':'SKIPPED'})
                    print(json.dumps(results[-1]), flush=True); continue
            except Exception: pass
        config_path=ROOT/r['config_path']
        config=json.loads(config_path.read_text(encoding='utf-8'))
        apply_cmd=None
        if config.get('collector_config'):
            candidate=(config_path.parent/config['collector_config']).resolve()
            apply_cmd=['python3',str(ROOT/'scripts'/'local_config_control.py'),'apply','--candidate',str(candidate),'--experiment-id',exp_id,'--run-id',run_id,'--decision-id','DEC-'+run_id,'--approval-id','APPROVED-BZERO-G3-20261130','--operator','sarin','--interval-s',str(config.get('configured_interval_s',15)),'--reason','BZERO_G3_PREREGISTERED']
        cmd=['python3',str(ROOT/'experiment'/'runner.py'),'--config',str(config_path),'--experiment-id',exp_id,'--run-id',run_id,'--repeat-index',str(r.get('repeat_index',1)),'--run-order',str(r.get('run_order',1)),'--results-root',str(ROOT/'results')]
        if args.dry_run:
            results.append({'run_id':run_id,'status':'DRY_RUN','apply_cmd':apply_cmd,'cmd':cmd}); print(json.dumps(results[-1]), flush=True); continue
        env=os.environ.copy()
        if args.sudo_password: env['CCTO_SUDO_PASSWORD']=args.sudo_password
        if apply_cmd:
            ap=subprocess.run(apply_cmd,cwd=str(ROOT),capture_output=True,text=True,env=env,timeout=900)
            if ap.returncode!=0:
                results.append({'run_id':run_id,'status':'FAILED','stage':'apply','returncode':ap.returncode,'stderr':(ap.stderr or ap.stdout)[-800:]}); print(json.dumps(results[-1]), flush=True); break
        p=subprocess.run(cmd,cwd=str(ROOT),capture_output=True,text=True,env=env,timeout=1500)
        out={'run_id':run_id,'returncode':p.returncode}
        if p.returncode==0:
            try: payload=json.loads(p.stdout); out['status']=payload.get('status','UNKNOWN')
            except Exception: out['status']='UNKNOWN'
        else:
            out['status']='FAILED'; out['stderr']=(p.stderr or p.stdout)[-800:]
        results.append(out); print(json.dumps(out), flush=True)
        if out['status']=='FAILED':
            break
    summary={'total':len(runs),'completed':sum(1 for r in results if r.get('status') in ('INCLUDED','EXCLUDED','SKIPPED','UNKNOWN')), 'failed':sum(1 for r in results if r.get('status')=='FAILED'), 'results':results}
    print(json.dumps(summary, indent=2))
    return 1 if summary['failed'] else 0

if __name__=='__main__':
    raise SystemExit(main())
