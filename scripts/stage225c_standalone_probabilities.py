"""Collect genuine full-field standalone rankings without rerunning models."""
import collections as C,csv,datetime as D,json,math,os,pathlib as P,re,subprocess as S,unicodedata
from zoneinfo import ZoneInfo
from scripts.stage225_probability_layer import estimate
from scripts.stage225_exact_version import load_parameters,estimate_exact
from scripts.rhp_runner_eligibility import eligibility
ROOT=P.Path.cwd();out=ROOT/'stage225c-report';out.mkdir(exist_ok=True)
bundle=json.loads((ROOT/'data/stage225-calibration-parameters.json').read_text())
assert bundle['parity']['status']=='PASS'
version_path=P.Path(os.getenv('STANDALONE_VERSION_BUNDLE','data/stage225-standalone-version-calibration.json'))
version_params=load_parameters(json.loads(version_path.read_text())) if version_path.exists() else {}
now=D.datetime.now(D.timezone.utc);today=now.astimezone(ZoneInfo('Europe/Dublin')).date()
days={today.isoformat(),(today+D.timedelta(days=1)).isoformat()}
def stamp(x):
    try:
        t=D.datetime.fromisoformat(str(x).replace('Z','+00:00'))
        return t.astimezone(D.timezone.utc) if t.tzinfo else None
    except (ValueError,TypeError):return None
def norm(x):return re.sub('[^a-z0-9]','',unicodedata.normalize('NFKD',str(x or '')).encode('ascii','ignore').decode().lower())
def horse(x):return norm(re.sub(r'\s*\([A-Za-z]{2,3}\)\s*$','',str(x or '')))
def course(x):
    n=norm(re.sub(r'\s*\((?:AW|GB|IRE|UK)\)\s*$','',str(x or ''),flags=re.I))
    return {'bangor':'bangorondee','kemptonpark':'kempton','chelmsfordcity':'chelmsford','dundalkaw':'dundalk'}.get(n,n)
def key(r):
    t=r.get('time_utc') or r.get('off_utc') or r.get('time') or r.get('race_time')
    x=stamp(t);clock=x.strftime('%H:%M') if x else str(t or '')[:5]
    return (r.get('date'),course(r.get('course') or r.get('meeting')),clock)
def vec(rows,fields):
    for f in fields:
        try:
            a=[float(r[f]) for r in rows]
            if all(math.isfinite(x) for x in a):return a
        except (ValueError,TypeError,KeyError):pass
    return None
def api(path):
    return json.loads(S.check_output(['gh','api',f'repos/{os.environ["GITHUB_REPOSITORY"]}/{path}'],text=True,timeout=60))
cards=json.loads(P.Path('data/racecards.json').read_text())
cardtime=stamp(cards.get('collected_at'))
assert cardtime and D.timedelta(0)<=now-cardtime<=D.timedelta(hours=4),'Current racecard snapshot stale'
fields=C.defaultdict(list)
for r in cards['runners']:
    off=stamp(r.get('race_time'))
    if r.get('date') in days and off and off>now and eligibility(r)=='ACTIVE':
        fields[key(r)].append(r)
