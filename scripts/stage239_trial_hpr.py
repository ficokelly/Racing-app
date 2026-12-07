#!/usr/bin/env python3
"""Stage239 incremental HPR candidate; live publication occurs only after independent restore."""
import collections as C, csv, datetime as D, hashlib, json, math, os, pathlib as P, shutil, sqlite3
import stage86_hpr_engine as H
import stage87_hpr_storage as Store
import stage108_model_g2 as G
from scripts.stage201_recent_history import course, state
from scripts.stage239_trial_recovery import TARGET,PREV,DATA,W,DB,REPORT,VIEWS,read,dump as write_json,refmap,eligible_ref,rank_complete,evidence,venue,states,S
from rhp_runner_eligibility import active_runner
OUT=REPORT;ROOT=DATA;BASE=DB/'shared/candidate.sqlite';REFS=[DB/'shared/candidate-reference.csv'];LEDGER=W/'hpr-original.sqlite';CAND=W/'hpr-candidate.sqlite'
def dump(name,obj):write_json(OUT/name,obj)
def digest(x): return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()
def slot(key,date,venue): return (key,str(date),course(venue))
def result(x): return state({'position':x.get('position',x.get('finish_pos')),'status':x.get('status') or x.get('outcome')})
def identity(x):
    key=H.identity(x)
    return key if key.startswith('P|') else ''
def event_key(row): return (row['horse_key'],row['race_key'],row['model_version'])
def actual_rows(field): return [x for x in field if result(x)[0]!='NR']
def terminal_for_hpr(st):
    return {'PU':'pu','F':'f','UR':'ur','BD':'bd','RO':'ro','REF':'refused','FINISHED':'FINISHED'}.get(st,st)
def exact_field(field,ref):
    if not field or not ref:return False
    d,co,region=ref
    if region not in ('GB','IRELAND') or d!=field[0]['date'] or course(co)!=course(field[0]['course']):return False
    states=[result(x) for x in actual_rows(field)]
    positions=sorted(p for s,p in states if p is not None)
    return bool(len(states)>=2 and all(s not in ('UNKNOWN','NR') for s,p in states) and positions and positions==list(range(1,len(positions)+1)))
def event(x,field,ref):
    st,pos=result(x); actual=actual_rows(field); n=len(actual)
    ors=[H.number(r.get('official_rating')) for r in actual];ors=[v for v in ors if v is not None and v>0]
    field_or=sum(ors)/len(ors) if len(ors)>=max(2,math.ceil(n*.5)) else None
    return dict(horse_key=identity(x),horse=x['horse'],race_key='HIST|'+x['race_id'],date=x['date'],course=x['course'],race_type=x['race_type'],surface=x['surface'],distance_f=x['distance_f'],going=x['going'],race_class=x['race_class'],trainer=x['trainer'],jockey=x['jockey'],weight_lbs=x['weight_lbs'],official_rating=x['official_rating'],draw=x['draw'],position=pos,status=terminal_for_hpr(st),beaten=x['beaten'],field_size=n,field_or=field_or,source='shared_verified_history_stage204c',source_race_id=x['race_id'])

def latest(c,target):
    q='''SELECT a.payload,a.revision,a.source_sha,a.horse_key,a.race_key,a.model_version,a.race_date FROM hpr_ratings a JOIN
         (SELECT horse_key,race_key,model_version,MAX(revision) rev FROM hpr_ratings WHERE race_date<? GROUP BY horse_key,race_key,model_version) b
         ON a.horse_key=b.horse_key AND a.race_key=b.race_key AND a.model_version=b.model_version AND a.revision=b.rev
         WHERE a.race_date<?'''
    for raw,rev,sha,h,r,v,d in c.execute(q,(target,target)):
        x=json.loads(raw)
        assert (x.get('horse_key'),x.get('race_key'),x.get('model_version'),x.get('date'))==(h,r,v,d),'Ledger payload/key mismatch'
        yield x,rev,sha

def reviewed_unrun_fields(target):
    """Only dated, explicitly reviewed non-result source records are eligible.
    A valid finish or an existing HPR slot must never be silently discarded."""
    from urllib.parse import urlparse
    p=DATA/"stage251-hpr-unrun-fields.json"
    doc=read(p,{})
    out={}
    for e in doc.get("fields",[]):
        hosts={urlparse(u).hostname for u in e.get("sources",[]) if urlparse(u).scheme=="https" and urlparse(u).hostname}
        if len(hosts)<2 or not e.get("date","")<target or e.get("kind") not in ("ABANDONED","SUPERSEDED_PRELIMINARY_CARD"):continue
        assert e["race_id"] not in out
        out[e["race_id"]]=e
    return out

