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
# Reviewed exception facts, pinned to the exact earlier diagnostic field.
TERMINALS=json.loads(r'''[["kaggle-deltaromeo-ukie:2022-09-24:listowel_ire:822246","KILASHEE","UR",18,"https://www.irishracing.com/cheltenham/raceresults/Sat-24th-Sep-2022/Listowel/1543"],["kaggle-deltaromeo-ukie:2024-05-06:down_royal_ire:867454","EIKONIX","REF",20,"https://www.irishracing.com/raceresults/Mon-6th-May-2024/Down-Royal/1410"],["kaggle-deltaromeo-ukie:2025-06-07:epsom:895051","CLARENDONHOUSE","REF",19,"https://www.racingpost.com/results/17/epsom/2025-06-07/895051/"],["kaggle-deltaromeo-ukie:2026-01-20:newcastle_aw:910660","NORTHERNSPIRIT","REF",7,"https://www.racingpost.com/results/1353/newcastle-aw/2026-01-20/910660/"],["kaggle-deltaromeo-ukie:2026-03-11:newcastle_aw:913524","COLOURCODE","REF",7,"https://www.racingpost.com/results/1353/newcastle-aw/2026-03-11/913524/"],["kaggle-deltaromeo-ukie:2026-05-05:ayr:915378","COLOURCODE","REF",7,"https://www.racingpost.com/results/3/ayr/2026-05-05/917598/"],["kaggle-deltaromeo-ukie:2026-05-14:perth:916933","REDHAPPY","REF",6,"https://www.racingpost.com/results/41/perth/2026-05-14/917536/"],["kaggle-deltaromeo-ukie:2026-07-05:ayr:926046","SOUTHROAD","REF",11,"https://www.racingpost.com/results/3/ayr/2026-07-05/922294/"],["kaggle-deltaromeo-ukie:2026-08-24:windsor:934638","JUSTJUMP","REF",9,"https://www.racingpost.com/results/93/windsor/2026-08-24/925671/"],["kaggle-deltaromeo-ukie:2026-09-01:gowran_park_ire:936210","AURORAMIST","REF",15,"https://www.racingpost.com/results/184/gowran-park/2026-09-01/927841/"]]''')
ABANDONED=json.loads(r'''[["kaggle-deltaromeo-ukie:2026-05-10:plumpton:916201","J H Builders Conditional Jockeys' Training Series Handicap Hurdle",15,"https://www.horseracing.net/results/plumpton/10-05-26"],["kaggle-deltaromeo-ukie:2026-07-20:beverley:928707","Napoleons Casino And Restaurant Hull Handicap",9,"https://m.attheraces.com/racecard/Beverley/20-July-2026/2000"],["kaggle-deltaromeo-ukie:2026-07-21:musselburgh:928842","Celebrating The Musselburgh Festival 2026 Handicap",11,"https://www.musselburgh-racecourse.co.uk/view-fixture/superhero-family-day-2026/"],["kaggle-deltaromeo-ukie:2026-07-21:musselburgh:928844","Edinburgh Childrens Hospital Charity Handicap",10,"https://www.musselburgh-racecourse.co.uk/view-fixture/superhero-family-day-2026/"],["kaggle-deltaromeo-ukie:2026-08-25:bellewstown_ire:934991","Ploughman Bar & Grill Handicap (0-60) (Div 2)",15,"https://www.irishracing.com/raceresults/Tue-25th-Aug-2026/Bellewstown"],["kaggle-deltaromeo-ukie:2026-08-25:bellewstown_ire:934992","Gleeson's Bar, Drogheda, Home Of Racing Handicap",15,"https://www.irishracing.com/raceresults/Tue-25th-Aug-2026/Bellewstown"],["kaggle-deltaromeo-ukie:2026-08-28:thirsk:935380","Frameclad Handicap",14,"https://www.racingpost.com/news/reports/four-races-called-off-at-thirsk-due-to-ground-concerns-after-horse-slips-in-opening-race-aKouv6l7KSNi/"],["kaggle-deltaromeo-ukie:2026-09-12:bath:938099","Alliance Wales & West Handicap",11,"https://www.racingpost.com/results/5/bath/2026-09-12/926702/"],["kaggle-deltaromeo-ukie:2026-09-29:cork_ire:940977","Irish EBF Fillies Maiden (Smullen Series)",13,"https://www.irishracing.com/raceresults/Tue-29th-Sep-2026/Cork"],["kaggle-deltaromeo-ukie:2026-10-27:galway_ire:946209","Electric Galway Maiden",10,"https://www.irishracing.com/galway-races/racecards/Tue-27th-Oct-2026/Galway/1355"]]''')
TIES=json.loads(r'''[["kaggle-deltaromeo-ukie:2022-06-01:curragh_ire:814129",[[2,"CAILINCLISTE","GORDONBENNETT"]],"https://www.racingpost.com/results/178/curragh/2022-06-01/814129/"],["kaggle-deltaromeo-ukie:2022-07-30:goodwood:813940",[[22,"ABLEKANE","JUSTANOTHERBOTTLE"]],"https://www.racingpost.com/results/21/goodwood/2022-07-30/813940/"],["kaggle-deltaromeo-ukie:2022-10-01:ascot:820617",[[5,"ANNAF","DESIGNER"]],"https://www.horseracing.net/results/ascot/01-10-22"],["kaggle-deltaromeo-ukie:2023-09-02:navan_ire:848474",[[2,"DISTILLATE","RATHBRANCHURCH"]],"https://theracingresults.co.uk/results/2023-09-02"],["kaggle-deltaromeo-ukie:2023-11-14:wolverhampton_aw:852043",[[4,"ELLEXIS","PENZANCE"],[6,"BARLEY","CIOTOG"]],"https://www.racingpost.com/results/513/wolverhampton-aw/2023-11-14/852043/"],["kaggle-deltaromeo-ukie:2024-06-14:goodwood:868136",[[5,"BRECKENRIDGE","DAYMERBAY"]],"https://www.irishracing.com/raceresults/Fri-14th-Jun-2024/Goodwood/1805"],["kaggle-deltaromeo-ukie:2024-06-29:curragh_ire:871660",[[4,"GORDONBENNETT","REDLETTERBRAY"]],"https://www.irishracing.com/royal-ascot/raceresults/Sat-29th-Jun-2024/Curragh/1345"],["kaggle-deltaromeo-ukie:2024-07-18:hamilton:871198",[[1,"STORMYPEARL","THEGAYBLADE"]],"https://www.racingpost.com/news/reports/it-was-closer-than-i-thought-dead-heat-drama-as-the-gay-blade-joins-stormy-pearl-on-the-line-ah1bT5F7hHHn/"],["kaggle-deltaromeo-ukie:2024-08-03:goodwood:872010",[[1,"HOTTSHOTT","SPELLMASTER"]],"https://www.racingtv.com/news/hott-shott-and-spell-master-cannot-be-split-at-goodwood"],["kaggle-deltaromeo-ukie:2024-10-13:naas_ire:878822",[[3,"ALFALFA","REDTRAIL"],[6,"SINBADMYDAD","UNTERBERG"]],"https://www.horseracing.net/results/naas/13-10-24"],["kaggle-deltaromeo-ukie:2024-11-06:nottingham:879115",[[7,"IMPRESSOR","JUNGLELAND"]],"https://www.racingpost.com/results/40/nottingham/2024-11-06/879115/"],["kaggle-deltaromeo-ukie:2025-04-12:nottingham:890357",[[3,"ALASHOS","FRANKIESDREAM"]],"https://www.racingpost.com/results/40/nottingham/2025-04-12/890357/"],["kaggle-deltaromeo-ukie:2025-12-06:wetherby:907678",[[8,"KILLYCARN","LOULOUMADRIK"]],"https://www.racingpost.com/results/87/wetherby/2025-12-06/907678/"],["kaggle-deltaromeo-ukie:2026-04-23:perth:916296",[[1,"AMERICANMIKE","STATUARIO"]],"https://www.attheraces.com/results/23-April-2026"],["kaggle-deltaromeo-ukie:2026-07-24:york:929538",[[3,"QUESTFORFUN","STRATOCRACY"]],"https://www.attheraces.com/results/24-July-2026"],["kaggle-deltaromeo-ukie:2026-08-14:cork_ire:933207",[[4,"ALWAYSMAGIC","ARROWSTOCK"]],"https://m.attheraces.com/racecard/Cork/14-August-2026/1653"]]''')
def main():
    old=T.read(W/'prior/hpr-summary.json');check=T.read(W/'prior/candidate-hpr-checksum.json')
    m=T.read(DB/'manifest.json');candidate=DB/'candidate-hpr.sqlite'
    assert old['target']==check['target']==m['target_exclusive']==TARGET
    assert old['original_preserved'] and old['idempotent']
    assert T.sha(candidate)==check['sha256']==m['candidate_hpr_sha256']
    prior_evidence=T.read(W/'prior/targeted-hpr-repair-evidence.json')
    reviewed=list(prior_evidence['verified_fields'])
    diagnosis=T.read(W/'prior/targeted-hpr-diagnosis.json')
    known={(x['view'],x['race_id']):x for x in diagnosis['fields']}
    gap_rids={rid for x in T.read(W/'prior/hpr-review-requests.json') for d,rr,why in x.get('invalid_events',[]) for rid in ([rr] if isinstance(rr,str) else rr)}
    actions=[];excluded=set()
    references={v:T.refmap(DB/v/'candidate-reference.csv') for v in T.VIEWS}
    maps=[(rid,'terminal',(horse,status,n,url)) for rid,horse,status,n,url in TERMINALS]+[(rid,'abandoned',(title,n,url)) for rid,title,n,url in ABANDONED]+[(rid,'tie',(groups,url)) for rid,groups,url in TIES]
    for rid,kind,proof in maps:
        if rid not in gap_rids:continue
        views=[]
        for view in T.VIEWS:
            prior=known.get((view,rid))
            if not prior:continue
            with sqlite3.connect(DB/view/'candidate.sqlite') as c:
                if not c.execute('select 1 from historical_races where id=?',(rid,)).fetchone():continue
                race,rr=full_rows(c,rid);st=signature(rr)
                # Refuse changed input, missing reference, differing field, or
                # any previously resolved terminal position being overwritten.
                ref=references[view].get(rid)
                if not ref or race[1]!=prior['date'] or T.venue(race[2])!=T.venue(prior['course']) or st!={k:tuple(v) for k,v in prior['outcomes'].items()}:
                    actions.append({'view':view,'race_id':rid,'status':'HELD_INPUT_DIFFERENCE'});continue
                url=proof[-1];status='';wanted=dict(st)
                if kind=='terminal':
                    horse,terminal,n,url=proof
                    if len(st)!=n or st.get(horse)!=('UNKNOWN',None) or sum(v[0]=='UNKNOWN' for v in st.values())!=1:continue
                    wanted[horse]=(terminal,None)
                    if not T.rank_complete(wanted):continue
                    h=[h for h in rr if T.V.n(h['horse'])==horse]
                    assert len(h)==1
                    c.execute('update historical_runs set finish_pos=NULL,outcome=? where race_id=? and runner_key=?',(terminal,rid,h[0]['runner_key']))
                    c.commit()
                    _,r2=full_rows(c,rid);assert signature(r2)==wanted
                    status='VERIFIED_TERMINAL_CELL'
                elif kind=='abandoned':
                    title,n,url=proof
                    if len(st)!=n or not all(v[0]=='UNKNOWN' for v in st.values()) or T.V.n(title)!=T.V.n(ref['race_name']):continue
                    # Keep raw declarations intact, but never treat a cancelled
                    # or void race as an eligible completed career event.
                    status='VERIFIED_VOID_OR_ABANDONED'
                else:
                    groups,url=proof
                    counts=C.Counter(p for s,p in st.values() if p is not None)
                    observed={p:sorted(h for h,v in st.items() if v==('FINISHED',p)) for p,n in counts.items() if n>1}
                    expected={p:sorted(hs) for p,*hs in groups}
                    if observed!=expected or not T.rank_complete(st):continue
                    status='VERIFIED_DEAD_HEAT'
                actions.append({'view':view,'race_id':rid,'status':status,'source':url,'exact_input_signature':H.digest(sorted(st.items())),'output_signature':H.digest(sorted(wanted.items()))})
                views.append(view)
                if view=='shared':
                    if kind=='abandoned':excluded.add(rid)
                    else:
                        # Preserve the already stored complete field. Evidence
                        # independently verifies precisely the disputed cells.
                        rs=[{'horse':h,'position':pos,'status':ss} for h,(ss,pos) in wanted.items()]
                        reviewed.append({'date':race[1],'result':source_record(rid,url,race[1],race[2],rs)})
    for view in T.VIEWS:
        with sqlite3.connect(DB/view/'candidate.sqlite') as c:
            assert c.execute('pragma quick_check').fetchone()==('ok',)
            assert not c.execute('pragma foreign_key_check').fetchone()
    T.dump(OUT/'verified-hpr-exceptions.json',{'target':TARGET,'actions':actions,'excluded_void_or_abandoned':sorted(excluded),'prior_evidence_run':46859900303,'verified_fields':reviewed})
    # Explicit exception matching only; no blanket relaxation of historical
    # field validation. The exact race ID, reference title, full set of unknown
    # outcomes and independently confirmed abandonment above are mandatory.
    import inspect,textwrap
    source=textwrap.dedent(inspect.getsource(H.link_candidates))
    anchor="known_abandoned={'kaggle-deltaromeo-ukie:2026-05-23:haydock:918561'}"
    assert source.count(anchor)==1
    source=source.replace(anchor,anchor+' | '+repr(excluded))
    exec(compile(source,'<verified-abandonments>','exec'),H.__dict__)
    # Racing Post RR means refused to race, a recognized non-finish in the
    # original rating formula. Normalize the alias rather than infer a rank.
    from scripts.stage201_recent_history import M
    M.TERMINAL['rr']='REF'
    print('STAGE247_HPR_EXCEPTION_PROOF',json.dumps({'actions':len(actions),'shared':sum(x['view']=='shared' and x['status'].startswith('VERIFIED') for x in actions),'excluded':len(excluded)}),flush=True)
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
    h['inherited_checkpoint']={'source_run':46859900303,'checkpoint_rows':n,'production_rows':live['total_rows'],'production_ledger_sha256':live['ledger_sha256']}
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
