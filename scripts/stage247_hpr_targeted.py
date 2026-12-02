"""Independent, targeted HPR repair. Never publish production or score races."""
import collections as C, csv, datetime as D, json, os, pathlib as P, re, shutil, sqlite3, sys, time
from urllib.parse import urljoin,urlparse
from scripts import stage247_priority as Priority,stage247_controller as Controller
from scripts import stage239_trial_hpr as H
T=Priority.T
W,DB,OUT,DATA=T.W,T.DB,T.REPORT,T.DATA
TARGET=T.TARGET
# Two fully reviewed result tables, explicit competition ranks, source race IDs.
MANUAL=[
 ("kaggle-deltaromeo-ukie:2025-08-22:york:899927","https://www.racingpost.com/results/107/york/2025-08-22/899927/","2025-08-22","York",[(1,"Cape Flora"),(2,"Akecheta"),(2,"Blessed Star"),(4,"Zgharta"),(5,"Jujubella"),(6,"Brielle"),(7,"Bint Al Daar"),(8,"Power Of Destiny"),(9,"Callisto Dream"),(10,"Ciara Pearl"),(11,"Wonder Star"),(12,"Fiver Friday"),(13,"Roarin' Success")]),
 ("kaggle-deltaromeo-ukie:2026-03-30:kempton_aw:914469","https://www.racingpost.com/results/1079/kempton-aw/2026-03-30/914469/","2026-03-30","Kempton (AW)",[(1,"Cospicua"),(2,"Salkadan"),(3,"Montu"),(4,"Kindly Queen"),(5,"Darn Hot Dame"),(6,"Wedonttellthetruth"),(6,"Blackisthenewblack"),(8,"Jambearee"),(9,"Moon Is Up"),(10,"Private Project"),(11,"Rum Diamond")])
]
def rows(posnames):
    return [{'horse':name,'position':pos if isinstance(pos,int) else None,'status':'FINISHED' if isinstance(pos,int) else pos} for pos,name in posnames]
def signature(rr):
    return {T.V.n(h['horse']):H.result(h) for h in rr if H.result(h)[0]!='NR'}
def full_rows(c,rid):
    race,rr=T.get_full(c,rid)
    cols=[x[1] for x in c.execute('pragma table_info(historical_runs)')]
    assert {'horse_name','finish_pos','outcome','runner_key'}<=set(cols)
    out=[dict(zip(cols,x)) for x in rr]
    return race,[dict(x,horse=x['horse_name']) for x in out]
def source_record(rid,url,date,course,rr):
    return {'date':date,'course':course,'status':'final','race_id':rid,'runners':rr,'source':'Stage247AK independently corroborated historical field','result_classification_source':'stage71_archive_only_validated','external_verification':{'source_url':url,'full_field_confirmed':True}}
