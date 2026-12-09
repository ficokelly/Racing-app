#!/usr/bin/env python3
"""Stage147 daily controller: dispatch + independently audit all available UK/IE model paper workflows.

The controller has no horse-selection algorithm. It never fabricates picks:
GitHub job success is only 'complete' when dated pre-off selections are found.
Model variants that lack a current scorer remain explicit NOT_READY rows.
All accepted selection rows carry provenance from their original child run.
"""
from __future__ import annotations
import argparse,base64,collections,csv,datetime as dt,io,json,os,pathlib,re,subprocess,sys,time,urllib.error,urllib.parse,urllib.request
from zoneinfo import ZoneInfo

ZONE=ZoneInfo('Europe/Dublin')
API='https://api.github.com'
OUT=pathlib.Path('reports/stage147/morning')
# Each workflow's name and dispatch inputs are verified against current Racing-app.
# Research baselines without genuine daily scoring are listed further below.
ENABLED=(
 {'id':'A_B','models':['A','B'],'workflow':'stage148-daily-ab.yml','inputs':{'selection_date':'$DAY'},'source':'artifact','csv':'stage148-ab-rank1-rank2.csv'},
 {'id':'C','models':['C'],'workflow':'standalone-c-paper.yml','inputs':{},'source':'artifact_json'},
 {'id':'D_Z','models':['D','Z'],'workflow':'standalone-dz-paper.yml','inputs':{'day':'$DAY'},'source':'artifact_json'},
 {'id':'Dc','models':['D(c)'],'workflow':'standalone-dc-paper.yml','inputs':{'day':'$DAY'},'source':'artifact_json'},
 {'id':'G','models':['G'],'workflow':'stage107-model-g-paper.yml','inputs':{'selection_date':'$DAY','bookmaker':'williamhill'},'source':'artifact','csv':'stage107-paper-all-rankings.csv'},
 {'id':'G2_G3','models':['G2_FROZEN','G3_LEARNED'],'workflow':'stage109-g3-paper.yml','inputs':{'selection_date':'$DAY','bookmaker':'williamhill'},'source':'artifact','csv':'stage109-paper-all-horses.csv'},
 {'id':'G4','models':['G4_SPECIALIST'],'workflow':'stage111b-g4-paper-fix.yml','inputs':{'selection_date':'$DAY'},'source':'artifact','csv':'stage111-paper-all-horses.csv'},
 {'id':'G5','models':['G5_STRENGTH_QUARTERLY','G5_NETWORK_QUARTERLY','G5_COMBINED_QUARTERLY','G5_ADAPTIVE_QUARTERLY'],'workflow':'stage128-g5-paper.yml','inputs':{'selection_date':'$DAY'},'source':'artifact','csv':'stage128-g5-all-horses.csv'},
 {'id':'Stage141','models':['D137_HPR_ABILITY_OR_WEIGHT'],'workflow':'stage141-today-or-weight-paper.yml','inputs':{'selection_date':'$DAY'},'source':'artifact','csv':'stage141-today-rank1-rank2.csv'},
 {'id':'Stage143_146','models':['STAGE143_TYPE_EVIDENCE','STAGE143_TYPE_INTERACTIONS','STAGE146_A_RETRAINED_TRENDS','STAGE146_B_RETRAINED_TRENDS'],'workflow':'stage147-daily-143-146.yml','inputs':{'selection_date':'$DAY'},'source':'artifact','csv':'stage146-today-rank1-rank2.csv'},
 {'id':'Stage151','models':['D142_LONG_CORE_FORM_OR_WEIGHT'],'workflow':'stage151-d142-core-form-or-weight-today.yml','inputs':{'selection_date':'$DAY'},'source':'artifact','csv':'stage151-d142-core-form-weight-all-runners.csv'},
)
# These had historical tests but lack an independently verified genuine *daily* Rank1 scorer.
CONDITIONAL_MODELS={'Z'}  # Do not force rankings in races to which this specialist does not apply.
NOT_READY={
 'E_HPR':'Historical HPR archive is not a complete daily ranked model',
 'E_75_25':'No verified general daily scorer (earlier one-day NH handicap test only)',
 'F':'Research-only; no verified daily paper scorer',
 'Stage137_140':'Historical training/backtest controls, not separate daily selection workflows',
 'Other_Stage142_variants':'Historical models other than the independently connected D142 core variant',
 'Stage144_145':'Trend research/replay, not standalone daily model predictions',
 'Original_D_variants_A_B_C':'Archived A/B/C D variants beyond the current live A/B/C are research-only',
}

