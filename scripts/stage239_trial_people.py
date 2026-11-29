#!/usr/bin/env python3
"""Stage239 person-form recovery: reviewed dated final identities only."""
import collections as C, datetime as D, json, os, pathlib as P, sqlite3, sys
from scripts.stage239_trial_recovery import DATA,W,DB,REPORT,VIEWS,PREV,TARGET,read,dump,evidence,venue,S,V
from scripts import stage32_form_rebuild as F,stage210_verified_persons as Old
def main():
    status=read(REPORT/'state.json',{})
    assert status['status']=='FORM_READY' and all(v['complete'] for v in status['monday'].values())
    ev=evidence();doc=read(W/'verified-monday.json');archive_path=DATA/'racing-results'/(PREV+'.json')
    prior=read(archive_path,{'date':PREV,'results':[]})
    # Retain abandoned/superseded audit entries, but replace only verified final fields.
    abandoned=[r for r in prior.get('results',[]) if r.get('status') in ('abandoned','superseded')]
    final=doc['results'];dump(archive_path,{'date':PREV,'results':final+abandoned})
    reviewed={}
    # Actual explicitly named trainer and jockey from verified final fields (not declarations).
    for race in final:
        for h in race['runners']:
            if not F.is_starter(h) or not h.get('trainer') or not h.get('jockey'):continue
            k=F.runner_key(PREV,race['course'],race.get('off_dt') or race.get('off'),h['horse'])
            reviewed[k]={'key':k,'horse':h['horse'],'position':str(h.get('position')).upper(),'outcome':S.state(h)[0],'trainer':h['trainer'],'jockey':h['jockey'],'sources':race.get('external_verification',{})}
    # Explicit externally reviewed records include exact race key, actual outcome and both names.
    for e in ev.get('people',[]):
        k=e['key'];assert k.startswith(e['date']+'|') and e['date']<TARGET
        assert e.get('trainer') and e.get('jockey') and e.get('horse') and 'position' in e
        reviewed[k]=e
    # Reconcile the verified final names in BOTH database candidates. A horse's
    # actual trainer/rider may differ from its declaration. Use exact dated
    # result, full field signature and the unique matching historical record.
    changes=[];held=[]
    archive=read(DATA/'racing-results'/(PREV+'.json'),{})
    actual_races=[r for r in archive.get('results',[]) if r.get('status')=='final']
    # Previous approved Stage210 weekend corrections also remain eligible.
    old_records=Old.records()
    all_reviewed={**old_records,**reviewed}
    for date in sorted({k[:10] for k in all_reviewed if k[:10]<TARGET}):
        if date==PREV:continue
        actual_races.extend(r for r in read(DATA/'racing-results'/(date+'.json'),{}).get('results',[]) if r.get('status')=='final')
    for view in VIEWS:
        with sqlite3.connect(DB/view/'candidate.sqlite') as c:
            for race in actual_races:
                day=race.get('date')
                if not day or day>=TARGET:continue
                sig={V.n(h['horse']):S.state(h) for h in race['runners'] if S.state(h)[0]!='NR'}
                targets=[]
                for h in race['runners']:
                    key=F.runner_key(day,race['course'],race.get('off_dt') or race.get('off'),h['horse'])
                    e=all_reviewed.get(key)
                    if e and str(h.get('position')).upper()==str(e['position']).upper() and (not e.get('outcome') or e['outcome']==S.state(h)[0]):
                        targets.append((h,e))
                if not targets:continue
                exact=[]
                for rid,co in c.execute('select id,course from historical_races where race_date=?',(day,)):
                    if venue(co)!=venue(race['course']):continue
                    rows=c.execute('select runner_key,horse_name,finish_pos,outcome,trainer,jockey from historical_runs where race_id=?',(rid,)).fetchall()
                    active=[x for x in rows if S.state({'position':x[2],'status':x[3]})[0]!='NR']
                    if len({V.n(x[1]) for x in active})==len(active) and {V.n(x[1]):S.state({'position':x[2],'status':x[3]}) for x in active}==sig:exact.append((rid,{V.n(x[1]):x for x in active}))
                if len(exact)!=1:
                    held.append({'view':view,'date':day,'course':race['course'],'reason':'NO_UNIQUE_VERIFIED_PERSON_FIELD','horses':[h['horse'] for h,e in targets]});continue
                rid,by=exact[0]
                for h,e in targets:
                    x=by[V.n(h['horse'])]
                    if (x[4],x[5])!=(e['trainer'],e['jockey']):
                        c.execute('update historical_runs set trainer=?,jockey=? where race_id=? and runner_key=?',(e['trainer'],e['jockey'],rid,x[0]))
                        changes.append({'view':view,'date':day,'race_id':rid,'horse':h['horse'],'trainer':e['trainer'],'jockey':e['jockey']})
            assert c.execute('pragma quick_check').fetchone()[0]=='ok' and not c.execute('pragma foreign_key_check').fetchone()
            c.commit()
    dump(REPORT/'person-history-corrections.json',{'changes':changes,'held':held})
    old_apply=Old.apply
    def apply(key,race,runner,ref,person_key):
        row,ref0,done=old_apply(key,race,runner,ref,person_key)
        if done:return row,ref0,done
        e=reviewed.get(key)
        if not e or race.get('status')!='final' or str(runner.get('position')).upper()!=str(e['position']).upper():return row,ref0,False
        if e.get('outcome') and S.state(runner)[0]!=e['outcome']:return row,ref0,False
        # Do not silently override an explicit contradictory actual identity.
        if any(runner.get(k) and person_key(runner[k])!=person_key(e[k]) for k in ('trainer','jockey')):return row,ref0,False
        row=dict(runner)
        for k in ('trainer','jockey'):
            row[k]=e[k]
            if runner.get(k) and person_key(runner[k])==person_key(e[k]) and runner.get(k+'_id'):row[k+'_id']=runner[k+'_id']
            elif ref and person_key(ref.get(k))==person_key(e[k]) and ref.get(k+'_id'):row[k+'_id']=ref[k+'_id']
            else:row.pop(k+'_id',None)
        return row,None,True
    Old.apply=apply
    sys.argv=['stage32_form_rebuild.py','--as-of',PREV,'--no-wrapper']
    F.main()
    z=read(DATA/'strike-rates.json');a=read(P.Path('reports/stage32/form-rebuild-audit.json'))
    assert z['as_of']==PREV==a['as_of']
    cache=F.cache_index(F.load_json(F.CACHE_FILE));audit=C.Counter()
    for path in (DATA/'racecards-archive.json',DATA/'racecards.json'):
        if path.exists():F.combine_person_cache(cache,F.load_json(path),path.name,audit)
    rows,dates=F.get_best_rows(D.date.fromisoformat(PREV),cache,audit)
    gaps=[]
    for g in rows:
        if g.get('trainer') and g.get('jockey'):continue
        d=g['date'];payload=read(DATA/'racing-results'/(d+'.json'),{})
        for race in payload.get('results',[]):
            if F.course_key(race.get('course'))!=g['form_course']:continue
            for h in race.get('runners',[]):
                if F.horse_key(h.get('horse'))!=g['form_horse'] or not F.is_starter(h):continue
                k=F.runner_key(d,race['course'],race.get('off_dt') or race.get('race_time') or race.get('off'),h['horse'])
                gaps.append({'date':d,'horse':h['horse'],'key':k,'position':str(h.get('position')).upper(),'outcome':S.state(h)[0],'missing_trainer':not g.get('trainer'),'missing_jockey':not g.get('jockey'),'declared_identity':cache.get(k),'source':race.get('source')})
    one=z['periods']['1'];fourteen=z['periods']['14'];expected=status['monday']['shared']['expected']
    assert expected==status['monday']['g5-stage167']['expected']
    eff=fourteen.get('effective_form_coverage',{})
    # The old guard can report missing/ambiguous declaration records even when all
    # actual people are resolved. Report separately; do not silently certify full census.
    coverage=a.get('coverage_guard',{}).get('by_day',{})
    covered=set(eff.get('approved_kaggle_days',[]))
    race_requests=[]
    for day,record in coverage.items():
        if day in covered:continue
        for missing in record.get('missing_or_ambiguous_races',[]):
            race_requests.append({'date':day,'reason':'MISSING_OR_AMBIGUOUS_DECLARED_RACE','key':missing})
    people_ok=one['runners']==expected and one['identity_gaps']==fourteen['identity_gaps']=={'trainer':0,'jockey':0}
    summary={'target':TARGET,'as_of':PREV,'monday_expected':expected,'monday_counted':one['runners'],'monday_gaps':one['identity_gaps'],'fourteen_day_gaps':fourteen['identity_gaps'],'effective_coverage':eff,'coverage_requests':race_requests,'people_ready':people_ok,'actual_person_evidence_records':len(reviewed),'history_person_changes':len(changes),'history_person_held':held}
    dump(REPORT/'person-summary.json',summary);dump(REPORT/'person-review-requests.json',gaps);dump(REPORT/'person-race-coverage-requests.json',race_requests)
    # The controller combines independently validated HPR and person summaries.
    # Do not mutate the shared FORM_READY state here.
    print('STAGE239_PERSON',json.dumps(summary),flush=True)
if __name__=='__main__':main()
