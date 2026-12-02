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
    # Exact dated final identities from the last person-review artifact.
    people=json.loads(r'''[{"date":"2026-11-18","key":"2026-11-18|dundalk|17:40|kingsgesture","horse":"Kings Gesture","position":"13","outcome":"FINISHED","trainer":"Michael Paul Ryan","jockey":"Rory Mulligan","verified_by":"external_review","sources":["https://www.racingpost.com/results/1138/dundalk-aw/2026-11-18/933390/"],"review_note":"Actual final-result identity, not stale declared rider. Exact date, course, off, horse and finishing position from Stage247 person-review request."},{"date":"2026-11-19","key":"2026-11-19|warwick|15:17|mightyharmony","horse":"Mighty Harmony","position":"7","outcome":"FINISHED","trainer":"Henry Daly","jockey":"Stan Sheppard","verified_by":"external_review","sources":["https://www.racingpost.com/results/85/warwick/2026-11-19/931570/"],"review_note":"Actual final-result identity, not stale declared rider. Exact date, course, off, horse and finishing position from Stage247 person-review request."},{"date":"2026-11-19","key":"2026-11-19|thurles|13:15|minellaemperor","horse":"Minella Emperor","position":"1","outcome":"FINISHED","trainer":"Emmet Mullins","jockey":"Conor Smithers","verified_by":"external_review","sources":["https://www.racingpost.com/results/198/thurles/2026-11-19/933393/"],"review_note":"Actual final-result identity, not stale declared rider. Exact date, course, off, horse and finishing position from Stage247 person-review request."},{"date":"2026-11-20","key":"2026-11-20|catterick|13:43|jeteye","horse":"Jeteye","position":"1","outcome":"FINISHED","trainer":"Sam England","jockey":"Jonathan England","verified_by":"external_review","sources":["https://www.racingpost.com/results/10/catterick/2026-11-20/931580/","https://www.racingtv.com/results/2026-11-20/catterick-bridge/1343"],"review_note":"Actual final-result identity, not stale declared rider. Exact date, course, off, horse and finishing position from Stage247 person-review request."},{"date":"2026-11-20","key":"2026-11-20|dundalk|20:15|doctorgrace","horse":"Doctor Grace","position":"3","outcome":"FINISHED","trainer":"Adrian McGuinness","jockey":"Camillus Byrne","verified_by":"external_review","sources":["https://www.racingpost.com/results/1138/dundalk-aw/2026-11-20/933544/"],"review_note":"Actual final-result identity, not stale declared rider. Exact date, course, off, horse and finishing position from Stage247 person-review request."},{"date":"2026-12-01","key":"2026-12-01|clonmel|11:50|thestags","horse":"The Stags","position":"1","outcome":"FINISHED","trainer":"Gordon Elliott","jockey":"Paddy Cleary","verified_by":"external_review","sources":["https://www.racingpost.com/results/177/clonmel/2026-12-01/934422/","https://www.racingtv.com/results/2026-12-01/clonmel/1150"],"review_note":"Actual final-result identity, not stale declared rider. Exact date, course, off, horse and finishing position from Stage247 person-review request."},{"date":"2026-12-01","key":"2026-12-01|clonmel|12:20|convincing","horse":"Convincing","position":"8","outcome":"FINISHED","trainer":"Ciaran Murphy","jockey":"Josh Williamson","verified_by":"external_review","sources":["https://www.racingpost.com/results/177/clonmel/2026-12-01/934423/"],"review_note":"Actual final-result identity, not stale declared rider. Exact date, course, off, horse and finishing position from Stage247 person-review request."},{"date":"2026-12-01","key":"2026-12-01|clonmel|15:00|dannythechamp","horse":"Danny The Champ","position":"12","outcome":"FINISHED","trainer":"John C McConnell","jockey":"Josh Williamson","verified_by":"external_review","sources":["https://www.racingpost.com/results/177/clonmel/2026-12-01/934427/","https://www.irishracing.com/raceresults/Tue-1st-Dec-2026/Clonmel/1500"],"review_note":"Actual final-result identity, not stale declared rider. Exact date, course, off, horse and finishing position from Stage247 person-review request."},{"date":"2026-12-01","key":"2026-12-01|clonmel|15:35|somethingnoble","horse":"Something Noble","position":"6","outcome":"FINISHED","trainer":"Ciaran Murphy","jockey":"Josh Williamson","verified_by":"external_review","sources":["https://www.racingpost.com/results/177/clonmel/2026-12-01/934428/"],"review_note":"Actual final-result identity, not stale declared rider. Exact date, course, off, horse and finishing position from Stage247 person-review request."},{"date":"2026-12-01","key":"2026-12-01|kempton|14:09|kingida","horse":"King Ida","position":"1","outcome":"FINISHED","trainer":"John & Thady Gosden","jockey":"Billy Loughnane","verified_by":"external_review","sources":["https://www.racingpost.com/results/1079/kempton-aw/2026-12-01/932852/"],"review_note":"Actual final-result identity, not stale declared rider. Exact date, course, off, horse and finishing position from Stage247 person-review request."}]''')
    for e in people:
        assert e['date']<TARGET
        same=[x for x in src['people'] if x['key']==e['key']]
        assert all((x['trainer'],x['jockey'],str(x['position']))==(e['trainer'],e['jockey'],e['position']) for x in same),('CONFLICTING_PERSON_EVIDENCE',e['key'])
        if not same:src['people'].append(e)
    dump(DATA/('stage247-evidence-'+TARGET+'.json'),src)
    # The HPR auditor must recognize the stronger independently verified debut
    # classification. Never accept mere possible debut or manufacture HPR.
    hp=P.Path('scripts/stage239_trial_hpr.py');hs=hp.read_text()
    old="(not expected and f['status'] in ('POSSIBLE_DEBUT','POINT_TO_POINT_EXCLUDED','FRENCH_FORM_EXCLUDED'))"
    new="(not expected and not actual and f['status'] in ('VERIFIED_DEBUTANT','POINT_TO_POINT_EXCLUDED','FRENCH_FORM_EXCLUDED') and not f.get('eligible_starts') and not bad.get(k) and not r.get('existing_v0',0))"
    assert hs.count(old)==1
    hs=hs.replace(old,new);compile(hs,str(hp),'exec');hp.write_text(hs)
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
        if not ((D.date.fromisoformat(PREV)-D.timedelta(days=13)).isoformat()<=e['date']<=PREV):continue
        k=(e['date'],F.course_key(e['course']),F.off_key(e['time']))
        if k not in keys:
            z['races'].append({'day':e['date'],'course':e['course'],'time':e['time'],'disposition':'ABANDONED','source':e['sources'][0],'sources':e['sources']});keys.add(k)
    dump(p,z)
    # Restore the already reviewed 30-Nov final field to the local people
    # archive only when the exact original declaration and outcomes agree.
    ev=T.evidence()
    prior=[e for e in ev['fields'] if e['date']=='2026-11-30' and T.venue(e['result']['course'])=='wolverhampton' and T.off(e['result'])==1230]
    assert len(prior)==1
    race=T.external_field(prior[0])
    actual=json.loads(r'''[["Moon Over The Sea",1,"Tony Carroll","Darragh O'Sullivan"],["Six Blue",2,"Richard Phillips","Callum Hutchinson"],["Shielas Well",3,"Ian Williams","Ryan Kavanagh"],["Celebrating Ethel",4,"Tony Carroll","Myla Coppins"],["Man Is King",5,"David Flood","Olivia Haines"],["Arlecchino's Rex",6,"Mark Usher","Jason Watson"],["Squiffy",7,"Heather Main","Luke Morris"],["Gert Lush",8,"Roger Teal","Joe Leavy"],["Fozzy Osbourne",9,"Grace Harris","Darragh Keenan"],["Louie The Legend",10,"Shaun Lycett","Gina Mangan"],["City Escape",11,"Nikki Evans","Kieran O'Neill"],["Private Officer",12,"Adrian Wintle","George Wood"],["Montpellier Green",null,null,null]]''')
    by={T.V.n(h[0]):h for h in actual}
    assert len(by)==len(actual)==len(race['runners'])==13
    assert {T.V.n(h['horse']) for h in race['runners']}==set(by)
    for h in race['runners']:
        a=by[T.V.n(h['horse'])]
        assert T.S.state(h)==(('FINISHED',a[1]) if a[1] is not None else ('NR',None))
        if a[1] is not None:
            h.update(trainer=a[2],jockey=a[3])
    race['result_classification_source']='stage71_archive_only_validated'
    race['external_verification']['source_urls'].append('https://www.racingpost.com/results/513/wolverhampton-aw/2026-11-30/932856/')
    race['external_verification']['field_sha256']=T.digest({k:v for k,v in race.items() if k!='external_verification'})
    archive=DATA/'racing-results/2026-11-30.json';doc=read(archive,{'date':'2026-11-30','results':[]})
    same=[r for r in doc['results'] if T.cardkey(r)==T.cardkey(race)]
    assert len(same)<=1 and (not same or T.states(same[0]['runners'])==T.states(race['runners'])), 'PRIOR_FIELD_CONFLICT'
    # Existing verified result has exact original declaration proof in the
    # prior evidence. Do not remove any other archive race or change a rank.
    doc['results']=[r for r in doc['results'] if T.cardkey(r)!=T.cardkey(race)]+[race]
    dump(archive,doc)
    dump(OUT/'prior-person-coverage-proof.json',{'race':T.cardkey(race),'source':race['external_verification'],'finishers':12,'nonrunners':1})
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
    # Tuesday's scoring run failed after its feature gate; the independently
    # verified HPR checkpoint was never published. A smaller live ledger is
    # not grounds to discard those verified revisions. Prove the checkpoint
    # is exactly the approved candidate and a strict append-only superset of
    # the current live ledger before using it as Wednesday's replay source.
    restore_original=H.Store.restore
    inherited=None
    if live['ledger_sha256']!=sha0 and live.get('total_rows',0)<baseline['new_rows']:
        candidate=DB/'candidate-hpr.sqlite'
        check=read(W/'baseline/candidate-hpr-checksum.json')
        manifest=read(DB/'manifest.json')
        assert baseline['target']==PREV and baseline['status']=='HPR_READY' and baseline['original_preserved'] and baseline['idempotent']
        assert all(v['gaps']==0 for v in baseline['views'].values())
        assert check['target']==PREV and sha(candidate)==check['sha256']==manifest['candidate_hpr_sha256']
        assert live['ledger_sha256']==baseline['old_ledger_sha256'] and live['total_rows']==baseline['old_rows']
        verified_live=W/'hpr-production-readback.sqlite'
        restored=restore_original(DATA/'hpr/shards',verified_live)
        assert (restored['total_rows'],restored['ledger_sha256'])==(live['total_rows'],live['ledger_sha256'])
        with H.Store.read_db(candidate) as c:
            n,ledger=H.Store.ledger(c)
            assert n==baseline['new_rows'] and ledger==sha0 and n>live['total_rows']
            assert not c.execute('select 1 from hpr_ratings where race_date>=? limit 1',(PREV,)).fetchone()
            c.execute('attach database ? as live',(str(verified_live.resolve()),))
            assert not c.execute(f'SELECT {H.Store.FIELDS} FROM live.hpr_ratings EXCEPT SELECT {H.Store.FIELDS} FROM main.hpr_ratings LIMIT 1').fetchone(),'LIVE_HPR_ROW_NOT_PRESERVED'
            assert not c.execute('SELECT key,value FROM live.hpr_metadata EXCEPT SELECT key,value FROM main.hpr_metadata LIMIT 1').fetchone(),'LIVE_HPR_METADATA_NOT_PRESERVED'
            c.execute('detach database live')
        inherited={'source_run':46535248873,'candidate_sha256':check['sha256'],'checkpoint_rows':n,'checkpoint_ledger_sha256':ledger,'production_rows':live['total_rows'],'production_ledger_sha256':live['ledger_sha256'],'all_production_rows_preserved':True}
        dump(OUT/'hpr-source-proof.json',inherited)
        def verified_restore(directory,destination,legacy=None):
            if P.Path(directory).resolve()==(DATA/'hpr/shards').resolve() and P.Path(destination).resolve()==H.LEDGER.resolve():
                shutil.copy2(candidate,destination)
                assert sha(destination)==check['sha256']
                return {'mode':'independently_verified_checkpoint','total_rows':n,'ledger_sha256':ledger}
            return restore_original(directory,destination,legacy)
        H.Store.restore=verified_restore
    try:
        H.main()
    finally:
        H.Store.restore=restore_original
    h=read(OUT/'hpr-summary.json')
    if inherited:
        assert h['old_ledger_sha256']==inherited['checkpoint_ledger_sha256'] and h['old_rows']==inherited['checkpoint_rows']
        h['replay_base_ledger_sha256']=h['old_ledger_sha256']
        h['inherited_checkpoint']=inherited
        # The existing publication compare-and-swap must still check the real
        # live starting ledger, never the unpublished replay base.
        h['old_ledger_sha256']=inherited['production_ledger_sha256']
        dump(OUT/'hpr-summary.json',h)
    ready=person['people_ready'] and not person['coverage_requests'] and h['status']=='HPR_READY' and all(x['complete'] for x in s['monday'].values()) and all(x['status'] in ('RAN_MONDAY','VERIFIED_MONDAY_NONSTARTER') for x in s['overlap'])
    s.update(status='READY_FOR_SCORING' if ready else 'FEATURE_REVIEW_REQUIRED',score_ready=ready,hpr=h,people=person)
    dump(OUT/'state.json',s)
    shutil.copy2(W/'hpr-candidate.sqlite',DB/'candidate-hpr.sqlite')
    dump(OUT/'candidate-hpr-checksum.json',{'target':TARGET,'sha256':sha(DB/'candidate-hpr.sqlite')})
    output('ready',str(ready).lower())
    if ready:
        from scripts import stage239_trial_publish as Publish
        raw=read(DATA/'racecards.json');fp=Publish.fingerprint(raw)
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