def date_dublin():return dt.datetime.now(ZONE).date().isoformat()
def dt_parse(s):
    try:
        x=dt.datetime.fromisoformat(str(s).replace('Z','+00:00'))
        return x.astimezone(dt.timezone.utc) if x.tzinfo else None
    except (TypeError,ValueError):return None

def now_utc():return dt.datetime.now(dt.timezone.utc)
def nice_time(row):
    """Return UTC HH:MM from either HH:MM or timestamp fields, never a date prefix."""
    raw=str(row.get('time_utc') or row.get('off_utc') or row.get('time') or row.get('race_time') or '').strip()
    if re.fullmatch(r'\d{1,2}:\d{2}(:\d{2})?',raw):return raw[:5].zfill(5)
    stamp=dt_parse(raw)
    return stamp.strftime('%H:%M') if stamp else ''

def normalize(v):return re.sub('[^A-Z0-9]','',str(v or '').upper())

def canonical_race(day,meeting,time):
    """Stable race join key for models with inconsistent or absent source race IDs."""
    time=nice_time({'time':time})
    course=normalize(meeting)
    if not course or not time:raise ValueError('Missing meeting/off time; cannot build a safe race key')
    return f'{day}|{course}|{time}'


def endpoint(url,method='GET',body=None):
    key=os.getenv('GH_TOKEN') or os.getenv('GITHUB_TOKEN')
    if not key:raise RuntimeError('Missing token in GitHub Actions environment')
    h={'Authorization':'Bearer '+key,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'Racing-app-Stage147'}
    req=urllib.request.Request(url,headers=h,method=method,data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req,timeout=35) as response:
            raw=response.read();return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'GitHub {method} {url} failed {e.code}: {e.read()[:400]!r}') from e

def repo():return os.environ.get('GITHUB_REPOSITORY','ficokelly/Racing-app')

def api(path,**params):
    url=API+'/repos/'+repo()+'/'+path.lstrip('/')
    if params:url+='?'+urllib.parse.urlencode(params)
    return endpoint(url)

def main_csv(path,rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    cols=list(dict.fromkeys(k for row in rows for k in row)) if rows else ['date','model','meeting','time_utc','horse','rank','run_url']
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows)

def check_cards(path,target):
    z=json.loads(path.read_text());age=(now_utc()-(dt_parse(z['collected_at']) or now_utc())).total_seconds()
    if age<0 or age>2*3600:raise RuntimeError(f'Racecard snapshot too old/new: {age/60:.1f} min')
    events=collections.defaultdict(list)
    for x in z['runners']:
        if x.get('date')!=target or not x.get('horse') or not x.get('race_time'):continue
        if str(x.get('is_non_runner') or '').lower() in ('true','1','yes'):continue
        if str(x.get('is_withdrawn') or '').lower() in ('true','1','yes'):continue
        if str(x.get('runner_status') or '').lower() in ('nr','scratched','withdrawn','nonrunner'):continue
        off=dt_parse(x['race_time'])
        if not off:continue
        events[(str(x['course']),off.isoformat(),str(x['race_id']))].append(x['horse'])
    races=[(a,b,c) for (a,b,c),horses in events.items() if len(set(horses))>=3]
    if not races:raise RuntimeError('No declared valid race fields for '+target)
    return {'date':target,'races':len(races),'meeting_count':len(set(r[0] for r in races)),'cards_collected_at':z['collected_at'],'race_keys':races}

