"""Recover only independently corroborated UK/Irish Rules fields into private Stage232A candidate."""
import collections as C, json, os, pathlib as P, sqlite3, hashlib
from scripts import stage203c_consolidated_history as V, stage203d_archive_recovery as A, stage203_identity_recovery as E, stage203j_domestic_recovery as J
from scripts import stage201_recent_history as S
from scripts.rhp_runner_eligibility import eligibility
import stage4_match_all_recurring_races as R

def typ(x):
    k=V.n(x).lower()
    return {'nationalhuntflat':'nhflat','nhf':'nhflat','bumper':'nhflat','steeplechase':'chase'}.get(k,k)
def safe_type(t,s):
    return typ(t)==typ(s['type']) and typ(t) in {'chase','hurdle','flat','nhflat'}
def audit(db,rows,target):
    h,o=E.scan(db,rows,target)
    return {r['horse_id']:r for r in E.classify(rows,h,o,target)}
def match_field(by,exp):
    return set(by)==set(exp) and all(V.st(x)==exp[k] or V.st(x)==('UNKNOWN',None) for k,x in by.items())
def main():
    assert typ('Chase')=='chase' and safe_type('Chase',{'type':'Chase'}) and safe_type('NH Flat',{'type':'NH Flat'}) and not safe_type('Point-to-point',{'type':'Chase'})
    w=P.Path('stage233b-work/restored'); out=P.Path('stage233b-report')
    root=P.Path('data');target=os.environ['ASKED_DATE']
    ev=json.loads((root/f'stage233a-external-evidence-{target}.json').read_text())
    assert ev['target']==target
    rows=[r for r in json.loads((root/'racecards.json').read_text())['runners'] if r['date']==target and eligibility(r)=='ACTIVE']
    cards={r['horse_id']:r for r in rows};assert rows and len(cards)==len(rows)
    db=w/'shared/candidate.sqlite';ref=w/'shared/candidate-reference.csv'
    before=audit(db,rows,target);decisions=[];approved=[]
    dates={s['date'] for s in ev['domestic']}
    for x in ev['additional_rules_history']:dates.update(d[0] for d in x['starts'])
    try:
        import kagglehub
        src=P.Path(kagglehub.dataset_download('deltaromeo/horse-racing-results-ukireland-2015-2025/versions/134'))
        groups,meta=V.load_source(src,dates);source_status='V134_LOADED'
    except Exception as exc:
        print('PINNED_SOURCE_UNAVAILABLE',type(exc).__name__);groups,meta={},{};source_status='UNAVAILABLE'
    for s in ev['domestic']:
        hid=s['horse_id'];card=cards.get(hid);k=V.n(s['horse']);exp={V.n(h):tuple(x) for h,x in s['field'].items()}
        d={'horse':s['horse'],'horse_id':hid,'source':s['url'],'status':'HELD'}
        if not card or V.n(card['horse'])!=k or E.expected(card,target)!=s['date'] or s['date']>=target:
            decisions.append(d|{'reason':'CARD_CHANGED'});continue
        if before[hid]['last_run_matched'] is True:
            decisions.append(d|{'status':'ALREADY_MATCHED'});continue
        candidates=[];reasons=[];existing=[]
        with sqlite3.connect(db) as c:
            for rid,co,t in c.execute('select id,course,race_type from historical_races where race_date=?',(s['date'],)):
                if A.keycourse(co)!=A.keycourse(s['course']):continue
                try: by=J.field(J.query_field(c,rid))
                except AssertionError:continue
                if set(by)==set(exp):existing.append(rid)
                if not match_field(by,exp) or not safe_type(t,s):continue
                x=by[k]
                if not E.exact(card,V.aid(x)):
                    reasons.append('EXISTING_IDENTITY_CONFLICT');continue
                y=list(x)
                for i,key in ((2,'horse_id'),(17,'sire'),(18,'dam')):
                    if not y[i] and card.get(key):y[i]=card[key]
                y[7],y[8]=exp[k][1],exp[k][0]
                if y!=x:candidates.append(J.entry(s,'repair',[x,y]))
        if not existing:
            for rid in groups:
                m=meta[rid][0]
                if m[1]!=s['date'] or A.keycourse(m[2])!=A.keycourse(s['course']):continue
                by=A.source_field(groups,rid)
                if set(by)!=set(exp):continue
                if not A.known_agrees(by,exp):reasons.append('PUBLIC_OUTCOME_CONFLICT');continue
                race,md=V.merge_values(meta[rid])
                if md or 'POINTTOPOINT' in V.n(race[9]) or not safe_type(race[3],s) or R.region(race[2]) not in ('GB','IRELAND') or not (race[9] and race[4] and race[5] and 0<race[5]<50 and race[6]):
                    reasons.append('SOURCE_RACE_METADATA_CONFLICT_OR_MISSING:'+str({'conflict_fields':md,'type':race[3],'region':R.region(race[2]),'missing_fields':[i for i in (9,4,5,6) if not race[i]]}));continue
                runs=[];bad=False;runner_errors=[]
                for name,variants in by.items():
                    x,df=V.merge_values(variants,ignore=(7,8))
                    if df:runner_errors.append({'runner':name,'conflicting_fields':df});bad=True;break
                    if name==k:
                        if not E.exact(card,V.aid(x)):runner_errors.append({'runner':name,'issue':'CARD_IDENTITY_MISMATCH'});bad=True;break
                        for i,key in ((2,'horse_id'),(17,'sire'),(18,'dam')):
                            if not x[i] and card.get(key):x[i]=card[key]
                    if name=='DIGDEEP' and not x[2] and V.n(x[17])==V.n("Poet's Word") and V.n(x[18])==V.n('Theatre View'):
                        with sqlite3.connect(db) as identity_db:
                            cols=[z[1] for z in identity_db.execute('pragma table_info(historical_runs)')]
                            q='select * from historical_runs where "'+cols[17]+'" = ? collate nocase and "'+cols[18]+'" = ? collate nocase'
                            matches=[z for z in identity_db.execute(q,(x[17],x[18])) if V.n(z[3])==name and z[2]]
                            ids={z[2] for z in matches}
                            if len(ids)==1:
                                x[2]=next(iter(ids))
                    if not all(x[i] for i in (2,9,10,17,18)):runner_errors.append({'runner':name,'missing_fields':[i for i in (2,9,10,17,18) if not x[i]]});bad=True;break
                    x[7],x[8]=exp[name][1],exp[name][0]
                    if x[1].startswith('name:'):x[1]='id:'+str(x[2])
                    runs.append(x)
                if bad or len({x[2] for x in runs})!=len(runs) or len({x[1] for x in runs})!=len(runs):
                    reasons.append('RUNNER_METADATA_OR_IDENTITY_CONFLICT:'+str(runner_errors or [{'issue':'DUPLICATE_RUNNER_ID'}]));continue
                candidates.append(J.entry(s,'append',[race[:9],sorted(runs,key=lambda x:x[1]),race[9],race[10]]))
            # Independently corroborated archive-only fallback, never a partial field.
            archive_candidates=[]
            if not existing:
                for r in A.day_arch(root,s['date']):
                    if A.keycourse(r.get('course'))!=A.keycourse(s['course']) or not S.trusted(r):continue
                    af=A.resultfield(r)
                    if A.states(af)!=exp or not E.exact(card,af[k]):continue
                    data,why=V.build_archive(r,af,{})
                    if data and 'POINTTOPOINT' not in V.n(data[2]) and safe_type(data[0][3],s) and R.region(data[0][2]) in ('GB','IRELAND'):
                        archive_candidates.append(J.entry(s,'append',list(data)))
                    else:reasons.append(why if not data else 'ARCHIVE_TYPE_OR_REGION_MISMATCH:'+str(data[0][3]))
            if archive_candidates:
                unique={x['sha256']:x for x in archive_candidates}
                if len(unique)==1:candidates=list(unique.values())
                else:candidates=[];reasons.append('CONFLICTING_ARCHIVE_FIELDS')
        if len(candidates)!=1:
            decisions.append(d|{'reason':'NO_UNIQUE_CORROBORATED_CANDIDATE','candidates':len(candidates),'details':reasons});continue
        entry=candidates[0];result=J.apply(db,ref,[entry],target)[0]
        if result['status'] in ('ADDED','REPAIRED_EXISTING'):
            assert J.apply(db,ref,[entry],target)[0]['status']=='ALREADY_PRESENT'
            approved.append(entry)
        decisions.append(d|result|{'kind':entry['kind']})
    # Audit known earlier Rules starts separately; no inference from a horse name alone.
    hits,others=E.scan(db,rows,target)
    earlier=[]
    for x in ev['additional_rules_history']:
        card=cards.get(x['horse_id'])
        if not card or not E.exact(card,x):continue
        for day,course,pos in x['starts']:
            options=[]
            with sqlite3.connect(db) as c:
                for rid,co,t in c.execute('select id,course,race_type from historical_races where race_date=?',(day,)):
                    if A.keycourse(co)!=A.keycourse(course) or typ(t) not in {'chase','hurdle','flat','nhflat'}:continue
                    for y in J.query_field(c,rid):
                        if E.exact(card,V.aid(y)) and V.st(y)==('FINISHED',pos):options.append(rid)
            raw=[]
            for rid in groups:
                m=meta[rid][0]
                if m[1]!=day or A.keycourse(m[2])!=A.keycourse(course) or typ(m[3]) not in {'chase','hurdle','flat','nhflat'}:continue
                if any(E.exact(card,V.aid(y)) and V.st(y)==('FINISHED',pos) for y in A.source_field(groups,rid).get(V.n(x['horse']),[])):raw.append(rid)
            earlier.append({'horse':x['horse'],'date':day,'course':course,'position':pos,'database_matches':len(set(options)),'source_matches':len(set(raw)),'status':'VERIFIED_EXISTING' if len(set(options))==1 else 'REQUIRES_FULL_FIELD_RECOVERY'})
    after=audit(db,rows,target)
    assert all(after[k]['starts']>=before[k]['starts'] and (before[k]['last_run_matched'] is not True or after[k]['last_run_matched'] is True) for k in before)
    for d in decisions:
        if d['status'] in ('ADDED','REPAIRED_EXISTING'):assert after[d['horse_id']]['last_run_matched'] is True
    private=w/'recovery-ledgers/stage233b';private.mkdir(parents=True,exist_ok=True)
    V.dump(private/'approved.json',{'schema':'stage233a-v1','entries':approved})
    V.dump(private/'evidence.json',ev)
    errors=w/'recovery-ledgers/provider-review/provider-errors.json'
    errs=json.loads(errors.read_text()) if errors.exists() else []
    hist=C.Counter(str(e.get('http') or e.get('status') or e.get('status_code') or e.get('http_status') or e.get('error_type') or 'OTHER') for e in errs if isinstance(e,dict)) if isinstance(errs,list) else {}
    summary={'target':target,'active':len(rows),'source_status':source_status,'approved_repairs':len(approved),'decisions':decisions,'earlier_rules_review':earlier,'external_scope_review':ev['external'],'possible_debut_review':ev['possible_debuts'],'provider_error_status_counts':dict(hist),'raw_gaps':sum(x['last_run_matched'] is False or x['known_no_history'] for x in after.values()),'remaining':[x for x in after.values() if x['last_run_matched'] is False or x['known_no_history'] or x['possible_debut']],'idempotence_passed':True,'production_changed':False,'model_parity_verified':False}
    V.dump(out/'summary.json',summary);print('EXTERNAL_RECOVERY',json.dumps(summary),flush=True)
    m=json.loads((w/'manifest.json').read_text());m.update(schema='stage233b-candidate-v1',status='EXTERNAL_REPAIR_CANDIDATE_NOT_DEPLOYED',upstream_run=46187820573,production_changed=False,model_parity_verified=False,external_recovery_summary=summary)
    for view in ('shared','g5-stage167'):
        p=w/view
        with sqlite3.connect(p/'candidate.sqlite') as c:
            assert c.execute('pragma quick_check').fetchall()==[('ok',)]
            assert not c.execute('pragma foreign_key_check').fetchone()
            through,n=c.execute('select max(race_date),count(*) from historical_races').fetchone()
            assert through<target
            m['views'][view].update(through=through,races=n,runner_records=c.execute('select count(*) from historical_runs').fetchone()[0])
        for f,key in [('candidate.sqlite','database_sha256'),('candidate-reference.csv','reference_sha256')]:
            with (p/f).open('rb') as fi:m['views'][view][key]=hashlib.file_digest(fi,'sha256').hexdigest()
    V.dump(w/'manifest.json',m);V.dump(out/'manifest.json',m);w.rename(w.parent/'payload')
if __name__=='__main__':main()
