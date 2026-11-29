#!/usr/bin/env python3
"""Stage245: refresh commentary on the published Monday 14D predictions.
Replays may explain only exactly matching complete pre-off fields and ranks.
The independent Original Combined and all existing selections are untouched.
"""
import collections as C, copy, csv, datetime as D, json, os, pathlib as P, subprocess as S, sys
from scripts.stage242_combined_14d import run_direct, monday_cards, key, horse, stamp, read, dump, now
from scripts.stage243_commentary import enrich, driver, direct_drivers
DATA=P.Path('data'); FEED=DATA/'strategy-combined-14d.json'; OUT=P.Path('stage245-output')
WORK=P.Path('stage231-work'); RESTORED=WORK/'restored'; DAY='2026-11-30'
def snapshot(r):
 return (r['race_id'],r['source_model'],r.get('selection'),r.get('nap_nb'),[(h['horse_id'],h['rank'],h.get('research_score'),h.get('estimated_win_probability')) for h in r['runners']])
def alltarget(z):return [r for r in z['races'] if r['date']==DAY]
def validate(z,cards):
 rs=alltarget(z);assert len(rs)==32 and all(stamp(r['race_time'])>now() for r in rs)
 fp=monday_cards(cards,DAY)
 assert set(fp)=={r['race_id'] for r in rs},'Declarations changed'
 for r in rs:assert {h['horse_id'] for h in fp[r['race_id']]}=={h['horse_id'] for h in r['runners']},('Field changed',r['race_id'])
 return rs
def publish(z,original,phase):
 assert [snapshot(r) for r in alltarget(z)]==[snapshot(r) for r in alltarget(original)]
 patch={r['race_id']:{h['horse_id']:{k:h[k] for k in ('form_evidence','preoff_form','model_drivers','commentary_evidence_source') if k in h} for h in r['runners']} for r in alltarget(z)}
 audit=z.get('commentary_audit',{});report={'phase':phase,'races':len(patch),'horses':sum(len(v) for v in patch.values()),'with_verified_form':sum('form_evidence' in h for v in patch.values() for h in v.values()),'with_drivers':sum('model_drivers' in h for v in patch.values() for h in v.values()),'issues':z.get('stage245_issues',[]),'form_audit':audit}
 dump(OUT/(phase+'-coverage.json'),report)
 def git(*args,cwd=None):return S.check_output(['git',*args],cwd=cwd,text=True).strip()
 for attempt in range(4):
  git('fetch','origin','main'); head=git('rev-parse','origin/main')
  dest=P.Path(os.environ['RUNNER_TEMP'])/('stage245-'+phase+'-'+str(attempt))
  S.run(['git','worktree','add','--detach',str(dest),head],check=True)
  try:
   path=dest/FEED;latest=read(path)
   assert [snapshot(r) for r in alltarget(latest)]==[snapshot(r) for r in alltarget(original)],'Published forecasts changed; refuse to attach stale explanations'
   validate(latest,read(dest/DATA/'racecards.json'))
   for r in alltarget(latest):
    for h in r['runners']:h.update(patch[r['race_id']][h['horse_id']])
   latest['commentary_audit']={**audit,**report,'publication_run_id':os.environ['GITHUB_RUN_ID']}
   latest['commentary_updated_at']=now().isoformat()
   latest['generated_at']=latest['commentary_updated_at'] # UI cache refresh, not a new race prediction timestamp.
   assert [snapshot(r) for r in alltarget(latest)]==[snapshot(r) for r in alltarget(original)]
   dump(path,latest)
   git('config','user.name','github-actions[bot]',cwd=dest);git('config','user.email','41898282+github-actions[bot]@users.noreply.github.com',cwd=dest)
   git('add','--',str(FEED),cwd=dest)
   git('commit','-m','Stage245: Monday '+phase+' commentary only; preserve all rankings',cwd=dest)
   if S.run(['git','push','origin','HEAD:main'],cwd=dest).returncode:continue
   git('fetch','origin','main',cwd=dest)
   check=json.loads(git('show','origin/main:'+str(FEED),cwd=dest))
   assert [snapshot(r) for r in alltarget(check)]==[snapshot(r) for r in alltarget(original)]
   print('STAGE245_PUBLISHED',json.dumps(report),flush=True);return
  finally:S.run(['git','worktree','remove','--force',str(dest)],check=False)
 raise RuntimeError('Commentary publication retries exhausted')
def main(phase):
 OUT.mkdir(exist_ok=True)
 original=read(FEED);cards=read(DATA/'racecards.json');rs=validate(original,cards);z=copy.deepcopy(original)
 if phase=='form':
  enrich(z,cards,RESTORED/'shared/candidate.sqlite',RESTORED/'g5-stage167/candidate.sqlite')
  publish(z,original,phase);return
 # Retain form already published by the preceding step; redo the derived evidence
 # locally as needed, and extract only the scorer's original impacts.
 enrich(z,cards,RESTORED/'shared/candidate.sqlite',RESTORED/'g5-stage167/candidate.sqlite')
 by=C.defaultdict(list);issues=[]
 p=P.Path('stage196-output/all-runners.csv')
 if p.is_file():
  for h in csv.DictReader(p.open()):by[key(h),h['model']].append(h)
 else:issues.append({'family':'specialists','reason':'No replay ranking export'})
 saved=(DATA/'racecards.json').read_bytes()
 for family,model in [('D','D'),('Dc','D(c)'),('A','A')]:
  target=[r for r in rs if r['source_model']==model]
  if not target:continue
  try:
   for k,v in run_direct(family,target,cards,DAY,RESTORED/'shared/candidate.sqlite',OUT/family).items():
    by[k,model]=v
  except Exception as e:issues.append({'model':model,'reason':str(e)[:250]})
  finally:(DATA/'racecards.json').write_bytes(saved)
 for r in alltarget(z):
  rr=by[key(r),r['source_model']]
  try:
   ranked=sorted(rr,key=lambda h:int(float(h['rank'])))
   assert len(ranked)==len(r['runners'])
   assert [horse(h['horse']) for h in ranked]==[horse(h['horse']) for h in sorted(r['runners'],key=lambda x:int(x['rank']))]
   assert [int(float(h['rank'])) for h in ranked]==list(range(1,len(ranked)+1))
   direct_drivers(ranked,r['source_model'],r['race_type'])
   for h,pred in zip(sorted(r['runners'],key=lambda h:int(h['rank'])),ranked):
    if pred.get('horse_id'):assert str(pred['horse_id'])==str(h['horse_id'])
    ev=driver(pred)
    if ev:h.update(model_drivers=ev,commentary_evidence_source='stage245 replay: identical full-field rank, original model inputs')
   if not any(driver(h) for h in ranked):issues.append({'race_id':r['race_id'],'model':r['source_model'],'reason':'No recorded feature impacts from scorer'})
  except (AssertionError,ValueError,TypeError,KeyError) as e:
   issues.append({'race_id':r['race_id'],'model':r['source_model'],'reason':'Replay field/rank differs or missing; commentary attribution withheld'})
 z['stage245_issues']=issues
 publish(z,original,phase)
if __name__=='__main__':main(sys.argv[1])