def dry_run(day):
    status={'day':day,'enabled_jobs':len(ENABLED),'enabled_models':sum(len(z['models']) for z in ENABLED),
        'run_at':'after successful target-date Combined publication','deadline':'4h45m collection limit; individual races must be pre-off','known_not_ready':NOT_READY,
        'groups':[{**z,'inputs':{k:(day if v=='$DAY' else v) for k,v in z['inputs'].items()}} for z in ENABLED]}
    return status

def fetch_runs(workflow,since):
    arr=api(f'actions/workflows/{workflow}/runs',event='workflow_dispatch',per_page=35).get('workflow_runs',[])
    found=[]
    for x in arr:
        created=dt_parse(x.get('created_at'))
        if created and created>=since-dt.timedelta(seconds=5) and x.get('head_branch')=='main':found.append(x)
    return sorted(found,key=lambda r:r['created_at'])

def dispatch(day):
    records=[]
    for task in ENABLED:
        start=now_utc()
        rec={'group':task['id'],'workflow':task['workflow'],'models':task['models'],'status':'DISPATCHED','requested_at':start.isoformat(), 'run_id':None,'url':None,'reason':''}
        try:
            body={'ref':'main','inputs':{k:(day if v=='$DAY' else v) for k,v in task['inputs'].items()}}
            endpoint(API+'/repos/'+repo()+'/actions/workflows/'+task['workflow']+'/dispatches','POST',body)
        except Exception as exc:rec['status']='DISPATCH_FAILED';rec['reason']=str(exc)
        records.append(rec)
        print('STAGE147_DISPATCH',rec['group'],rec['status'],rec['reason'],flush=True)
        time.sleep(.8)
    return records

def get_artifact_csv(rec,task,out):
    runid=rec.get('run_id')
    if not runid:return [],'NO_RUN'
    artifacts=api(f'actions/runs/{runid}/artifacts',per_page=50).get('artifacts',[])
    # Only download small daily artifacts; never restore the training DB through the controller.
    candidates=[z for z in artifacts if not z.get('expired') and (z.get('size_in_bytes') or 0)<60_000_000]
    if not candidates:return [],'NO_DAILY_ARTIFACT'
    last_error='EXPECTED_CSV_NOT_FOUND'
    for item in candidates:
        folder=out/'children'/rec['group']
        folder.mkdir(parents=True,exist_ok=True)
        result=subprocess.run(['gh','run','download',str(runid),'--repo',repo(),'--name',item['name'],'--dir',str(folder)],capture_output=True,text=True)
        if result.returncode!=0:last_error='ARTIFACT_DOWNLOAD_FAILED: '+result.stderr[-220:];continue
        matches=list(folder.rglob(task['csv']))
        if not matches:continue
        try:
            with matches[0].open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f)),'OK'
        except (OSError,UnicodeDecodeError,csv.Error) as e:last_error='ARTIFACT_PARSE_FAILED: '+str(e)
    return [],last_error

def extract_archive(rows,task,day,run_url):
    out=[]
    expected=set(task['models']);seen=set()
    for r in rows:
        model=str(r.get('model') or '').strip()
        if task['id']=='G' and not model:model='G'  # Stage107 paper file has no model field.
        if model not in expected or str(r.get('date') or '').strip()!=day:continue
        rank=str(r.get('rank') or '').strip()
        if rank not in ('1','2'):continue
        horse=r.get('horse')
        if not horse:continue
        rkey=canonical_race(day,r.get('course') or r.get('meeting'),nice_time(r))
        sig=(model,rkey,rank)
        if sig in seen:raise RuntimeError(f'Duplicate model-race-rank {sig} in artifact')
        seen.add(sig)
        out.append({'date':day,'model':model,'meeting':r.get('course') or r.get('meeting') or '',
          'time_utc':nice_time(r),'race_id':rkey,'horse':horse,'rank':int(rank),
          'win_probability':r.get('model_win_probability') or r.get('win_probability') or '',
          'model_version':r.get('model_version') or '',
          'relative_form_score':r.get('relative_form_score') or '',
          'trend_source':r.get('trend_source') or '', 'source':'IMMUTABLE_PAPER_ARTIFACT','run_url':run_url,
          'prediction_asof':r.get('prediction_asof') or r.get('scored_at') or r.get('decision_utc') or r.get('asof_utc') or ''})
    return out

