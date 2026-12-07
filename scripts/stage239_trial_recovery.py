#!/usr/bin/env python3
"""One-day 30-Nov recovery trial. Evidence-first, checkpointable, never scores.
The separate frozen scoring adapter consumes only a READY manifest. External
HTTP/name matches are not evidence. Unhandled conflicts produce review requests.
"""
import argparse, collections as C, csv, datetime as D, hashlib, json, os, pathlib as P, shutil, sqlite3, sys, time
from zoneinfo import ZoneInfo
from scripts import stage201_recent_history as S, stage203_identity_recovery as E, stage203c_consolidated_history as V, stage203d_archive_recovery as A
from scripts import rhp_stage74_external_gap_recovery as PE
from scripts.rhp_runner_eligibility import active_runner
from scripts import rules_race_scope as Scope
import stage4_match_all_recurring_races as R
import import_historical_ukie as I

TARGET='2026-12-01'; PREV='2026-11-30'; BASE='2026-11-29'
DATA=P.Path('data'); W=P.Path('stage239-work'); DB=W/'restored'; REPORT=P.Path('stage239-output')
VIEWS=('shared','g5-stage167')
EVIDENCE=DATA/'stage239-trial-evidence-2026-12-01.json'
UTC=D.timezone.utc
def read(p,default=None):
    return json.loads(P.Path(p).read_text()) if P.Path(p).is_file() else default
def dump(p,z):
    p=P.Path(p);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(z,indent=2,sort_keys=True,default=str)+'\n')
def sha(p):
    with P.Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def digest(x):return V.digest(x)