def verified_unrun_field(proof,rid,field,refrow,hit,old_slots):
    if not proof or not refrow or not field:return False
    if proof["race_id"]!=rid or str(refrow.get("source_race_id"))!=proof["source_race_id"]:return False
    if field[0]["date"]!=proof["date"] or refrow.get("date")!=proof["date"] or course(field[0]["course"])!=course(proof["course"]) or course(refrow.get("course"))!=course(proof["course"]):return False
    if any(result(z)[0] not in ("UNKNOWN","NR") for z in field):return False
    # In a superseded declaration the independently verified final starters
    # must all be represented in the original card; the affected entry must
    # be absent from the actual completed field and not already rated.
    if proof["kind"]=="SUPERSEDED_PRELIMINARY_CARD":
        actual={G.norm(n) for n in proof["official_starters"]}
        if not actual or not actual<={G.norm(z["horse"]) for z in field}:return False
        if any(G.norm(row["horse"]) in actual for row,_,_,_,_ in hit):return False
    if any(sk in old_slots for _,_,sk,_,_ in hit):return False
    return True

def link_candidates(db,ref,target,affected,old_slots):
    # Reuse the validated HPR formula and exact event-linking logic; collect only
    # relevant careers. Duplicate full fields require identical outcome signatures.
    refs=refmap(ref);old_links=C.defaultdict(list);careers=C.defaultdict(list);bad=C.defaultdict(list);count=C.Counter()
    ev=evidence();reviewed={(e['date'],venue(e['result']['course']),digest(sorted(states(e['result']['runners']).items()))) for e in ev.get('fields',[])}
    # Abandoned evidence includes both race-specific and meeting-level records.
    # The old unused time-keyed set crashed on valid meeting-level evidence.
    # Exact exclusions are handled only by reviewed_unrun_fields below.
    unrun=reviewed_unrun_fields(target)
    known_abandoned={'kaggle-deltaromeo-ukie:2026-05-23:haydock:918561'}
    # Prior validated exact ties from today's Stage238B diagnostic. New tie fields
    # require a reviewed complete field or a matching independently verified archive.
    known_ties={'kaggle-deltaromeo-ukie:2021-09-23:perth:791620','kaggle-deltaromeo-ukie:2024-01-23:newbury:857322','kaggle-deltaromeo-ukie:2024-10-26:kelso:877717','kaggle-deltaromeo-ukie:2025-11-26:chelmsford_aw:906751','kaggle-deltaromeo-ukie:2025-10-30:chelmsford_aw:904586','kaggle-deltaromeo-ukie:2025-09-06:haydock:900726','kaggle-deltaromeo-ukie:2025-10-29:kempton_aw:904578','kaggle-deltaromeo-ukie:2026-03-28:doncaster:4803430','kaggle-deltaromeo-ukie:2026-09-16:yarmouth:938626','kaggle-deltaromeo-ukie:2025-12-10:kempton_aw:907915','kaggle-deltaromeo-ukie:2025-08-19:wolverhampton_aw:900085','kaggle-deltaromeo-ukie:2025-10-16:southwell_aw:903602','kaggle-deltaromeo-ukie:2025-08-28:chelmsford_aw:900843','kaggle-deltaromeo-ukie:2024-08-25:naas_ire:875401','kaggle-deltaromeo-ukie:2025-10-06:wolverhampton_aw:903500','kaggle-deltaromeo-ukie:2026-05-07:windsor:915841'}
    H.UNFINISHED.add('su') # official slipped-up terminal outcome; quality formula unchanged
    pending=C.defaultdict(list)
    with sqlite3.connect(f'file:{P.Path(db).resolve()}?mode=ro',uri=True) as c:
        first,last=c.execute('SELECT MIN(race_date),MAX(race_date) FROM historical_races').fetchone()
        assert first and last and last<target
        for field in G.from_db(c,first,last):
            count['historical_fields_scanned']+=1
            d=field[0]['date'];rid=field[0]['race_id'];refrow=refs.get(rid);co=field[0]['course'];hit=[]
            for row in field:
                k=identity(row)
                if k not in affected:continue
                st,pos=result(row)
                if st=='NR':continue
                hit.append((row,k,slot(k,d,co),st,pos))
            if not hit:continue
            if verified_unrun_field(unrun.get(rid),rid,field,refrow,hit,old_slots):
                count["externally_verified_unrun_fields"]+=1
                print("HPR_VERIFIED_UNRUN_FIELD",rid,flush=True)
                continue
            if refrow and not eligible_ref(refrow):
                count['verified_out_of_scope_fields']+=1;continue
            if rid in known_abandoned and all(result(z)[0]=='UNKNOWN' for z in field):
                count['verified_abandoned_fields']+=1;continue
            # References have exact date, course, region; no name-only field approval.
            stmap={G.norm(z['horse']):result(z) for z in actual_rows(field)}
            signature=digest(sorted(stmap.items()))
            p=sorted(n for st,n in stmap.values() if n is not None)
            metadata=bool(refrow and eligible_ref(refrow) and refrow['date']==d and course(refrow['course'])==course(co))
            field_ok=metadata and len(stmap)==len(actual_rows(field)) and len(stmap)>=2 and rank_complete(stmap)
            if field_ok and len(set(p))!=len(p) and rid not in known_ties:
                field_ok=(d,venue(co),signature) in reviewed
                if not field_ok:
                    # Independent trusted archived field agrees exactly, including tied positions.
                    doc=read(DATA/'racing-results'/(d+'.json'),{})
                    field_ok=any(S.trusted(r) and venue(r.get('course'))==venue(co) and states(r['runners'])==stmap for r in doc.get('results',[]))
            for row,k,sk,st,pos in hit:
                pending[sk].append({'rid':rid,'runner':row['runner_key'],'state':(st,pos),'ok':field_ok,'sig':signature,'ref':refrow,'row':row,'field':field if field_ok else None})
    for sk,options in pending.items():
        k,d,co=sk;good=[o for o in options if o['ok']]
        # A duplicate full field is harmless only when every field's signature agrees
        # and a unique verified reference-backed field remains. No destructive deletes.
        if len(options)>1:
            if len({o['sig'] for o in options})!=1 or len(good)!=1:
                bad[k].append((d,[o['rid'] for o in options],'AMBIGUOUS_HISTORICAL_SLOT'));continue
            count['exact_duplicate_fields_excluded']+=len(options)-1
        if not good:
            bad[k].append((d,[o['rid'] for o in options],'UNVERIFIED_FULL_FIELD_OR_OUTCOME'));continue
        o=good[0];row=o['row'];rid=o['rid'];st,pos=o['state']
        old_links[sk].append((rid,o['runner'],st,pos))
        e=event(row,o['field'],o['ref']);q,why=H.run_quality(e)
        if q is None:bad[k].append((d,rid,why));continue
        careers[k].append((sk,e,o['runner']))
    return old_links,careers,bad,dict(count)