def get_repo_json(path):
    z=api('contents/'+path,ref='main')
    # GitHub Contents API omits base64 content for files over 1 MiB.
    if z.get('encoding')!='base64' and z.get('sha'):
        z=api('git/blobs/'+z['sha'])
    if z.get('encoding')!='base64':raise RuntimeError('GitHub JSON data unavailable for '+path)
    return json.loads(base64.b64decode(z['content']))

def published_rankings(race, model):
    """Extract ranked candidates from the model's *actual* public schema.

    Model C stores the ordered full field in `ranking`, with `probability`;
    it does not attach numeric `rank` to individual `runners`. D and D(c)
    publish ranks in `runners`. Never manufacture rankings from horse order.
    """
    if model != 'C':
        return race.get('runners', [])
    rankings=race.get('ranking')
    if not isinstance(rankings, list):
        return []
    declared={normalize(x.get('horse')) for x in race.get('runners', [])
              if isinstance(x,dict) and x.get('horse')}
    result=[]
    seen=set()
    for position, candidate in enumerate(rankings[:2],1):
        if not isinstance(candidate,dict) or not candidate.get('horse'):
            return []
        key=normalize(candidate['horse'])
        if not key or key not in declared or key in seen:
            return []
        seen.add(key)
        result.append({'horse':candidate['horse'], 'rank':position,
                       'win_probability':candidate.get('probability','')})
    return result if len(result)==2 else []


def extract_published(task,day,rec,loader=get_repo_json):
    # Only use the new target day; these published JSON files contain historical cards too.
    out=[]
    if task['id']=='A_B':
        source=get_repo_json('data/strategy-ab-selections.json')
        for model in ('A','B'):
            for row in source.get('models',{}).get(model,{}).get('races',[]):
                if row.get('date')!=day:continue
                selected=row.get('selection')
                if not isinstance(selected,dict) or not selected.get('horse') or selected.get('provisional') is True:continue
                stamp=dt_parse(selected.get('published_at') or row.get('published_at'))
                off=dt_parse(row.get('race_time'))
                if not stamp or (off and stamp>=off):continue
                out.append({'date':day,'model':model,'meeting':row.get('course',''),
                  'time_utc':nice_time(row),'race_id':canonical_race(day,row.get('course'),nice_time(row)),
                  'horse':selected['horse'],'rank':1,'win_probability':selected.get('winning_probability',''),
                  'trend_source':'','source':'PREOFF_QUALIFIED_SELECTION_ONLY', 'run_url':rec['url'],
                  'prediction_asof':selected.get('published_at') or ''})
        return out
    if task['id']=='C':files=[('C','data/strategy-c-probabilities.json')]
    elif task['id']=='D_Z':files=[('D','data/strategy-d-probabilities.json'),('Z','data/strategy-z-probabilities.json')]
    elif task['id']=='Dc':files=[('D(c)','data/strategy-dc-probabilities.json')]
    else:return out
    for name,path in files:
        try:j=loader(path)
        except Exception as ex:
            print('STAGE147_PUBLISHED_ERROR',name,path,str(ex),flush=True);continue
        for race in j.get('races',[]):
            if race.get('date')!=day:continue
            for z in published_rankings(race,name):
                rank=str(z.get('rank') or '')
                if rank not in ('1','2'):continue
                stamp=dt_parse(race.get('published_at') or race.get('scored_at') or j.get('generated_at'))
                off=dt_parse(race.get('race_time'))
                if stamp and off and stamp>=off:continue
                out.append({'date':day,'model':name,'meeting':race.get('course',''),
                  'time_utc':nice_time(race),'race_id':canonical_race(day,race.get('course'),nice_time(race)),
                  'horse':z['horse'],'rank':int(rank),
                  'win_probability':z.get('win_probability') or z.get('probability') or '',
                  'trend_source':'','source':'COMMITTED_PREOFF_RANKINGS','run_url':rec['url'],
                  'prediction_asof':race.get('published_at') or race.get('scored_at') or j.get('generated_at') or ''})
    return out

