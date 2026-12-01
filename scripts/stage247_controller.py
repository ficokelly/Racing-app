#!/usr/bin/env python3
"""Stage247 Wednesday recovery controller. All writes are local until the existing
pre-off, stale-protected publication gate. Paper forecasts only."""
import os, json, pathlib as P, shutil, sqlite3, datetime as D, collections as C
from zoneinfo import ZoneInfo
W=P.Path('stage239-work'); DB=W/'restored'; OUT=P.Path('stage239-output'); DATA=P.Path('data')
TARGET=os.environ['TARGET_DAY']; PREV=(D.date.fromisoformat(TARGET)-D.timedelta(days=1)).isoformat()
BASE=(D.date.fromisoformat(TARGET)-D.timedelta(days=2)).isoformat()
def read(p,default=None):
    return json.loads(P.Path(p).read_text()) if P.Path(p).is_file() else default
def dump(p,z):
    p=P.Path(p);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(z,indent=2,sort_keys=True,default=str)+'\n')
def output(k,v):
    with open(os.environ['GITHUB_OUTPUT'],'a') as f:print(f'{k}={v}',file=f)
def sha(p):
    import hashlib
    with P.Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def configure():
    # Keep Stage239 source files intact in Git; adapt only this runner's copy.
    p=P.Path('scripts/stage239_trial_recovery.py');s=p.read_text()
    old="TARGET='2026-12-01'; PREV='2026-11-30'; BASE='2026-11-29'"
    assert s.count(old)==1
    s=s.replace(old,f"TARGET={TARGET!r}; PREV={PREV!r}; BASE={BASE!r}")
    s=s.replace("EVIDENCE=DATA/'stage239-trial-evidence-2026-12-01.json'","EVIDENCE=DATA/('stage247-evidence-'+TARGET+'.json')")
    # Only revisit reviewed historical fields on dates with outstanding form,
    # unless this is the initial baseline recovery. Keep HPR retry dates intact.
    needle="    dates|={e['date'] for e in ev.get('fields',[]) if e['date']<TARGET}"
    assert s.count(needle)==1
    s=s.replace(needle,"    if not read(DB/'manifest.json',{}).get('target_exclusive')==TARGET or not read(DB/'trial-state.json',{}):\n    "+needle)
    compile(s,str(p),'exec');p.write_text(s)
    src=read(DATA/'stage239-trial-evidence-2026-12-01.json',{'schema':'stage239-evidence-v1','fields':[],'scope':[],'aliases':[],'people':[],'abandoned':[],'fixtures':[]})
    src['target']=TARGET
    extra=read(DATA/('stage247-evidence-'+TARGET+'.json'),{})
    for k in ('fields','scope','aliases','people','abandoned','fixtures'):
        rows=src.get(k,[])+extra.get(k,[])
        src[k]=list({json.dumps(x,sort_keys=True):x for x in rows}.values())
    dump(DATA/('stage247-evidence-'+TARGET+'.json'),src)
def poll():
    from scripts.rhp_runner_eligibility import active_runner
    z=read(DATA/'racecards.json',{});rr=[r for r in z.get('runners',[]) if r.get('date')==TARGET and active_runner(r)]
    s={'target':TARGET,'prior_day':PREV,'card_collected_at':z.get('collected_at'),'races':len({r['race_id'] for r in rr}),'active_runners':len(rr),'score_ready':False}
    if not rr:
        s['status']='AWAITING_PROVIDER_CARDS';dump(OUT/'state.json',s);output('proceed','false');return
    first=min(D.datetime.fromisoformat(r['race_time'].replace('Z','+00:00')) for r in rr)
    if first<=D.datetime.now(D.timezone.utc)+D.timedelta(minutes=10):
        s['status']='PRE_OFF_WINDOW_CLOSED';dump(OUT/'state.json',s);output('proceed','false');return
    s['status']='CARDS_AVAILABLE';dump(OUT/'state.json',s);output('proceed','true')
def normalized():
    from scripts import stage239_trial_recovery as T
    T.S.M.TERMINAL.update({'co':'CO','carriedout':'CO','carried':'CO'})
    return T