def web_fields(requested,records,errors):
    # Public results only, no login, no workarounds for denied access. Discover
    # actual race links from date index rather than guessing course identifiers.
    import requests
    from bs4 import BeautifulSoup
    session=requests.Session()
    session.headers.update({'User-Agent':'Racing history validation/1.0','Accept':'text/html'})
    stopped=False
    def get(url):
        nonlocal stopped
        if stopped:return None
        try:
            r=session.get(url,timeout=(6,15))
            if r.status_code in (401,403,429):
                stopped=True;errors.append({'source':'Racing Post public results','http':r.status_code,'status':'ROUTE_STOPPED'});return None
            if r.status_code!=200:
                errors.append({'source':'Racing Post public results','http':r.status_code,'url':url});return None
            if urlparse(r.url).hostname not in ('www.racingpost.com','racingpost.com'):return None
            return BeautifulSoup(r.text,'html.parser')
        except requests.RequestException as e:
            errors.append({'source':'Racing Post public results','url':url,'error':type(e).__name__});return None
    bydate=C.defaultdict(list)
    for rid,info in requested.items():
        if rid.startswith('kaggle-deltaromeo-ukie:') and rid.rsplit(':',1)[-1].isdigit():
            bydate[info['date']].append(rid)
    for date,ids in sorted(bydate.items(),reverse=True):
        if stopped:break
        remaining=[rid for rid in ids if not records.get(rid)]
        if not remaining:continue
        page=get('https://www.racingpost.com/results/'+date+'/')
        if not page:continue
        links=C.defaultdict(set)
        for a in page.select('a[href]'):
            u=urljoin('https://www.racingpost.com',a['href']).split('?')[0]
            m=re.fullmatch(r'/results/\d+/[^/]+/'+re.escape(date)+r'/(\d+)/?',urlparse(u).path)
            if m and urlparse(u).hostname=='www.racingpost.com':links[m.group(1)].add(u.rstrip('/')+'/')
        for rid in remaining:
            if stopped:break
            opts=links[rid.rsplit(':',1)[-1]]
            if len(opts)!=1:continue
            url=next(iter(opts));page2=get(url)
            if not page2:continue
            # Only a true table with unique horse links and an explicit finish
            # cell is accepted. Require the displayed starter count as well.
            for table in page2.select('table'):
                got=[];malformed=False
                for tr in table.select('tr'):
                    a=tr.select('a[href*="/profile/horse/"]')
                    if not a:continue
                    cells=tr.find_all('td',recursive=False)
                    names={x.get_text(' ',strip=True) for x in a if x.get_text(' ',strip=True)}
                    if not cells or len(names)!=1:malformed=True;break
                    poscell=cells[0]
                    # Strip draw, distance and responsive duplicate markup
                    # only by accepting the explicit position prefix.
                    text=poscell.get_text(' ',strip=True)
                    match=re.match(r'^\s*(\d+|PU|UR|BD|RO|REF|DQ|SU|CO|F|NR)\b',text,re.I)
                    if not match:malformed=True;break
                    token=match.group(1).upper();value=int(token) if token.isdigit() else token
                    got.append((value,next(iter(names))))
                if malformed or len(got)<2:continue
                rr=rows(got);st=signature(rr)
                if len(st)!=sum(H.result(h)[0]!='NR' for h in rr) or not T.rank_complete(st):continue
                counts={int(x) for x in re.findall(r'\b(\d+)\s+ran\b',page2.get_text(' ',strip=True),re.I)}
                if counts!={len(st)}:continue
                info=requested[rid]
                records[rid].append(source_record(rid,url,date,info['course'],rr));break
            time.sleep(.5)
        time.sleep(.5)
    session.close()