results={};audit=[];source_errors=[]
known={x['model'] for x in bundle['parameters'] if x['model']!='ALL' and x['mode']=='rank'}
def process(model,k,rows,asof,source,rtype='',native_fields=(),native_only=False,version=''):
    label={'model':model,'race':list(k),'source':source,'asof':asof.isoformat() if asof else None,'model_version':version}
    card=fields.get(k)
    if not card:return
    off=stamp(card[0]['race_time'])
    if not asof or asof>=off or asof>now:
        audit.append({**label,'status':'INVALID_PRE_OFF_PROVENANCE'});return
    names={horse(r['horse']) for r in card}
    try:
        if len(card)<2 or len(names)!=len(card) or len({r.get('race_id') for r in card})!=1:raise ValueError('Ambiguous active field')
        if len(rows)!=len(card) or {horse(r['horse']) for r in rows}!=names:raise ValueError('Missing or changed full field')
        if len({horse(r['horse']) for r in rows})!=len(rows):raise ValueError('Duplicate rank identity')
        rr=sorted(rows,key=lambda r:int(float(r['rank'])))
        if [int(float(r['rank'])) for r in rr]!=list(range(1,len(rr)+1)):raise ValueError('Incomplete original ranks')
        native=vec(rr,native_fields)
        if native is not None and (any(p<0 or p>1 for p in native) or abs(sum(native)-1)>1e-4 or any(a+1e-6<b for a,b in zip(native,native[1:]))):native=None
        if native is not None:
            total=sum(native)
            e=[dict(r,estimated_win_probability=p/total,estimated_win_pct=100*p/total,probability_basis='NATIVE_MODEL_PROBABILITY',calibration_races=None) for r,p in zip(rr,native)]
        elif (model,version) in version_params:
            e=estimate_exact(rr,model,version,version_params,k[0])
        elif model in known and not native_only:
            e=estimate(rr,model,rtype,bundle,scores=vec(rr,('research_score','score')))
            if any(r['probability_basis']=='RANK_POOLED' for r in e):raise ValueError('Standalone model lacks its own calibration')
        else:
            audit.append({**label,'status':'FULL_RANKS_NEED_MODEL_SPECIFIC_CALIBRATION','runners':len(rr)});return
        assert abs(sum(r['estimated_win_probability'] for r in e)-1)<1e-9
        if (model,k) in results and results[model,k]['asof']>=asof.isoformat():return
        ids={horse(r['horse']):r for r in card}
        results[model,k]={**label,'status':'CANDIDATE_ESTIMATES','race_type':rtype,'race_id':card[0]['race_id'],'race_time':off.isoformat(),'field_size':len(card),'runners':[dict(horse=r['horse'],horse_id=ids[horse(r['horse'])].get('horse_id'),rank=int(float(r['rank'])),estimated_win_probability=r['estimated_win_probability'],estimated_win_pct=r['estimated_win_pct'],probability_basis=r['probability_basis'],calibration_races=r['calibration_races']) for r in e]}
        audit.append({**label,'status':'CANDIDATE_ESTIMATES','runners':len(e)})
    except (ValueError,KeyError,TypeError,StopIteration,AssertionError) as err:
        audit.append({**label,'status':'NOT_ESTIMABLE','reason':str(err)})
# Native A/C distributions and original D, D(c), B and Z rankings are separately inventoried.
for model,path in [('A','strategy-probabilities.json'),('B','strategy-b-probabilities.json'),('C','strategy-c-probabilities.json'),('D','strategy-d-probabilities.json'),('D(c)','strategy-dc-probabilities.json'),('Z','strategy-z-probabilities.json')]:
    p=P.Path('data')/path
    if not p.exists():source_errors.append({'model':model,'status':'FEED_MISSING'});continue
    j=json.loads(p.read_text())
    for r in j.get('races',[]):
        k=key(r)
        if k not in fields:continue
        rows=[dict(x) for x in r.get('runners',[])]
        native=()
        if model=='A' and j.get('state')=='VALIDATED' and r.get('complete_field') is True:
            if all(isinstance(h.get('probability'),(int,float)) for h in rows):
                rows.sort(key=lambda h:-h['probability'])
                if len({h['probability'] for h in rows})==len(rows):
                    for i,h in enumerate(rows,1):h['rank']=i
                    native=('probability',)
        elif model=='C' and j.get('version')==2 and isinstance(r.get('ranking'),list):
            ranking=r['ranking'];nms={horse(h['horse']) for h in rows}
            if len(ranking)==len(rows) and {horse(h['horse']) for h in ranking}==nms:
                rows=[dict(h,rank=i) for i,h in enumerate(ranking,1)]
                if j.get('state') in ('VALIDATED','READY') and r.get('complete_field') is True:native=('probability',)
        elif model=='B':
            for h in rows:h['rank']=h.get('historical_rank')
        process(model,k,rows,stamp(r.get('published_at') or r.get('scored_at') or j.get('generated_at')),path,r.get('race_type',''),native,native_only=True,version=r.get('model_version') or j.get('model_version') or '')