def get_child_json(rec,task,out):
    folder=out/'children'/rec['group']
    folder.mkdir(parents=True,exist_ok=True)
    arts=api(f"actions/runs/{rec['run_id']}/artifacts",per_page=50).get('artifacts',[])
    for item in arts:
        if item.get('expired') or (item.get('size_in_bytes') or 0)>=60_000_000:continue
        dest=folder/str(item['id']);dest.mkdir(exist_ok=True)
        subprocess.run(['gh','run','download',str(rec['run_id']),'--repo',repo(),'--name',item['name'],'--dir',str(dest)],check=True,timeout=120)
    def load(path):
        matches=list(folder.rglob(pathlib.Path(path).name))
        if len(matches)!=1:raise RuntimeError('Missing or ambiguous child output '+path)
        return json.loads(matches[0].read_text())
    return load

def eligible_rows(rows,rec,day):
    # Only genuine dated pre-off forecasts, never old rows copied from a live feed.
    cutoff=dt_parse(rec.get('requested_at'))
    if cutoff is None:return []
    safe=[]
    for r in rows:
        try:off=dt.datetime.fromisoformat(day+'T'+r['time_utc']+':00+00:00')
        except (ValueError,TypeError):continue
        ts=dt_parse(r.get('prediction_asof'))
        if ts and cutoff-dt.timedelta(seconds=5)<=ts<off:safe.append(r)
    return safe

def record_outputs(rec,task,day,out):
    if task['source']=='artifact':
        source,status=get_artifact_csv(rec,task,out)
        if status!='OK':return [],status
        rows=eligible_rows(extract_archive(source,task,day,rec['url']),rec,day)
        return rows,'OK' if rows else 'EMPTY_OR_WRONG_DATE'
    elif task['source']=='artifact_json':
        rows=extract_published(task,day,rec,loader=get_child_json(rec,task,out))
        for row in rows:row['source']='IMMUTABLE_PAPER_ARTIFACT'
        rows=eligible_rows(rows,rec,day)
        return rows,'OK' if rows else 'NO_VERIFIED_NEW_PREOFF_ROWS'
    else:
        raise RuntimeError('Live source disabled for standalone audit')

def validate_rows(rows,day):
    seen=set()
    for r in rows:
        if r['date']!=day or r['rank'] not in (1,2):raise RuntimeError('Invalid dated pre-race row')
        sig=(r['model'],r['race_id'],r['rank'])
        if sig in seen:raise RuntimeError('Duplicate model/race/rank: '+str(sig))
        seen.add(sig)