def restore():
    T=normalized()
    m=read(DB/'manifest.json');assert m==read(W/'evidence/manifest.json')
    assert m['target_exclusive'] in ('2026-12-01',TARGET)
    for v,meta in m['views'].items():
        assert sha(DB/v/'candidate.sqlite')==meta['database_sha256']
        assert sha(DB/v/'candidate-reference.csv')==meta['reference_sha256']
        with sqlite3.connect(DB/v/'candidate.sqlite') as c:
            assert c.execute('pragma quick_check').fetchone()==('ok',)
            assert c.execute('select max(race_date),count(*) from historical_races').fetchone()==(meta['through'],meta['races'])
            assert meta['through']<TARGET
    # Carry verified corrections forward, not yesterday's control state.
    if m['target_exclusive']!=TARGET:
        prev=read(DB/'trial-verified-monday.json',{})
        if prev.get('date')==BASE and prev.get('results'):
            p=DATA/'racing-results'/(BASE+'.json');old=read(p,{})
            extra=[r for r in old.get('results',[]) if r.get('status') in ('abandoned','superseded')]
            dump(p,{'date':BASE,'results':prev['results']+extra})
        for n in ('trial-verified-monday.json','trial-monday-cards.json','trial-tuesday-initial.json','trial-state.json'):
            (DB/n).unlink(missing_ok=True)
        m['target_exclusive']=TARGET;m['monday_census_sha256']=None;m['monday_final_sha256']=None
        dump(DB/'manifest.json',m)
        # Force a new checkpoint even if no historical rows changed.
        (W/'checkpoint-input-receipt.json').unlink(missing_ok=True)
    # Monday Southwell identity and verified fixture exceptions must survive fresh checkouts.
    proof=read(W/'baseline/southwell-coverage-proof.json',{})
    if proof.get('status')=='VERIFIED_LOCAL_COVERAGE_FIELD':
        r=proof['result'];assert T.V.digest(r)==proof['result_sha256']
        p=DATA/'racing-results'/('2026-11-28.json');z=read(p,{'date':'2026-11-28','results':[]})
        same=[x for x in z['results'] if T.cardkey(x)==T.cardkey(r)]
        assert len(same)<=1 and (not same or T.states(same[0]['runners'])==T.states(r['runners']))
        z['results']=[x for x in z['results'] if T.cardkey(x)!=T.cardkey(r)]+[r];dump(p,z)
    print('STAGE247_RESTORED',m['target_exclusive'],flush=True)
def recovery():
    T=normalized()
    # Competition ranking is valid for trusted final fields; preserve source and identity guards.
    old=T.S.final_field
    def final_field(r,day):
        rows=old(r,day)
        if rows is not None:return rows
        if not T.S.trusted(r) or str(r.get('date'))[:10]!=day or T.off(r) is None or T.R.region(r.get('course')) not in ('GB','IRELAND'):return None
        rr=r.get('runners',[]);names=[T.S.norm(x.get('horse')) for x in rr]
        if not names or not all(names) or len(set(names))!=len(names) or not T.rank_complete(T.states(rr)):return None
        return [x for x in rr if T.S.state(x)[0]!='NR']
    T.S.final_field=final_field
    # Historical endpoints returned 401 on three successive trial days.
    # Do not retry restricted endpoints; retain authorized PuntersEdge,
    # local archives, pinned source and independently reviewed evidence.
    def historical_route_disabled(dates,active,review):
        return C.defaultdict(list),[{'source':'The Racing API','status':'HISTORICAL_ROUTE_DISABLED','reason':'Repeated HTTP 401; use authorized alternative evidence routes'}]
    T.fetch_racing_api=historical_route_disabled
    T.run()
    s=read(OUT/'state.json')
    output('form_ready',str(s['status']=='FORM_READY').lower())