def now():return D.datetime.now(UTC)
def off(x):return S.M.off(x)
def venue(x):return S.course(x)
def cardkey(x):return str(x.get('date'))[:10],venue(x.get('course')),off(x)
def identity(x):return E.card(x)
def refmap(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return {r['stage2_race_id']:r for r in csv.DictReader(f)}
def blank(x):return x is None or x==''
def states(rows):return {V.n(x['horse']):S.state(x) for x in rows if S.state(x)[0]!='NR'}
def rank_complete(st):
    p=sorted(n for s,n in st.values() if n is not None)
    return bool(p and all(s not in ('UNKNOWN','NR') for s,n in st.values()) and all(n==p.index(n)+1 for n in p))
def source_urls(e):
    from urllib.parse import urlparse
    allowed=('racingpost.com','sportinglife.com','irishracing.com','myracing.com','racingbrief.com','paddocksense.com','attheraces.com','timeform.com','pointtopoint.co.uk','p2p.ie','racingtv.com','thoroughbid.co.uk','tattersalls.com','api.theracingapi.com','api.puntersedge.online')
    urls=e.get('sources',[])
    return bool(urls and all(isinstance(u,str) and urlparse(u).scheme=='https' and any((urlparse(u).hostname or '')==d or (urlparse(u).hostname or '').endswith('.'+d) for d in allowed) for u in urls))
def evidence():
    doc=read(EVIDENCE,{'schema':'stage239-evidence-v1','target':TARGET,'fields':[],'scope':[],'aliases':[],'people':[],'abandoned':[],'fixtures':[]})
    assert doc['schema']=='stage239-evidence-v1' and doc['target']==TARGET
    for cat in ('fields','scope','aliases','people','abandoned','fixtures'):
        for e in doc.get(cat,[]):
            assert source_urls(e) and e.get('verified_by') in ('external_review','provider_crosscheck'),('Unreviewed evidence',cat)
            assert e.get('date',TARGET)<=TARGET
    return doc
def grouped(rows,day):
    g=C.defaultdict(list)
    for r in rows:
        if r.get('date')==day and r.get('race_id') and off(r) is not None:g[cardkey(r)].append(r)
    return g
def card_snapshot():
    z=read(DATA/'racecards.json',{});rows=z.get('runners',[])
    stamp=D.datetime.fromisoformat(z['collected_at'].replace('Z','+00:00'))
    assert 0<=(now()-stamp).total_seconds()<3600,'STALE_CARD'
    target=grouped(rows,TARGET)
    # A card may disappear after its race; retain the complete Monday declaration census.
    archive=read(DATA/'racecards-archive.json',{}).get('runners',[])
    retained=read(DB/'trial-monday-cards.json',[]) if DB.is_dir() else []
    monday={}
    for row in [*retained,*archive,*rows]:
        if row.get('date')==PREV and row.get('race_id') and row.get('horse_id'):monday[(row['race_id'],row['horse_id'])]=row
    clocks={r['race_id']:r['race_time'] for r in rows if r.get('date')==PREV and r.get('race_id') and r.get('race_time')}
    monday=[{**r,'race_time':clocks.get(r['race_id'],r['race_time'])} for r in monday.values()]
    previous=grouped(monday,PREV)
    if DB.is_dir():dump(DB/'trial-monday-cards.json',monday)
    active=[r for g in target.values() for r in g if active_runner(r)]
    errors=[]
    if not target or not active:errors.append('AWAITING_TUESDAY_CARDS')
    if len({r.get('horse_id') for r in active})!=len(active):errors.append('DUPLICATE_ACTIVE_HORSE')
    for key,g in target.items():
        if len({r['race_id'] for r in g})!=1:errors.append(('CONFLICTING_RACE_ID',key))
        n={str(r.get('field_size') or '') for r in g};n={int(x) for x in n if x.isdigit() and int(x)>0}
        if n and (len(n)!=1 or next(iter(n)) not in (len(g),sum(active_runner(r) for r in g))):errors.append(('CARD_FIELD_SIZE',key,len(g),sorted(n)))
        if any(not r.get('horse_id') or not r.get('horse') for r in g):errors.append(('MISSING_ID',key))
    return z,active,target,previous,errors
def overlap(active,previous):
    out=[]
    prev=[r for g in previous.values() for r in g]
    for r in active:
        candidates=[p for p in prev if p.get('horse_id')==r.get('horse_id') or E.exact(r,p)]
        if candidates:
            exact=[p for p in candidates if E.exact(r,p)]
            out.append({'horse':r['horse'],'horse_id':r['horse_id'],'tuesday':cardkey(r),'monday':[{'key':cardkey(p),'race_id':p['race_id'],'name':p['horse'],'active':active_runner(p)} for p in exact],'status':'PENDING_SAME_DAY_RESULT' if len(exact)==1 else 'OVERLAP_IDENTITY_CONFLICT'})
    return out
def fetch_external(dates,cache):
    # Documented date API, bounded requests, Sydney date conversion; no arbitrary scraping.
    key=os.environ.get('PUNTERSEDGE_API_KEY','');errors=[];out=C.defaultdict(list)
    if not key:return out,[{'source':'PuntersEdge','error':'NO_CREDENTIAL'}]
    fetched={}
    for d in sorted(dates):
        for day in (d,(D.date.fromisoformat(d)+D.timedelta(days=1)).isoformat()):
            if day in fetched:continue
            if len(fetched)>=16:break
            old=cache.get(day)
            if old and day<PREV:rows=old
            else:
                rows,err=PE.get_date(key,day)
                if err:
                    errors.append({'date':day,'source':'PuntersEdge','error':err})
                    if err in ('HTTP_401','HTTP_402','HTTP_403','HTTP_429'):return out,errors
                    continue
                cache[day]=rows;time.sleep(1.2)
            fetched[day]=rows
        if len(fetched)>=16:break
    for batch in fetched.values():
        for r in batch:
            if r.get('country') not in ('GB','IE') or not PE.full_field(r) or r.get('status')!='final':continue
            q=PE.normalized_result(r)
            if q and rank_complete(states(q['runners'])):
                q['source']='verified PuntersEdge final results'
                q['external_verification']={'source':'PuntersEdge documented final full field','source_race_id':r.get('race_id'),'full_field_confirmed':True}
                out[q['date']].append(q)
    return out,errors
# Historical-results access is a persistent capability decision, not a date
# or worker retry decision. Both routes returned HTTP 401 in Stage250 batch 1
# (47822048783), after earlier access denials. Re-enable only by a reviewed code
# change following verified entitlement/access; no daily probe or env override.
HISTORICAL_RACING_API_ACCESS_VERIFIED = False

def fetch_racing_api(dates,active,review):
    if not HISTORICAL_RACING_API_ACCESS_VERIFIED:
        return C.defaultdict(list),[{'source':'The Racing API','error':'HISTORICAL_ACCESS_DISABLED_KNOWN_DENIAL','scope':'authenticated historical results and horse results'}]
    import requests
    user=os.environ.get('RACING_API_USERNAME');pw=os.environ.get('RACING_API_PASSWORD')
    found=C.defaultdict(list);errors=[];disabled=set();calls=0;access_denied=False
    if not user or not pw:return found,[{'source':'The Racing API','error':'NO_CREDENTIAL'}]
    session=requests.Session();session.auth=(user,pw)
    def get(path,params=None):
        nonlocal calls,access_denied
        family=path.split('/')[2]
        if access_denied or family in disabled or calls>=48:return None
        calls+=1
        try:
            q=session.get('https://api.theracingapi.com'+path,params=params,timeout=25)
            if q.status_code!=200:
                errors.append({'source':'The Racing API','endpoint':family,'http':q.status_code})
                if q.status_code in (401,402,403,406):access_denied=True
                if q.status_code==429 or 500<=q.status_code<=599:disabled.add(family)
                return None
            return q.json()
        except (requests.RequestException,ValueError) as e:
            errors.append({'source':'The Racing API','endpoint':family,'error':type(e).__name__});return None
    def rows(j):
        if isinstance(j,list):return j
        if isinstance(j,dict):
            for k in ('results','races','racecards'):
                if isinstance(j.get(k),list):return j[k]
        return []
    known={r['horse_id']:r for r in active};seen=set()
    def accept(r):
        if not isinstance(r,dict) or str(r.get('date') or '')[:10]>=TARGET:return
        actual=r.get('result') if isinstance(r.get('result'),dict) else r
        fact,why=E.full_race(actual,known)
        if not fact:return
        key=(fact['date'],fact['race_id'])
        if key in seen:return
        seen.add(key)
        q={**actual,'date':fact['date'],'status':'final','source':'The Racing API authenticated final result','result_classification_source':'stage71_archive_only_validated','external_verification':{'source_url':fact['source'],'full_field_confirmed':True}}
        if off(q) is not None:found[fact['date']].append(q)
    for d in sorted(dates,reverse=True)[:12]:
        for skip in range(0,250,50):
            rr=rows(get('/v1/results',{'start_date':d,'end_date':d,'limit':50,'skip':skip}))
            for r in rr:accept(r)
            if len(rr)<50:break
    needed={g['horse_id'] for review_rows in review.values() for g in review_gaps(review_rows)}
    for hid in sorted(needed)[:20]:
        rr=rows(get('/v1/horses/'+hid+'/results',{'end_date':PREV,'limit':50,'skip':0}))
        for r in rr:
            rid=r.get('race_id');d=str(r.get('date') or '')[:10]
            if str(rid).startswith('rac_') and d<TARGET and (d in dates or not E.expected(known[hid],TARGET)):
                full=get('/v1/results/'+str(rid))
                if full:accept(full)
    return found,errors
def external_field(e):
    # Reviewed field payload has exact explicit result rows, never guessed rankings.
    r=e['result'];assert str(r.get('date'))[:10]==e['date'] and r.get('status')=='final'
    assert R.region(r['course']) in ('GB','IRELAND') and off(r) is not None
    rr=r['runners'];assert len(rr)==len({V.n(h['horse']) for h in rr}) and all(S.state(h)[0]!='UNKNOWN' for h in rr)
    assert rank_complete(states(rr))
    return {**r,'source':'verified PuntersEdge final results' if r.get('source')=='verified PuntersEdge final results' else 'Stage239 externally reviewed result','external_verification':{'source_urls':e['sources'],'field_sha256':digest(r),'full_field_confirmed':True}}
def eligible_ref(r):
    return bool(r and Scope.classify(r.get('race_type'),r.get('race_name'),r.get('region_scope'))==Scope.RULES)
def audit(db,ref,active,overlaps,final,ev):
    hits,others=E.scan(db,active,TARGET);refs=refmap(ref)
    eligible=C.defaultdict(list);outside=C.defaultdict(list)
    for hid,rows in hits.items():
        for r in rows:
            rr=refs.get(r['race_id'])
            (eligible if eligible_ref(rr) else outside)[hid].append(r)
    review=E.classify(active,eligible,others,TARGET);over={r['horse_id']:r for r in overlaps}
    scopes={r['horse_id']:r for r in ev.get('scope',[])}
    for r in review:
        hid=r['horse_id'];ex=r['expected'];s=scopes.get(hid)
        dates={x['date'] for x in eligible[hid]}
        r['outside_events']=[{'date':x['date'],'course':x['course'],'race_id':x['race_id']} for x in outside[hid]]
        r['status']='VERIFIED_RULES_HISTORY'
        if hid in over and (not final or over[hid]['status'] in ('PENDING_SAME_DAY_RESULT','OVERLAP_IDENTITY_CONFLICT','RESULT_UNRESOLVED')):
            r['status']='PENDING_SAME_DAY_RESULT'
            # Earlier history still needs recovery if declared form/expected date predates Monday.
            if ex and ex<PREV and ex not in dates:r['status']='MISSING_EARLIER_FORM'
        elif ex and ex not in dates or r['known_no_history']:
            external=any(x['date']==ex and refs.get(x['race_id'],{}).get('region_scope','').upper()=='FRANCE' for x in outside[hid])
            if s and s.get('date')==ex and s.get('horse')==r['horse'] and s.get('classification') in ('POINT_TO_POINT_EXCLUDED','FRENCH_FORM_EXCLUDED') and s.get('earlier_rules_reviewed') is True:
                r['status']=s['classification'];r['scope_sources']=s['sources']
            elif external and s and s.get('earlier_rules_reviewed'):r['status']='FRENCH_FORM_EXCLUDED'
            else:r['status']='MISSING_FORM'
        elif r['possible_debut']:
            # Honest label; no claim that absence alone proves debut.
            r['status']='POSSIBLE_DEBUT'
        if final and hid in over and over[hid]['status']=='RAN_MONDAY' and PREV not in dates:r['status']='MISSING_MONDAY_START'
        r['eligible_latest']=max(dates,default=None);r['eligible_starts']=len({(x['date'],x['race_id']) for x in eligible[hid]})
    return review,eligible,others
def review_gaps(review):return [r for r in review if r['status'] in ('MISSING_FORM','MISSING_EARLIER_FORM','MISSING_MONDAY_START')]
def get_full(c,rid):
    race=c.execute('select * from historical_races where id=?',(rid,)).fetchone()
    return (list(race),[list(x) for x in c.execute('select * from historical_runs where race_id=? order by runner_key',(rid,))]) if race else None
def valid_field(data):
    race,runs,title,raw=data
    st={V.n(x[3]):V.st(x) for x in runs if V.st(x)[0]!='NR'}
    return bool(len(race)==9 and race[1]<TARGET and R.region(race[2]) in ('GB','IRELAND') and race[3] and race[4] and race[5] and race[6] and Scope.classify(race[3],title,R.region(race[2]))==Scope.RULES and len(st)==len(runs) and rank_complete(st) and all(all(x[i] for i in (2,9,10,17,18)) for x in runs) and len({x[2] for x in runs})==len(runs))
def merge_field(db,ref,data,verified=True):
    # Insert a complete exact field, or fill a uniquely matched partial field.
    # No destructive merge, no nonblank identity/outcome changes without exact evidence.
    if not verified or not valid_field(data):return 'HELD_INVALID_COMPLETE_FIELD'
    race,runs,title,raw=data;rid,d,co=race[:3];fields,ids=V.refs(ref);refs=refmap(ref);add=[]
    with sqlite3.connect(db) as c:
        c.execute('pragma foreign_keys=ON')
        other=[(r[0],r[1]) for r in c.execute('select id,course from historical_races where race_date=?',(d,)) if venue(r[1])==venue(co)]
        target={V.n(x[3]):x for x in runs}
        matches=[]
        for oldid,_ in other:
            old=get_full(c,oldid)
            if not old:continue
            oldrace,oldruns=old;active=[x for x in oldruns if V.st(x)[0]!='NR']
            names={V.n(x[3]) for x in active}
            if oldid==rid or names and names<=set(target) and all(E.exact(V.aid(x),V.aid(target[V.n(x[3])])) for x in active):matches.append((oldid,oldrace,oldruns))
        if not matches:
            status,ar=V.apply_one(c,data,ids)
            if ar:add.append(ar)
            c.commit();V.write_refs(ref,fields,add);return status
        if len(matches)!=1:return 'HELD_MULTIPLE_EXISTING_FIELDS'
        oldid,oldrace,oldruns=matches[0]
        if len({V.n(x[3]) for x in oldruns})!=len(oldruns):return 'HELD_DUPLICATE_HORSE'
        oldnames={V.n(x[3]):x for x in oldruns if V.st(x)[0]!='NR'}
        if not set(oldnames)<=set(target):return 'HELD_EXISTING_FIELD_OVERLAP'
        # Known course aliases and blank surface only; never overwrite contradictory facts.
        if any(not blank(oldrace[i]) and not blank(race[i]) and (venue(oldrace[i])!=venue(race[i]) if i==2 else str(oldrace[i])!=str(race[i])) for i in (1,2,3,4,5,6,7)):return 'HELD_RACE_METADATA_CONFLICT'
        for name,x in oldnames.items():
            y=target[name]
            if not E.exact(V.aid(x),V.aid(y)):return 'HELD_PEDIGREE_OR_ID_CONFLICT'
            if V.st(x)!=V.st(y) and V.st(x)[0]!='UNKNOWN':return 'HELD_OUTCOME_CONFLICT'
            if V.conflict(V.aid(x),V.aid(y)):return 'HELD_PEDIGREE_CONFLICT'
        rc=[x[1] for x in c.execute('pragma table_info(historical_races)')];uc=[x[1] for x in c.execute('pragma table_info(historical_runs)')]
        changes=0
        for i in range(3,8):
            if blank(oldrace[i]) and not blank(race[i]):
                c.execute('update historical_races set "'+rc[i]+'"=? where id=?',(race[i],oldid));changes+=1
        for name,y0 in target.items():
            y=list(y0);y[0]=oldid
            if name not in oldnames:
                if c.execute('select 1 from historical_runs where race_id=? and (runner_key=? or horse_source_id=?)',(oldid,y[1],y[2])).fetchone():c.rollback();return 'HELD_DUPLICATE_ID'
                other=c.execute('select 1 from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and r.id<>? and (u.horse_name_norm=? or u.horse_source_id=?)',(d,oldid,y[4],y[2])).fetchone()
                if other:c.rollback();return 'HELD_OTHER_EVENT_OVERLAP'
                c.execute('insert into historical_runs values('+','.join('?' for _ in uc)+')',y);changes+=1
            else:
                x=oldnames[name]
                for i in (2,9,10,11,12,13,14,15,16,17,18,19,20,21,22):
                    if blank(x[i]) and not blank(y[i]):
                        c.execute('update historical_runs set "'+uc[i]+'"=? where race_id=? and runner_key=?',(y[i],oldid,x[1]));changes+=1
                if V.st(x)[0]=='UNKNOWN' and V.st(y)[0]!='UNKNOWN':
                    c.execute('update historical_runs set finish_pos=?,outcome=? where race_id=? and runner_key=?',(y[7],y[8],oldid,x[1]));changes+=1
        if oldid not in ids:add.append(dict(stage2_race_id=oldid,date=d,course=oldrace[2],race_type=race[3],race_name=title,region_scope=R.region(oldrace[2]),source_race_id=raw));changes+=1
        assert c.execute('pragma quick_check').fetchone()[0]=='ok' and not c.execute('pragma foreign_key_check').fetchone()
        c.commit()
    V.write_refs(ref,fields,add)
    return 'REPAIRED_EXISTING_FIELD' if changes else 'ALREADY_PRESENT'
def exact_field_from_source(rid,groups,meta,r,active):
    # Independently corroborated complete result supports known-source repair, including
    # dead heats and explicitly verified nonfinishers. Unknown or contradictory rows held.
    race,md=V.merge_values(meta[rid]);by=A.source_field(groups,rid);actual={V.n(h['horse']):h for h in r['runners'] if S.state(h)[0]!='NR'}
    exp={k:S.state(v) for k,v in actual.items()}
    if md or set(by)!=set(exp) or not rank_complete(exp) or venue(race[2])!=venue(r['course']) or race[1]!=r['date']:return None
    for i,v in ((3,r.get('type') or r.get('race_type')),(4,r.get('surface')),(5,I.distance_f(r.get('dist_f') or r.get('distance_f'),'distance_f')),(6,r.get('going')),(7,r.get('class') or r.get('race_class')),(9,r.get('race_name'))):
        if blank(race[i]):race[i]=v
    runs=[]
    for name,vv in by.items():
        x,df=V.merge_values(vv,ignore=(7,8));h=actual[name]
        if df or any(V.st(v)[0]!='UNKNOWN' and V.st(v)!=exp[name] for v in vv) or any(V.conflict(V.aid(v),h) for v in vv):return None
        x[7],x[8]=exp[name][1],exp[name][0]
        for i,k in ((2,'horse_id'),(9,'trainer'),(10,'jockey'),(17,'sire'),(18,'dam')):
            if blank(x[i]):x[i]=h.get(k)
        for card in active:
            if E.exact(card,V.aid(x)):
                for i,k in ((2,'horse_id'),(17,'sire'),(18,'dam')):
                    if blank(x[i]):x[i]=card.get(k)
        if x[2] and str(x[1]).startswith('name:'):x[1]='id:'+str(x[2])
        runs.append(x)
    data=(race[:9],sorted(runs,key=lambda x:x[1]),race[9],race[10])
    return data if valid_field(data) else None
def enrich_identity(db,active,ev):
    known={r['horse_id']:r for r in active};count=0
    hits,others=E.scan(db,active,TARGET)
    with sqlite3.connect(db) as c:
        for hid,rows in hits.items():
            card=known[hid]
            for r in rows:
                if r['horse_id']!=hid or not E.exact(card,r):continue
                if not r['sire'] or not r['dam']:
                    s,d=r['sire'] or card.get('sire'),r['dam'] or card.get('dam')
                    if s and d:c.execute('update historical_runs set sire=?,dam=? where race_id=? and runner_key=?',(s,d,r['race_id'],r['runner_key']));count+=1
        for e in ev.get('aliases',[]):
            card=known.get(e['horse_id'])
            if not card or not all(V.n(card.get(k))==V.n(e.get(k)) and e.get(k) for k in ('horse','sire','dam')):continue
            # Explicit old source ID, old name and identical parents; dated event only.
            rows=c.execute('select u.race_id,u.runner_key,u.horse_name,u.horse_source_id,u.sire,u.dam from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and u.horse_source_id=?',(e['date'],e['old_id'])).fetchall()
            exact=[x for x in rows if all(V.n(a)==V.n(b) for a,b in zip((x[2],x[4],x[5]),(e['old_name'],e['sire'],e['dam'])))]
            if len(exact)!=1:continue
            rid,rk,*_=exact[0]
            if c.execute('select 1 from historical_runs where race_id=? and runner_key<>? and horse_source_id=?',(rid,rk,card['horse_id'])).fetchone():continue
            c.execute('update historical_runs set horse_name=?,horse_name_norm=?,horse_source_id=? where race_id=? and runner_key=?',(card['horse'],I.normname(card['horse']),card['horse_id'],rid,rk));count+=1
        assert c.execute('pragma quick_check').fetchone()[0]=='ok';c.commit()
    return count
def mirror(source_db,source_ref,db,ref,gaps,active):
    if not gaps:return []
    wanted={r['horse_id']:r for r in gaps};cards=[r for r in active if r['horse_id'] in wanted]
    hits,_=E.scan(source_db,cards,TARGET);sr=refmap(source_ref);dec=[]
    with sqlite3.connect(source_db) as c:
        for rid in sorted({e['race_id'] for h,events in hits.items() for e in events if e['date']==wanted[h]['expected']}):
            m=sr.get(rid);f=get_full(c,rid)
            if not eligible_ref(m) or not f:continue
            race,runs=f;data=(race,[x for x in runs if V.st(x)[0]!='NR'],m.get('race_name'),m.get('source_race_id'))
            dec.append({'race_id':rid,'status':merge_field(db,ref,data)})
    return dec
def repair_existing_verified_field(db,ref,result):
    # Apply independently verified outcome/metadata repairs only to a unique
    # exact complete field. This covers HPR blockers even when form is already
    # present and Kaggle download or provider pedigree is unavailable.
    d=result['date'];co=result['course'];by={V.n(h['horse']):h for h in result['runners'] if S.state(h)[0]!='NR'}
    exp={k:S.state(h) for k,h in by.items()}
    if not rank_complete(exp):return 'HELD_INVALID_REVIEW_FIELD'
    with sqlite3.connect(db) as c:
        candidates=[]
        for rid,cname in c.execute('select id,course from historical_races where race_date=?',(d,)):
            if venue(cname)!=venue(co):continue
            race,runs=get_full(c,rid);old={V.n(x[3]):x for x in runs if V.st(x)[0]!='NR'}
            if len(old)!=len([x for x in runs if V.st(x)[0]!='NR']) or set(old)!=set(by):continue
            if any(V.st(x)[0]!='UNKNOWN' and V.st(x)!=exp[k] for k,x in old.items()):continue
            if any(V.conflict(V.aid(x),by[k]) for k,x in old.items()):continue
            candidates.append((rid,race,old))
        if not candidates:return 'NO_EXISTING_EXACT_FIELD'
        if len(candidates)!=1:return 'HELD_AMBIGUOUS_EXISTING_FIELD'
        rid,race,old=candidates[0];changed=0
        for k,x in old.items():
            h=by[k]
            if V.st(x)[0]=='UNKNOWN':
                c.execute('update historical_runs set finish_pos=?,outcome=? where race_id=? and runner_key=?',(exp[k][1],exp[k][0],rid,x[1]));changed+=1
            if E.exact(V.aid(x),E.card(h)):
                for column,i,field in (('sire',17,'sire'),('dam',18,'dam'),('horse_source_id',2,'horse_id')):
                    if blank(x[i]) and h.get(field):
                        c.execute('update historical_runs set '+column+'=? where race_id=? and runner_key=?',(h[field],rid,x[1]));changed+=1
        metadata=(('race_type',3,result.get('type') or result.get('race_type')),('surface',4,result.get('surface')),('going',6,result.get('going')))
        cols={r[1] for r in c.execute('pragma table_info(historical_races)')}
        for column,i,value in metadata:
            if column in cols and blank(race[i]) and value:
                c.execute('update historical_races set '+column+'=? where id=?',(value,rid));changed+=1
        assert c.execute('pragma quick_check').fetchone()[0]=='ok' and not c.execute('pragma foreign_key_check').fetchone()
        c.commit()
    return 'REPAIRED_EXACT_EXISTING_FIELD' if changed else 'ALREADY_PRESENT'
def recover_fields(active,review_by_view,external,ev,cutoff):
    dates={r['expected'] for g in review_by_view.values() for r in review_gaps(g) if r.get('expected') and r['expected']<TARGET}
    dates|={e['date'] for e in ev.get('fields',[]) if e['date']<TARGET}
    dates|={d for d in read(DB/'trial-state.json',{}).get('hpr_retry_dates',[]) if BASE>=d}
    dates={d for d in dates if d and d<cutoff}
    out=[];requests=[]
    if not dates:return out,requests
    source=None
    try:
        import kagglehub
        source=P.Path(kagglehub.dataset_download('deltaromeo/horse-racing-results-ukireland-2015-2025/versions/134'))
        groups,meta=V.load_source(source,dates)
    except Exception as e:
        groups,meta={},{};requests.append({'stage':'PINNED_KAGGLE','error':type(e).__name__})
    rich=V.archives(DATA,dates)
    candidates=C.defaultdict(list)
    # Run exact existing-field repairs independently of pinned-source availability.
    for d in sorted(dates):
        for r in [*external.get(d,[]),*(external_field(e) for e in ev.get('fields',[]) if e['date']==d)]:
            for v in VIEWS:
                status=repair_existing_verified_field(DB/v/'candidate.sqlite',DB/v/'candidate-reference.csv',r)
                if status not in ('NO_EXISTING_EXACT_FIELD','ALREADY_PRESENT'):out.append({'view':v,'date':d,'course':r['course'],'status':status})
    for d in dates:
        rows=[*external.get(d,[]),*(r for r,af in rich.get(d,[])),*(external_field(e) for e in ev.get('fields',[]) if e['date']==d)]
        for rid,variants in groups.items():
            if meta[rid][0][1]!=d:continue
            # Candidate must contain an exact currently missing target or a reviewed full-field correction.
            by=A.source_field(groups,rid)
            relevant=[r for r in active if any(E.exact(r,V.aid(x)) for x in by.get(V.n(r['horse']),[])) and any(g['horse_id']==r['horse_id'] and g['expected']==d for vv in review_by_view.values() for g in review_gaps(vv))]
            matching=[r for r in rows if venue(r.get('course'))==venue(meta[rid][0][2]) and set(states(r['runners']))==set(by)]
            if not relevant and not matching:continue
            for r in matching:
                data=exact_field_from_source(rid,groups,meta,r,active)
                if data:candidates[rid].append(data)
            if relevant and not candidates[rid]:
                opt,why=A.options(rid,groups,meta,DATA)
                if opt and valid_field(opt[1]):candidates[rid].append(opt[1])
                else:
                    # An empty options error list means no eligible complete
                    # archive/public anchor was found, not successful recovery.
                    reasons=list(why or [])
                    if opt and not valid_field(opt[1]):reasons.append('CORROBORATED_FIELD_FAILED_VALIDATION')
                    if matching:reasons.append('MATCHING_EXTERNAL_FIELD_FAILED_EXACT_VALIDATION')
                    if not reasons:reasons.append('NO_CORROBORATING_COMPLETE_FIELD_OR_DECLARATION_ANCHOR')
                    requests.append({'stage':'ARCHIVE_OR_SOURCE','race_id':rid,'date':d,'course':meta[rid][0][2],'horses':[r['horse'] for r in relevant],'reasons':reasons})
        for r in rows:
            # Rich exact actual provider field, no invented metadata.
            data,why=V.build_archive(r,{V.n(h['horse']):h for h in r.get('runners',[])},{})
            if data and valid_field(data) and any(E.exact(card,V.aid(x)) and E.expected(card,TARGET)==d for card in active for x in data[1]):candidates[data[0][0]].append(data)
    # No selected horse/date may silently disappear from the repair report.
    for view,review_rows in review_by_view.items():
        for g in review_gaps(review_rows):
            day=g.get('expected')
            if day not in dates:continue
            horse=g.get('horse')
            card=next((x for x in active if x['horse_id']==g['horse_id']),None)
            if not card:continue
            matches=[rid for rid in groups if meta[rid][0][1]==day and any(E.exact(card,V.aid(x)) for x in A.source_field(groups,rid).get(V.n(horse),[]))]
            if not matches and not any(E.exact(card,h) for r in external.get(day,[]) for h in r.get('runners',[])):
                requests.append({'stage':'EXACT_SCOPE_OR_SOURCE_REVIEW','view':view,'date':day,'horse_id':g['horse_id'],'horses':[horse],'reasons':['NO_EXACT_ELIGIBLE_HISTORICAL_FIELD_CHECK_OVERSEAS_P2P_OR_IDENTITY']})
    for rid,options in candidates.items():
        unique={digest(x):x for x in options}
        if not unique:continue
        if len(unique)!=1:requests.append({'race_id':rid,'stage':'CONFLICTING_CORROBORATED_FIELDS'});continue
        data=next(iter(unique.values()))
        for view in VIEWS:
            out.append({'view':view,'race_id':rid,'status':merge_field(DB/view/'candidate.sqlite',DB/view/'candidate-reference.csv',data)})
    return out,requests
def monday_results(previous,external,ev):
    archived=read(DATA/'racing-results'/(PREV+'.json'),{'date':PREV,'results':[]})
    known=[*archived.get('results',[]),*read(DB/'trial-verified-monday.json',{}).get('results',[])]; reviewed=[external_field(e) for e in ev.get('fields',[]) if e['date']==PREV]
    candidates=[*known,*external.get(PREV,[]),*reviewed]
    final=[];held=[];outcomes={};used=set()
    for k,g in sorted(previous.items()):
        names={V.n(r['horse']):r for r in g}
        opts=[];cancel=[]
        for r in candidates:
            rk=cardkey(r)
            if rk[:2]!=k[:2] or rk[2] is None or abs(rk[2]-k[2])>12:continue
            if r.get('status')=='abandoned' and (r in known or r.get('external_verification')):cancel.append(r);continue
            if r.get('status')!='final' or not (S.trusted(r) or r in reviewed):continue
            rr=r.get('runners',[]);by={V.n(h['horse']):h for h in rr}
            if len(by)!=len(rr) or not set(by)<=set(names) or not rank_complete(states(rr)):continue
            missing=set(names)-set(by)
            if any(active_runner(names[n]) for n in missing):continue
            if any(S.state(h)[0]=='UNKNOWN' for h in rr):continue
            opts.append(r)
        if len({digest(sorted(states(r['runners']).items())) for r in opts})>1:
            held.append({'key':k,'reason':'CONFLICTING_FINAL_RESULTS'});continue
        if opts and cancel:
            held.append({'key':k,'reason':'FINAL_AND_ABANDONED_CONFLICT'});continue
        if opts:
            r=max(opts,key=lambda x:sum(bool(h.get('trainer'))+bool(h.get('jockey')) for h in x['runners']))
            r={**r,'source':'verified PuntersEdge final results' if r.get('source')=='verified PuntersEdge final results' else r.get('source'),'date':PREV}
            # For the existing ingestion helper, a manually reviewed full field has explicit provenance.
            if r in reviewed or r.get('source')=='Stage239 externally reviewed result':
                r['result_classification_source']='stage71_archive_only_validated'
            sig=(venue(r['course']),off(r),digest(sorted(states(r['runners']).items())))
            if sig in used:held.append({'key':k,'reason':'SAME_RESULT_MATCHED_TWICE'});continue
            used.add(sig)
            final.append(r);by={V.n(h['horse']):h for h in r['runners']}
            for n,p in names.items():outcomes[p['horse_id']]=S.state(by[n])[0] if n in by else 'NR'
        elif cancel or any(e['date']==PREV and venue(e['course'])==k[1] and off({'off':e['time']})==k[2] for e in ev.get('abandoned',[])):
            for p in g:outcomes[p['horse_id']]='ABANDONED'
        else:held.append({'key':k,'reason':'AWAITING_VERIFIED_COMPLETE_FINAL_OR_ABANDONMENT','horses':[r['horse'] for r in g]})
    return final,held,outcomes
def scoped_ingest(final,ev,day):
    root=W/'scoped';root.mkdir(parents=True,exist_ok=True)
    for name in ('racecards.json','racecards-archive.json','stage178-history-evidence','stage201-history'):
        src=DATA/name;dst=root/name
        if src.is_file():shutil.copy2(src,dst)
        elif src.is_dir():shutil.copytree(src,dst,dirs_exist_ok=True)
    (root/'racing-results').mkdir(exist_ok=True)
    for p in (DATA/'racing-results').glob('????-??-??.json'):
        if p.stem<day and p.stem!=PREV:shutil.copy2(p,root/'racing-results'/p.name)
    if final is not None:dump(root/'racing-results'/(PREV+'.json'),{'date':PREV,'results':final})
    results=S.build(root,day);dump(REPORT/'recent-ingestion-build.json',results)
    out={}
    for view in VIEWS:
        db=DB/view/'candidate.sqlite';ref=DB/view/'candidate-reference.csv'
        with sqlite3.connect(db) as c:latest=c.execute('select max(race_date) from historical_races').fetchone()[0]
        if latest>=day:
            out[view]=[{'status':'PREVIOUS_FINAL_CHECKPOINT_RETAINED','through':latest}]
        else:out[view]=S.append(db,ref,day,root=root)
    return out
def selftest():
    assert rank_complete({'a':('FINISHED',1),'b':('FINISHED',2),'c':('FINISHED',2),'d':('FINISHED',4),'e':('REF',None)})
    assert not rank_complete({'a':('FINISHED',1),'b':('FINISHED',2),'c':('FINISHED',2),'d':('FINISHED',3)})
    assert not rank_complete({'a':('FINISHED',1),'b':('UNKNOWN',None)})
    assert not eligible_ref({'region_scope':'FRANCE','race_name':'Flat'})
    assert not eligible_ref({'region_scope':'GB','race_name':'Point-to-Point'})
    assert eligible_ref({'region_scope':'IRELAND','race_name':'Maiden Hurdle'})
    print('STAGE239_RECOVERY_SELFTEST_PASS')
def run():
    REPORT.mkdir(exist_ok=True);ev=evidence()
    z,active,target,previous,errors=card_snapshot()
    ov=overlap(active,previous)
    state={'schema':'stage239-state-v1','target':TARGET,'prior_day':PREV,'card_collected_at':z['collected_at'],'active_runners':len(active),'races':len(target),'monday_declared_races':len(previous),'card_errors':errors,'overlap':ov,'status':'RECOVERY_IN_PROGRESS','score_ready':False}
    if errors or not previous:
        state['status']='AWAITING_CARDS_OR_CARD_REPAIR';dump(REPORT/'state.json',state);return
    old=read(DB/'trial-state.json',{})
    initial={v:(sha(DB/v/'candidate.sqlite'),sha(DB/v/'candidate-reference.csv')) for v in VIEWS}
    # Monday fields are not eligible to ingest until EVERY declared race is terminal.
    pre={v:audit(DB/v/'candidate.sqlite',DB/v/'candidate-reference.csv',active,ov,False,ev)[0] for v in VIEWS}
    dates={r['expected'] for rr in pre.values() for r in review_gaps(rr) if r.get('expected') and r['expected']<PREV}
    cache=read(W/'external-cache.json',{})
    last_off=max(D.datetime.fromisoformat(r['race_time'].replace('Z','+00:00')) for g in previous.values() for r in g)
    after_last=now()>last_off
    if after_last:dates.add(PREV)
    dates|={d for d in old.get('hpr_retry_dates',[]) if d<TARGET}
    ext,ext_errors=fetch_external(dates,cache)
    official,official_errors=fetch_racing_api(dates,active,pre)
    for d,rr in official.items():ext[d].extend(rr)
    ext_errors+=official_errors
    finals,held,outcomes=monday_results(previous,ext,ev) if after_last else ([],[{'reason':'MONDAY_RACING_IN_PROGRESS','last_off':last_off.isoformat()}],{})
    all_final=after_last and not held
    for r in ov:
        if all_final and r['status']!='OVERLAP_IDENTITY_CONFLICT':
            s=outcomes.get(r['horse_id'])
            r['status']='RAN_MONDAY' if s and s not in ('NR','ABANDONED','UNKNOWN') else 'VERIFIED_MONDAY_NONSTARTER' if s in ('NR','ABANDONED') else 'RESULT_UNRESOLVED'
    # Prevent stale last_run=old value after a verified Monday start from driving recovery.
    first=read(DB/'trial-tuesday-initial.json',{})
    for r in active:first.setdefault(r['horse_id'],{'last_run':r.get('last_run'),'expected':E.expected(r,TARGET)})
    dump(DB/'trial-tuesday-initial.json',first)
    effective=[]
    for r in active:
        card=dict(r);o=outcomes.get(r['horse_id'])
        if all_final and o not in (None,'NR','ABANDONED','UNKNOWN'):card['last_run']=1
        elif all_final and o in ('NR','ABANDONED') and E.expected(r,TARGET)==PREV:
            prior=first[r['horse_id']]
            if prior.get('expected') and prior['expected']<PREV:card['last_run']=prior['last_run']
        effective.append(card)
    # Earlier historical recovery excludes Monday unless full terminal census is verified.
    cutoff=TARGET if all_final else PREV
    ingest=scoped_ingest(finals if all_final else None,ev,cutoff)
    actions=[]
    for v in VIEWS:actions.append({'view':v,'identity_repairs':enrich_identity(DB/v/'candidate.sqlite',effective,ev)})
    review={v:audit(DB/v/'candidate.sqlite',DB/v/'candidate-reference.csv',effective,ov,all_final,ev)[0] for v in VIEWS}
    for v,o in ((VIEWS[0],VIEWS[1]),(VIEWS[1],VIEWS[0])):
        actions+=mirror(DB/o/'candidate.sqlite',DB/o/'candidate-reference.csv',DB/v/'candidate.sqlite',DB/v/'candidate-reference.csv',review_gaps(review[v]),effective)
    review={v:audit(DB/v/'candidate.sqlite',DB/v/'candidate-reference.csv',effective,ov,all_final,ev)[0] for v in VIEWS}
    dec,requests=recover_fields(effective,review,ext,ev,cutoff);actions+=dec
    review={v:audit(DB/v/'candidate.sqlite',DB/v/'candidate-reference.csv',effective,ov,all_final,ev)[0] for v in VIEWS}
    # Complete exact Monday field and outcome verification in each view.
    expected={(venue(r['course']),V.n(h['horse'])):S.state(h) for r in finals for h in r['runners'] if S.state(h)[0]!='NR'} if all_final else {}
    monday={}
    for v in VIEWS:
        db=DB/v/'candidate.sqlite';ref=DB/v/'candidate-reference.csv'
        with sqlite3.connect(db) as c:
            assert c.execute('pragma quick_check').fetchone()[0]=='ok' and not c.execute('pragma foreign_key_check').fetchone()
            rows=c.execute('select r.course,u.horse_name,u.finish_pos,u.outcome from historical_races r join historical_runs u on r.id=u.race_id where r.race_date=?',(PREV,)).fetchall()
            actual=C.defaultdict(list)
            for co,h,p,s in rows:
                st=S.state({'position':p,'status':s})
                if st[0]!='NR':actual[(venue(co),V.n(h))].append(st)
        mismatches=[{'course':k[0],'horse_norm':k[1],'expected':st,'actual':actual.get(k,[])} for k,st in expected.items() if actual.get(k)!=[st]]
        extra=[k for k in actual if k not in expected] if all_final else []
        monday[v]={'expected':len(expected),'matched':len(expected)-len(mismatches),'mismatches':mismatches,'extra':extra,'complete':all_final and not mismatches and not extra}
        dump(REPORT/(v+'-form-review.json'),review[v])
    gaps={v:review_gaps(rr) for v,rr in review.items()}
    for v,rr in gaps.items():
        for r in rr:requests.append({'view':v,'horse':r['horse'],'horse_id':r['horse_id'],'date':r['expected'],'reason':r['status'],'unmatched_same_name_events':r['unmatched_same_name_events'],'action':'Verify exact dated Rules field or scope, pedigree and aliases; provide reviewed structured evidence','links':['https://www.racingpost.com/results/'+str(r['expected'])+'/','https://www.sportinglife.com/racing/results/'+str(r['expected'])]})
    state.update(status='FORM_READY' if all_final and all(x['complete'] for x in monday.values()) and not any(gaps.values()) and all(x['status'] in ('RAN_MONDAY','VERIFIED_MONDAY_NONSTARTER') for x in ov) else 'AWAITING_RESULTS' if not all_final else 'TARGETED_RECOVERY_REQUIRED',overlap=ov,monday_final_races=len(finals),monday_pending=held,monday=monday,form_gaps={v:len(g) for v,g in gaps.items()},form_status={v:dict(C.Counter(r['status'] for r in rr)) for v,rr in review.items()},actions=actions,external_errors=ext_errors)
    state['history_changed']=any(initial[v]!=(sha(DB/v/'candidate.sqlite'),sha(DB/v/'candidate-reference.csv')) for v in VIEWS)
    state['hpr_retry_dates']=old.get('hpr_retry_dates',[])
    state['card_census_scope']='Fresh paginated provider cards plus retained Monday archive; independent fixture census is not asserted unless reviewed fixture evidence is available.'
    dump(REPORT/'review-requests.json',requests);dump(REPORT/'state.json',state);dump(DB/'trial-state.json',state)
    # Score the actual latest verified Tuesday identities; retain raw declarations for audit.
    dump(W/'effective-cards.json',{**z,'runners':[r for r in z['runners'] if r['date']!=TARGET]+effective})
    if all_final:
        dump(W/'verified-monday.json',{'date':PREV,'results':finals})
        dump(DB/'trial-verified-monday.json',{'date':PREV,'results':finals})
    print('STAGE239_STATE',json.dumps({k:v for k,v in state.items() if k not in ('actions','overlap','monday_pending','monday')},default=str),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--self-test',action='store_true');args=p.parse_args()
    selftest() if args.self_test else run()