def write_summary(manifest,rows):
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/'stage147-morning-status.json').write_text(json.dumps(manifest,indent=2,default=str)+'\n')
    main_csv(OUT/'stage147-all-models-rank1-rank2.csv',rows)
    models=collections.defaultdict(set)
    for r in rows:
        if r['rank']==1:models[r['model']].add(r['race_id'])
    md=['# Morning models — '+manifest['date'],'','**Cards:** '+str(manifest['cards']['races'])+' races / '+str(manifest['cards']['meeting_count'])+' meetings. '+
        '**Published at:** '+manifest['generated_at'],'','| Model | Races with Rank 1 | Status |','|---|---:|---|']
    for m in sorted(set(sum((x['models'] for x in ENABLED),[]))):
        n=len(models[m]);label=("Selections available" if n else ("No qualifying specialist (conditional)" if m in CONDITIONAL_MODELS else "Missing / awaiting daily picks"));md.append(f'| {m} | {n} | {label} |')
    md+=['','**A/B model note:** A uses the original A probabilities. B now uses a rebuilt B2 historical-form research score (not the original frozen B model and not calibrated win probability).',
         '', '**Not yet connected to daily scoring:** '+', '.join(NOT_READY),
         '', 'A green workflow does not imply every race or model was ranked. See `stage147-morning-status.json` for missing groups and exact child run links.',
         '', 'All research results are paper only, not confirmed betting value; no current result or SP is used in forecasts.']
    (OUT/'README.md').write_text('\n'.join(md)+'\n')
    print('STAGE147_SUMMARY',json.dumps({'date':manifest['date'],'status':manifest['status'],'modelsWithSelections':sum(bool(v) for v in models.values()),'rows':len(rows)}),flush=True)
    for line in md:print(line)

def existing_runs(day,since):
    """Recover already launched morning runs without dispatching or re-scoring horses."""
    after=dt_parse(since) if since else dt.datetime.combine(dt.date.fromisoformat(day),dt.time(0),ZONE).astimezone(dt.timezone.utc)
    if not after:raise RuntimeError('Invalid --since ISO date-time')
    records=[]
    for task in ENABLED:
        rec={'group':task['id'],'workflow':task['workflow'],'models':task['models'],
             'status':'MISSING_RUN','requested_at':after.isoformat(), 'run_id':None,'url':None,
             'reason':'No dispatched run found since '+after.isoformat()}
        try:
            runs=api('actions/workflows/'+task['workflow']+'/runs',per_page=100).get('workflow_runs',[])
            matches=[x for x in runs if x.get('head_branch')=='main' and
                     (x.get('event')=='workflow_dispatch' or (task['id']=='A_B' and x.get('event')=='push')) and
                     (dt_parse(x.get('created_at')) or dt.datetime.min.replace(tzinfo=dt.timezone.utc))>=after and
                     (dt_parse(x.get('created_at')) or dt.datetime.min.replace(tzinfo=dt.timezone.utc)).astimezone(ZONE).date().isoformat()==day]
            if matches:
                x=max(matches,key=lambda a:a.get('created_at') or '')
                rec.update({'status':x['status'],'run_id':x['id'],'url':x['html_url'],
                    'conclusion':x.get('conclusion'),'completed_at':x.get('updated_at'),'reason':''})
        except Exception as ex:rec['reason']='RUN_LOOKUP_FAILED: '+str(ex)
        records.append(rec)
        print('STAGE147_RECOVER',rec['group'],rec['status'],rec['run_id'],flush=True)
    return records


def collect_completed(records,day,out):
    """Collect safely, isolating a bad output to its source group."""
    outputs={};results={}
    for task in ENABLED:
        rec=next(r for r in records if r['group']==task['id'])
        if rec.get('status')=='completed' and rec.get('conclusion')=='success':
            try:
                rows,result=record_outputs(rec,task,day,out)
                validate_rows(rows,day)
                outputs[task['id']]=rows;results[task['id']]=result
            except Exception as ex:results[task['id']]='OUTPUT_ERROR: '+str(ex)
        elif rec.get('status')=='completed':results[task['id']]='WORKFLOW_'+str(rec.get('conclusion')).upper()
        else:results[task['id']]='NOT_FINISHED_OR_NOT_FOUND'
    return outputs,results