def features():
    T=normalized()
    from scripts import stage239_trial_people as People, stage239_trial_hpr as H
    s=read(OUT/'state.json');assert s['status']=='FORM_READY' and not any(s['form_gaps'].values())
    F=People.F;original=F.is_starter
    F.is_starter=lambda r:original(r) or (T.S.state(r)[0] in ('REF','SU','CO','DQ') and r.get('position') in (None,''))
    p=DATA/'rhp-stage72-race-exceptions.json';z=read(p,{'races':[]});keys={(e.get('day'),F.course_key(e.get('course')),F.off_key(e.get('time'))) for e in z['races']}
    for e in T.evidence()['abandoned']:
        if not (BASE<=e['date']<=PREV):continue
        k=(e['date'],F.course_key(e['course']),F.off_key(e['time']))
        if k not in keys:
            z['races'].append({'day':e['date'],'course':e['course'],'time':e['time'],'disposition':'ABANDONED','source':e['sources'][0],'sources':e['sources']});keys.add(k)
    dump(p,z)
    People.main()
    person=read(OUT/'person-summary.json')
    H.H.UNFINISHED.update({'co','dq','su'})
    old=H.terminal_for_hpr
    H.terminal_for_hpr=lambda st:{'CO':'co','DQ':'dq','SU':'su'}.get(st,old(st))
    fields=[]
    proof=read(W/'baseline/verified-tie-fields.json',{})
    with sqlite3.connect(DB/'shared/candidate.sqlite') as c:
        for e in proof.get('shared',[]):
            f=T.get_full(c,e['race_id'])
            assert f and T.V.digest(f)==e['field_sha256'],('Previously verified tie changed',e['race_id'])
            fields.append({'date':e['date'],'result':{'course':e['course'],'runners':[{'horse':x[3],'position':T.V.st(x)[1],'status':T.V.st(x)[0]} for x in f[1]]}})
    oldev=H.evidence;H.evidence=lambda:{**oldev(),'fields':oldev().get('fields',[])+fields}
    # Reuse the production HPR ledger only after Tuesday has finished publishing.
    baseline=read(W/'baseline/hpr-summary.json')
    live=read(DATA/'hpr/shards/manifest.json')
    with sqlite3.connect(DB/'candidate-hpr.sqlite') as c:
        _,sha0=H.Store.ledger(c)
    if live['ledger_sha256']!=sha0 and live.get('total_rows',0)<baseline['new_rows']:
        s.update(status='AWAITING_TUESDAY_HPR_PUBLICATION',score_ready=False,people=person);dump(OUT/'state.json',s);output('ready','false');return
    H.main()
    h=read(OUT/'hpr-summary.json')
    ready=person['people_ready'] and h['status']=='HPR_READY' and all(x['complete'] for x in s['monday'].values()) and all(x['status'] in ('RAN_MONDAY','VERIFIED_MONDAY_NONSTARTER') for x in s['overlap'])
    s.update(status='READY_FOR_SCORING' if ready else 'FEATURE_REVIEW_REQUIRED',score_ready=ready,hpr=h,people=person)
    dump(OUT/'state.json',s)
    shutil.copy2(W/'hpr-candidate.sqlite',DB/'candidate-hpr.sqlite')
    dump(OUT/'candidate-hpr-checksum.json',{'target':TARGET,'sha256':sha(DB/'candidate-hpr.sqlite')})
    output('ready',str(ready).lower())
    if ready:
        from scripts import stage239_trial_publish as P
        raw=read(DATA/'racecards.json');fp=P.fingerprint(raw)
        dump(W/'raw-cards.json',raw);dump(W/'card-fingerprints.json',fp)
        dump(W/'changes.json',{'prior_completed':False,'changed_races':sorted(fp),'removed_races':[],'fingerprints':fp})
        for name in ('data/racing-results/'+PREV+'.json','data/strike-rates.json','data/form-identity-cache.json','reports/stage32/form-rebuild-audit.json'):
            dest=W/'publish-inputs'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(name,dest)
def checkpoint():
    from scripts import stage239_trial_publish as P
    P.checkpoint()
    p=DB/'manifest.json';m=read(p);candidate=DB/'candidate-hpr.sqlite'
    if candidate.is_file():
        digest=sha(candidate)
        if m.get('candidate_hpr_sha256')!=digest:
            m['candidate_hpr_sha256']=digest;dump(p,m);dump(OUT/'checkpoint-manifest.json',m)
            (OUT/'checkpoint-receipt.json').unlink(missing_ok=True)
            output('save','true')
if __name__=='__main__':
    import sys
    {'configure':configure,'poll':poll,'restore':restore,'recover':recovery,'features':features,'checkpoint':checkpoint}[sys.argv[1]]()