# Known daily specialist outputs, not top-two-only exports. Do not start new scoring jobs.
tasks=[
('stage107-model-g-paper.yml','stage107-paper-all-rankings.csv','G'),
('stage109-g3-paper.yml','stage109-paper-all-horses.csv',''),
('stage111b-g4-paper-fix.yml','stage111-paper-all-horses.csv',''),
('stage128-g5-paper.yml','stage128-g5-all-horses.csv',''),
('stage141-today-or-weight-paper.yml','stage141-today-all-runners.csv',''),
('stage147-daily-143-146.yml','stage146-today-all-runners.csv',''),
('stage150-d142-long-form-today.yml','stage150-d142-all-runners.csv',''),
('stage151-d142-core-form-or-weight-today.yml','stage151-d142-core-form-weight-all-runners.csv',''),
('stage152-best-roi-specialists-today.yml','stage152-strongest-roi-specialists-all-runners.csv','')]
for workflow,filename,default in tasks:
    try:
        runs=api(f'actions/workflows/{workflow}/runs?status=success&per_page=5').get('workflow_runs',[])
        recent=[r for r in runs if stamp(r['updated_at']) and stamp(r['updated_at'])>=now-D.timedelta(days=2)]
        if not recent:source_errors.append({'workflow':workflow,'status':'NO_RECENT_SUCCESSFUL_RUN'});continue
        found=False
        for run in recent[:2]:
            arts=api(f'actions/runs/{run["id"]}/artifacts?per_page=50').get('artifacts',[])
            for art in arts:
                if art.get('expired') or not 0<art.get('size_in_bytes',0)<30_000_000:continue
                dest=P.Path('stage225c-source')/str(art['id']);dest.mkdir(parents=True,exist_ok=True)
                ret=S.run(['gh','run','download',str(run['id']),'--repo',os.environ['GITHUB_REPOSITORY'],'--name',art['name'],'--dir',str(dest)],capture_output=True,timeout=100)
                if ret.returncode:continue
                files=list(dest.rglob(filename))
                if len(files)!=1:continue
                found=True;groups=C.defaultdict(list)
                with files[0].open(encoding='utf-8-sig',newline='') as f:
                    for r in csv.DictReader(f):
                        m=r.get('model') or default;k=key(r)
                        if m and k in fields:groups[m,k].append(r)
                for (m,k),rr in groups.items():
                    process(m,k,rr,stamp(art.get('created_at') or run['updated_at']),f'{workflow}:{run["id"]}/{art["id"]}',rr[0].get('race_type',''),('win_probability','model_win_probability') if m.startswith('G') else (),version=rr[0].get('model_version',''))
                break
        if not found:source_errors.append({'workflow':workflow,'status':'FULL_FIELD_ARTIFACT_NOT_FOUND'})
    except Exception as exc:source_errors.append({'workflow':workflow,'status':'SOURCE_ERROR','reason':str(exc)[:180]})
model_counts=C.Counter(r['model'] for r in results.values())
summary={'status':'STANDALONE_PROBABILITY_PREVIEW_NOT_LIVE','target_dates':sorted(days),'upcoming_races':len(fields),'models_with_estimates':dict(model_counts),'estimated_model_races':len(results),'estimated_runners':sum(r['field_size'] for r in results.values()),'audit_counts':dict(C.Counter(r['status'] for r in audit)),'source_issues':source_errors,'exact_version_calibrations':len(version_params),'limitations':['Only already available full-field pre-off evidence; no scoring run or model changes.','Model-specific calibration may only be supported for the route-specific historical sample.','No automatic substitution from another model.','Missing archived rankings and uncalibrated standalone versions are reported, not guessed.']}
(out/'all-model-probability-preview.json').write_text(json.dumps({'summary':summary,'races':list(results.values()),'audit':audit},indent=2)+'\n')
(out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2))