def run(args):
    day=args.date or date_dublin()
    if day!=date_dublin():raise RuntimeError('Morning controller must target today in Europe/Dublin')
    OUT.mkdir(parents=True,exist_ok=True)
    card=check_cards(pathlib.Path(args.cards),day)
    mode='DRY_RUN' if args.dry_run else 'DISPATCHED'
    if args.dry_run:
        data=dry_run(day);data['cards']=card
        (OUT/'stage147-dry-run.json').write_text(json.dumps(data,indent=2)+'\n')
        print(json.dumps({**data,'groups':[{k:v for k,v in z.items() if k!='inputs'} for z in data['groups']]},indent=2));return
    recovery=args.command=='reconcile'
    records=existing_runs(day,args.since) if recovery else dispatch(day)
    deadline=now_utc()+dt.timedelta(hours=4,minutes=45)
    if now_utc()>=deadline:
        print('STAGE147_LATE_MANUAL_RUN: deadline already passed; do not claim before 10AM',flush=True)
    # Start after dispatch, poll run records and fail closed on missing artifacts.
    status_by_id={r['group']:r for r in records};outputs={};results={}
    while not recovery and now_utc()<deadline:
        terminal=0
        for task in ENABLED:
            r=status_by_id[task['id']]
            if r['status']=='DISPATCH_FAILED':terminal+=1;continue
            if not r.get('run_id'):
                try:
                    possible=fetch_runs(r['workflow'],dt_parse(r['requested_at']))
                    if possible:
                        x=possible[0];r['run_id']=x['id'];r['url']=x['html_url'];r['status']=x['status'];r['conclusion']=x.get('conclusion')
                except Exception as ex:r['reason']='RUN_LOOKUP: '+str(ex)
            else:
                try:
                    x=api('actions/runs/'+str(r['run_id']))
                    r['status']=x['status'];r['conclusion']=x.get('conclusion');r['url']=x['html_url']
                except Exception as ex:r['reason']='RUN_STATUS: '+str(ex)
            if r['status']=='completed':
                terminal+=1
                if r.get('conclusion')=='success' and task['id'] not in results:
                    try:
                        a,reason=record_outputs(r,task,day,OUT)
                        validate_rows(a,day)
                        results[task['id']]=reason;outputs[task['id']]=a
                    except Exception as ex:results[task['id']]='OUTPUT_ERROR: '+str(ex)
                elif r.get('conclusion')!='success':results[task['id']]='WORKFLOW_'+str(r.get('conclusion')).upper()
        print('STAGE147_PROGRESS',terminal,'/',len(ENABLED),'groups done',flush=True)
        if terminal==len(ENABLED):break
        time.sleep(90)
    if recovery:
        outputs,results=collect_completed(records,day,OUT)
    allrows=[r for task in ENABLED for r in outputs.get(task['id'],[])]
    validate_rows(allrows,day)
    bymodel=collections.Counter(r['model'] for r in allrows if r['rank']==1)
    for task in ENABLED:
        rec=status_by_id[task['id']]
        rec['output_status']=results.get(task['id'],'NOT_FINISHED_BEFORE_DEADLINE')
        rec['models_with_rank1']={model:bymodel[model] for model in task['models']}
    finished_before_deadline=now_utc()<=deadline
    healthy=all(r['status']=='completed' and r.get('conclusion')=='success' and rec_ok(r) and
        all(bymodel[m]>0 for m in r['models'] if m not in CONDITIONAL_MODELS) for r in records)
    coverage={m:{'rank1_races':bymodel[m], 'declared_races':card['races'],
                   'coverage_percent':round(100*bymodel[m]/card['races'],1) if card['races'] else 0} 
              for task in ENABLED for m in task['models']}
    manifest={'version':1,'date':day,'generated_at':now_utc().isoformat(),
      'deadline':deadline.isoformat(),'before_deadline':finished_before_deadline,
      'combined_publication_run_id':os.environ.get('COMBINED_PUBLICATION_RUN_ID',''),
      'status':'CONNECTED_MODELS_HAVE_SELECTIONS' if healthy and finished_before_deadline else 'INCOMPLETE_CHECK_REQUIRED',
      'controller_mode':'RECONCILE_EXISTING_ONLY' if recovery else 'DISPATCH_NEW',
      'prediction_times_are_not_normalized_to_deadline':True,
      'no_model_rescoring_during_reconciliation':recovery,
      'cards':{k:v for k,v in card.items() if k!='race_keys'},'run_groups':records,
      'observed_rank1_races_by_model':dict(bymodel),'coverage_by_model':coverage,
      'conditional_models_without_qualifiers':sorted(m for m in CONDITIONAL_MODELS if not bymodel[m]),
      'model_b_version_note':'B is rebuilt B2 historical-form research; uncalibrated relative scores',
      'models_without_daily_workflow':NOT_READY,
      'limit':'One Group success can include partial or late paper coverage; inspect per-race rows. Scheduled start is not a guaranteed SLA.'}
    write_summary(manifest,allrows)
    if manifest['status']!='CONNECTED_MODELS_HAVE_SELECTIONS':
        print('::warning::Stage147 coverage incomplete; see stage147-morning-status.json. Reconciliation succeeded, but not all models produced selections.',flush=True)

