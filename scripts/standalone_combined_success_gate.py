#!/usr/bin/env python3
"""Fail-closed gate for independent daily research scorers. Never score or publish."""
import argparse, datetime as dt, json, os, pathlib, re, subprocess
from zoneinfo import ZoneInfo
UTC=dt.timezone.utc
def stamp(s):
    v=dt.datetime.fromisoformat(str(s).replace('Z','+00:00'))
    if v.tzinfo is None: raise ValueError('Naive timestamp')
    return v.astimezone(UTC)
def verify(day, feed, lookup, now):
    if feed.get('day')!=day or feed.get('publication_status')!='FULL_VERIFIED' or feed.get('pending_race_ids')!=[]:
        raise ValueError('Target-day FULL_VERIFIED publication not available')
    rid=str(feed.get('publication_run_id',''))
    if not re.fullmatch(r'[1-9][0-9]*',rid): raise ValueError('Missing publication run ID')
    races=[r for r in feed.get('races',[]) if r.get('date')==day]
    if not races or len({r.get('race_id') for r in races})!=len(races):
        raise ValueError('Missing or duplicate target races')
    for r in races:
        s=r.get('selection') or {}
        if (r.get('publication_run_id') is not None and str(r['publication_run_id'])!=rid) or not s.get('pre_off_valid') or not s.get('horse') or stamp(s.get('published_at'))>=stamp(r.get('race_time')):
            raise ValueError('Unverified or late publication row')
        ranks={h.get('rank') for h in r.get('runners',[]) if h.get('horse')}
        if not {1,2}<=ranks: raise ValueError('Missing combined Rank 1/2')
    if not any(stamp(r['race_time'])>now for r in races): raise ValueError('No remaining races')
    run=lookup(rid)
    if str(run.get('id'))!=rid or run.get('status')!='completed' or run.get('conclusion')!='success' or run.get('head_branch')!='main':
        raise ValueError('Combined publication workflow has not completed successfully')
    if not run.get('path','').startswith('.github/workflows/'): raise ValueError('Unverified workflow path')
    return rid,len(races)
def main():
    p=argparse.ArgumentParser();p.add_argument('--day',required=True);p.add_argument('--dedupe',action='store_true');p.add_argument('--require',action='store_true');a=p.parse_args()
    ready=False;rid='';reason=''
    try:
        feed=json.loads(pathlib.Path('data/strategy-combined-14d.json').read_text())
        def lookup(id):
            return json.loads(subprocess.check_output(['gh','api','repos/'+os.environ['GITHUB_REPOSITORY']+'/actions/runs/'+id],text=True,timeout=30))
        rid,n=verify(a.day,feed,lookup,dt.datetime.now(UTC))
        if a.dedupe:
            status=pathlib.Path('data/daily-models')/a.day/'status.json'
            if status.exists() and str(json.loads(status.read_text()).get('combined_publication_run_id',''))==rid:
                raise ValueError('Daily standalone controller already archived this publication')
        ready=True;reason=f'Verified {n} target races and successful Combined run {rid}'
    except (ValueError,KeyError,OSError,subprocess.SubprocessError) as e:
        reason=str(e)
    print('COMBINED_GATE',a.day,ready,reason,flush=True)
    if os.getenv('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a') as f:
            print('ready='+str(ready).lower(),file=f);print('run_id='+rid,file=f)
    if a.require and not ready: raise SystemExit(1)
if __name__=='__main__':main()