def link_result(x,raw,slots_count):
    s=slot(x['horse_key'],x['date'],x.get('course'))
    if not x['horse_key'].startswith('P|'):return None,'UNSUPPORTED_IDENTITY'
    if slots_count[(x['model_version'],s)]!=1:return None,'DUPLICATE_LEDGER_SLOT'
    opts=raw.get(s,[])
    if len(opts)!=1:return None,'NO_EXACT_HISTORY' if not opts else 'AMBIGUOUS_HISTORY_SLOT'
    rid,runner,st,p=opts[0]
    if (st,p)!=result(x) or st=='UNKNOWN':return None,'OUTCOME_CONFLICT_OR_UNKNOWN'
    return (rid,runner),'VERIFIED_EXACT_PEDIGREE_DATE_COURSE_OUTCOME'

def reconcile(affected,old,oldlinks,careers,bad,slots_count):
    updates=[]; audit=[]; counts=C.Counter()
    for k in sorted(affected):
        existing=sorted(old.get(k,[]),key=lambda x:(x['date'],x['race_key']))
        source=sorted(careers.get(k,[]),key=lambda z:(z[0][1],z[1]['race_key']))
        prior_map={slot(k,x['date'],x.get('course')):x for x in existing}
        new_slots={s for s,e,r in source if s not in prior_map}
        old_issues=[why for x in existing for _,why in [link_result(x,oldlinks,slots_count)] if why!='VERIFIED_EXACT_PEDIGREE_DATE_COURSE_OUTCOME']
        source_slots=C.Counter(s for s,e,r in source)
        day_counts=C.Counter(s[1] for s,e,r in source)
        reason=''; added=0; revised=0
        if not new_slots:reason='NO_MISSING_VERIFIED_EVENT'
        elif old_issues:reason='QUARANTINE_EXISTING_LINK_CONFLICT'
        elif any(n>1 for n in source_slots.values()) or any(n>1 for n in day_counts.values()):reason='QUARANTINE_DUPLICATE_CAREER_SLOT'
        elif bad.get(k):reason='QUARANTINE_UNSCORABLE_OR_UNVERIFIED_CAREER_EVENT'
        elif not set(prior_map)<=set(source_slots):reason='QUARANTINE_EXISTING_EVENT_NOT_REPLAYABLE'
        else:
            earliest=min(s[1] for s in new_slots); past=[]; pending=[]
            for s,e,r in source:
                oldrow=prior_map.get(s)
                if oldrow and s[1]<earliest:
                    past.append(oldrow);continue
                # Keep original event keys so revisions never create a second record for the same event.
                if oldrow:e={**e,'race_key':oldrow['race_key']}
                scored,why=H.score_event(e,past)
                if scored is None:reason='QUARANTINE_REPLAY_FAILED_'+str(why);pending=[];break
                assert scored['model_version']==H.VERSION and 0<=scored['hpr']<=100 and scored['date']<TARGET
                if oldrow:
                    changed=abs(float(scored['hpr'])-float(oldrow['hpr']))>1e-9 or scored.get('prior_hpr_count')!=oldrow.get('prior_hpr_count')
                    if changed:pending.append(scored);revised+=1;past.append(scored)
                    else:past.append(oldrow)
                else:pending.append(scored);added+=1;past.append(scored)
            if not reason:
                reason='REPLAY_CANDIDATE';updates.extend(pending)
            else:added=revised=0
        counts[reason]+=1
        audit.append({'horse_key_hash':digest(k),'existing_v0':len(existing),'verified_source_events':len(source),'missing_verified_events':len(new_slots),'unscorable_or_unverified_events':len(bad.get(k,[])),'existing_link_issues':len(old_issues),'status':reason,'candidate_insertions':added,'candidate_revisions':revised})
    return updates,audit,dict(counts)