def rec_ok(r):return r.get('output_status')=='OK'

def self_test():
    assert len(ENABLED)==11
    assert sum(len(z['models']) for z in ENABLED)==20
    assert date_dublin() and previous_day_test()=='2026-11-16'
    assert normalize('D(c)')=='DC'
    x=[{'date':'2026-11-17','model':'G4_SPECIALIST','course':'Wolverhampton','race_id':'abc',
       'off_utc':'17:00','rank':'1','horse':'Example','win_probability':'.33'}]
    parsed=extract_archive(x,ENABLED[6],'2026-11-17','https://github.com/example/runs/1')
    assert len(parsed)==1 and parsed[0]['rank']==1 and parsed[0]['time_utc']=='17:00'
    validate_rows(parsed,'2026-11-17')
    assert nice_time({'race_time':'2026-11-17T12:30:00Z'})=='12:30'
    assert canonical_race('2026-11-17','Carlisle','12:30')=='2026-11-17|CARLISLE|12:30'
    assert canonical_race('2026-11-17','Carlisle','12:30')!=canonical_race('2026-11-17','Carlisle','13:00')
    a=[{'date':'2026-11-17','model':'D','race_id':canonical_race('2026-11-17','Carlisle','12:30'),'rank':1},
       {'date':'2026-11-17','model':'D','race_id':canonical_race('2026-11-17','Carlisle','13:00'),'rank':1}]
    validate_rows(a,'2026-11-17')
    assert len(extract_archive(x,ENABLED[6],'2026-11-16','fake'))==0
    sample_c={'runners':[{'horse':'Horse Alpha'}, {'horse':'Horse Beta'}],
              'ranking':[{'horse':'Horse Beta','probability':0.6},
                         {'horse':'Horse Alpha','probability':0.3}]}
    c=published_rankings(sample_c,'C')
    assert [(q['horse'],q['rank']) for q in c]==[('Horse Beta',1),('Horse Alpha',2)]
    assert len(published_rankings(sample_c,'D'))==2
    assert not published_rankings({'runners':sample_c['runners'],
       'ranking':[{'horse':'Imaginary Horse'},{'horse':'Horse Alpha'}]},'C')
    print('STAGE147_SELFTEST_OK',len(ENABLED),'child workflows',sum(len(z['models']) for z in ENABLED),'daily model identifiers')

def previous_day_test():return (dt.date(2026,11,17)-dt.timedelta(days=1)).isoformat()

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=('self-test','run','reconcile'))
    parser.add_argument('--date',default='');parser.add_argument('--cards',default='data/racecards.json')
    parser.add_argument('--dry-run',action='store_true')
    parser.add_argument('--since',default='',help='ISO timestamp; restrict reconcile to the desired morning dispatch')
    args=parser.parse_args()
    if args.command=='self-test':self_test()
    else:run(args)