def main():
    old= T.read(W/'prior/hpr-summary.json');check=T.read(W/'prior/candidate-hpr-checksum.json')
    m=T.read(DB/'manifest.json');candidate=DB/'candidate-hpr.sqlite'
    assert old['target']==check['target']==m['target_exclusive']==TARGET
    assert old['original_preserved'] and old['idempotent']
    assert T.sha(candidate)==check['sha256']==m['candidate_hpr_sha256']
    requests=T.read(W/'prior/hpr-review-requests.json')
    assert requests and all(x['stage']=='HPR' and x['view'] in T.VIEWS for x in requests)
    ids={x['horse_id'] for x in requests}
    gap_rids={rid for x in requests for d,rr,why in x.get('invalid_events',[]) for rid in ([rr] if isinstance(rr,str) else rr)}
    assert ids and gap_rids
    requested={};initial=[]
    for view in T.VIEWS:
        refs=T.refmap(DB/view/'candidate-reference.csv')
        with sqlite3.connect(DB/view/'candidate.sqlite') as c:
            for rid in sorted(gap_rids):
                if not c.execute('select 1 from historical_races where id=?',(rid,)).fetchone():continue
                race,rr=full_rows(c,rid);st=signature(rr);ref=refs.get(rid)
                info={'race_id':rid,'date':race[1],'course':race[2],'outcomes':st,'reference':ref}
                if view=='shared':requested[rid]=info
                initial.append({'view':view,**info,'rank_complete':T.rank_complete(st),'unknown':[k for k,v in st.items() if v[0]=='UNKNOWN']})
    T.dump(OUT/'targeted-hpr-diagnosis.json',{'target':TARGET,'horses':len(ids),'requested_races':len(gap_rids),'fields':initial})
    records=C.defaultdict(list);errors=[];dates={x['date'] for x in requested.values()}
    ev=T.evidence()
    for rid,url,d,co,pp in MANUAL:
        if rid in requested:records[rid].append(source_record(rid,url,d,co,rows(pp)))
    # Existing verified archives and reviewed external evidence first.
    bydate=C.defaultdict(list)
    for d in dates:
        bydate[d].extend(r for r in T.read(DATA/'racing-results'/(d+'.json'),{}).get('results',[]) if T.S.trusted(r))
    for e in ev.get('fields',[]):
        if e['date'] in dates:bydate[e['date']].append(T.external_field(e))
    def compatible(r,info):
        if r.get('date')!=info['date'] or T.venue(r.get('course'))!=T.venue(info['course']):return False
        rr=r.get('runners',[]);s=signature(rr);o=info['outcomes']
        return len(s)==sum(H.result(h)[0]!='NR' for h in rr) and set(s)==set(o) and T.rank_complete(s) and all(v[0]=='UNKNOWN' or v==s[k] for k,v in o.items())
    for rid,info in requested.items():
        for r in bydate[info['date']]:
            if compatible(r,info):records[rid].append(r)
    print('STAGE247AK_ARCHIVE_MATCHES',sum(bool(records[rid]) for rid in requested),'of',len(requested),flush=True)
    # Use the authorized results API, bounded to the most recent unresolved
    # dates. Respect any plan/rate error and avoid interfering with cards.
    remaining=sorted({info['date'] for rid,info in requested.items() if not records[rid]},reverse=True)
    for i in range(0,min(len(remaining),16),8):
        ext,errs=T.fetch_external(remaining[i:i+8],{})
        errors+=errs
        for rid,info in requested.items():
            for r in ext.get(info['date'],[]):
                if compatible(r,info):records[rid].append(r)
        if any(str(e.get('error')) in ('HTTP_401','HTTP_402','HTTP_403','HTTP_429') for e in errs):break
    web_fields(requested,records,errors)
    reviewed=[];actions=[]
    for rid,info in requested.items():
        matches=[r for r in records[rid] if compatible(r,info)]
        if not matches:
            actions.append({'race_id':rid,'status':'NO_EXACT_CORROBORATION'});continue
        sigs={H.digest(sorted(signature(r['runners']).items())) for r in matches}
        if len(sigs)!=1:
            actions.append({'race_id':rid,'status':'CONFLICTING_INDEPENDENT_RESULTS'});continue
        result=matches[0]
        # An independently matched field can establish a tie, or fill explicit
        # unknown outcome cells. No known position or pedigree is overwritten.
        for view in T.VIEWS:
            db=DB/view/'candidate.sqlite';ref=DB/view/'candidate-reference.csv'
            with sqlite3.connect(db) as c:
                if not c.execute('select 1 from historical_races where id=?',(rid,)).fetchone():continue
                race,rr=full_rows(c,rid);current={'date':race[1],'course':race[2],'outcomes':signature(rr)}
                if not compatible(result,current):
                    actions.append({'view':view,'race_id':rid,'status':'VIEW_FIELD_CONFLICT'});continue
                wanted=signature(result['runners'])
                for h in rr:
                    key=T.V.n(h['horse'])
                    if key not in wanted:continue
                    if H.result(h)[0]=='UNKNOWN':
                        st,pos=wanted[key]
                        c.execute('update historical_runs set finish_pos=?,outcome=? where race_id=? and runner_key=?',(pos,st,rid,h['runner_key']))
                c.commit()
                _,rr2=full_rows(c,rid)
                assert signature(rr2)==wanted
                assert c.execute('pragma quick_check').fetchone()==('ok',)
                assert not c.execute('pragma foreign_key_check').fetchone()
                actions.append({'view':view,'race_id':rid,'status':'EXACT_FIELD_CORROBORATED','signature':H.digest(sorted(wanted.items())),'sources':[r.get('external_verification',{}) for r in matches]})
        reviewed.append({'date':info['date'],'result':result})
    T.dump(OUT/'targeted-hpr-repair-evidence.json',{'target':TARGET,'actions':actions,'provider_errors':errors,'verified_fields':reviewed})
    print('STAGE247AK_CORROBORATED',len(reviewed),'of',len(requested),flush=True)
    # Reuse the already audited form and people evidence, but rerun the fresh
    # form audit after any local historical changes. No full history ingestion.
    Priority.resume_form()
    status=T.read(OUT/'state.json')
    assert status['status']=='FORM_READY' and not any(status['form_gaps'].values())
    # Restore the saved candidate, proving it preserves the live ledger before
    # running the unmodified HPR formula and normal link/coverage checks.
    live=T.read(DATA/'hpr/shards/manifest.json')
    verified_live=W/'hpr-live-readback.sqlite'
    restore=H.Store.restore
    orig=restore(DATA/'hpr/shards',verified_live)
    assert orig['ledger_sha256']==live['ledger_sha256'] and orig['total_rows']==live['total_rows']
    with H.Store.read_db(candidate) as c:
        n,ledger=H.Store.ledger(c)
        assert n==old['new_rows'] and not c.execute('select 1 from hpr_ratings where race_date>=? limit 1',(TARGET,)).fetchone()
        c.execute('attach database ? as live',(str(verified_live.resolve()),))
        assert not c.execute(f'SELECT {H.Store.FIELDS} FROM live.hpr_ratings EXCEPT SELECT {H.Store.FIELDS} FROM main.hpr_ratings LIMIT 1').fetchone(),'LIVE_HPR_CHANGED'
        c.execute('detach database live')
    def checkpoint_restore(directory,destination,legacy=None):
        if P.Path(destination).resolve()==H.LEDGER.resolve():
            shutil.copy2(candidate,destination)
            assert T.sha(destination)==check['sha256']
            return {'mode':'verified_checkpoint','total_rows':n,'ledger_sha256':ledger}
        return restore(directory,destination,legacy)
    oldev=H.evidence;oldterminal=H.terminal_for_hpr
    # Retain exact previously verified tie proof from Tuesday's baseline.
    ties=T.read(W/'baseline/verified-tie-fields.json',{})
    with sqlite3.connect(DB/'shared/candidate.sqlite') as c:
        for e in ties.get('shared',[]):
            f=T.get_full(c,e['race_id'])
            assert f and T.V.digest(f)==e['field_sha256']
            reviewed.append({'date':e['date'],'result':{'course':e['course'],'runners':[{'horse':x[3],'position':T.V.st(x)[1],'status':T.V.st(x)[0]} for x in f[1]]}})
    H.evidence=lambda:{**oldev(),'fields':oldev().get('fields',[])+reviewed}
    H.H.UNFINISHED.update({'co','dq','su'})
    H.terminal_for_hpr=lambda st:{'CO':'co','DQ':'dq','SU':'su'}.get(st,oldterminal(st))
    H.Store.restore=checkpoint_restore
    try:H.main()
    finally:H.Store.restore=restore;H.evidence=oldev;H.terminal_for_hpr=oldterminal
    h=T.read(OUT/'hpr-summary.json')
    h['replay_base_ledger_sha256']=h['old_ledger_sha256']
    h['inherited_checkpoint']={'source_run':46855324266,'checkpoint_rows':n,'production_rows':live['total_rows'],'production_ledger_sha256':live['ledger_sha256']}
    h['old_ledger_sha256']=live['ledger_sha256']
    T.dump(OUT/'hpr-summary.json',h)
    shutil.copy2(H.CAND,candidate)
    T.dump(OUT/'candidate-hpr-checksum.json',{'target':TARGET,'sha256':T.sha(candidate)})
    # Person stats were already verified; this job does not overwrite or rebuild
    # those outputs. The later scoring flow must revalidate them as usual.
    person=T.read(W/'prior/person-summary.json')
    assert person['people_ready'] and not person['coverage_requests']
    T.dump(OUT/'person-summary.json',person)
    status.update(status='HPR_TARGETED_READY' if h['status']=='HPR_READY' else 'HPR_TARGETED_PARTIAL',score_ready=False,hpr=h,people=person)
    T.dump(OUT/'state.json',status)
    print('STAGE247AK_HPR_TARGETED',json.dumps({'previous_gaps':old['views'],'current_gaps':h['views'],'corroborated':len(reviewed),'production_changed':False}),flush=True)
if __name__=='__main__':main()