def main():
    status=read(REPORT/'state.json',{})
    assert status['status']=='FORM_READY' and not any(status['form_gaps'].values()) and all(x['complete'] for x in status['monday'].values())
    cards=[r for r in read(W/'effective-cards.json')['runners'] if r['date']==TARGET and active_runner(r)]
    assert cards and len({r['horse_id'] for r in cards})==len(cards)
    affected={identity(x) for x in cards if identity(x)};target_keys=set(affected)
    profiles={identity(x):x['horse'] for x in cards if identity(x)}
    with sqlite3.connect(BASE) as c:
        assert c.execute('select max(race_date) from historical_races').fetchone()[0]==PREV
        for h,s,d,p,st in c.execute('select u.horse_name,u.sire,u.dam,u.finish_pos,u.outcome from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=?',(PREV,)):
            if result({'position':p,'status':st})[0] in ('NR','UNKNOWN'):continue
            k=identity({'horse':h,'sire':s,'dam':d})
            if k:affected.add(k);profiles[k]=h
    orig=Store.restore(DATA/'hpr/shards',LEDGER)
    shutil.copy2(LEDGER,CAND)
    old=C.defaultdict(list);old_slots=set();slots_count=C.Counter()
    refs=refmap(REFS[0])
    # Existing ledger foreign races remain preserved, but never participate in UK/IE replay.
    with sqlite3.connect(LEDGER) as c:
        for x,rev,sha in latest(c,TARGET):
            if x['horse_key'] not in affected or x['model_version']!=H.VERSION:continue
            rr=refs.get(x.get('source_race_id'))
            if rr and not eligible_ref(rr):continue
            sk=slot(x['horse_key'],x['date'],x.get('course'))
            old[x['horse_key']].append(x);old_slots.add(sk);slots_count[x['model_version'],sk]+=1
    links,careers,bad,scan=link_candidates(BASE,REFS[0],TARGET,affected,old_slots)
    # Reject legacy ratings unsupported by the exact domestic career unless proven foreign.
    # No partial replay of affected careers with a known unresolved event.
    proposals,report,why=reconcile(affected,old,links,careers,bad,slots_count)
    assert len({event_key(r) for r in proposals})==len(proposals)
    for r in proposals:
        sk=slot(r['horse_key'],r['date'],r.get('course'))
        assert r['horse_key'] in affected and r['date']<TARGET and len(links[sk])==1 and links[sk][0][2:]==result(r)
    with sqlite3.connect(CAND) as c:
        counts=H.save_ratings(c,proposals)
        assert c.execute('pragma quick_check').fetchone()[0]=='ok'
        c.execute('attach database ? as original',(str(LEDGER.resolve()),))
        assert not c.execute(f'SELECT {Store.FIELDS} FROM original.hpr_ratings EXCEPT SELECT {Store.FIELDS} FROM main.hpr_ratings LIMIT 1').fetchone()
        c.execute('detach database original')
        again=H.save_ratings(c,proposals);assert again.get('unchanged',0)==len(proposals) and not again.get('inserted',0) and not again.get('revised',0)
        final=list(latest(c,TARGET));total=c.execute('select count(*) from hpr_ratings').fetchone()[0]
    assert total==orig['total_rows']+counts.get('inserted',0)+counts.get('revised',0)
    finalslots=C.Counter((r['model_version'],slot(r['horse_key'],r['date'],r.get('course'))) for r,_,_ in final)
    latest_linked={}
    for r,_,_ in final:
        if r['horse_key'] not in target_keys or r['model_version']!=H.VERSION:continue
        match,reason=link_result(r,links,finalslots)
        if match:latest_linked[r['horse_key']]=max(latest_linked.get(r['horse_key'],''),r['date'])
    report_byhash={r['horse_key_hash']:r for r in report};requests=[];coverage={}
    for view in VIEWS:
        form=read(REPORT/(view+'-form-review.json'));byid={r['horse_id']:r for r in form};details=[]
        for card in cards:
            hid=card['horse_id'];k=identity(card);f=byid[hid];r=report_byhash.get(digest(k),{})
            expected=f.get('eligible_latest');actual=latest_linked.get(k)
            ok=(not expected and f['status'] in ('POSSIBLE_DEBUT','POINT_TO_POINT_EXCLUDED','FRENCH_FORM_EXCLUDED')) or (bool(k) and expected==actual and not r.get('status','').startswith('QUARANTINE'))
            details.append({'horse':card['horse'],'horse_id':hid,'expected':expected,'latest_verified_hpr':actual,'status':'VERIFIED' if ok else 'HPR_GAP','replay':r.get('status'),'invalid_events':bad.get(k,[])})
            if not ok:requests.append({'view':view,'horse':card['horse'],'horse_id':hid,'expected':expected,'stage':'HPR','invalid_events':bad.get(k,[]),'replay':r.get('status'),'action':'Verify precise full-field outcome, tie, abandonment, scope or duplicate; submit reviewed evidence'})
        coverage[view]={'active':len(cards),'verified':sum(x['status']=='VERIFIED' for x in details),'gaps':sum(x['status']=='HPR_GAP' for x in details)}
        dump(view+'-hpr-review.json',details)
    # A non-Tuesday Monday starter may have an old incomplete career; record rather than
    # pretending that all careers were scored. Their final result remains in history.
    held_other=[{'horse':profiles[k],'invalid_events':bad.get(k,[]),'status':report_byhash.get(digest(k),{}).get('status')} for k in affected-target_keys if report_byhash.get(digest(k),{}).get('status','').startswith('QUARANTINE')]
    summary={'target':TARGET,'status':'HPR_READY' if not requests else 'HPR_RECOVERY_REQUIRED','views':coverage,'affected':len(affected),'old_rows':orig['total_rows'],'old_ledger_sha256':orig['ledger_sha256'],'new_rows':total,'changes':counts,'replay':why,'scan':scan,'non_target_quarantines':held_other,'original_preserved':True,'idempotent':True}
    dump('hpr-summary.json',summary);dump('hpr-review-requests.json',requests);dump('candidate-hpr-revisions.json',proposals)
    # Final readiness is decided by the controller after both feature audits.
    print('STAGE239_HPR',json.dumps(summary),flush=True)
if __name__=='__main__':main()
