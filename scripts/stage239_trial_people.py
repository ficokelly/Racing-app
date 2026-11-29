#!/usr/bin/env python3
"""Stage239 person-form recovery: reviewed dated final identities only."""
import collections as C, datetime as D, json, os, pathlib as P, sqlite3, sys
from scripts.stage239_trial_recovery import DATA,W,DB,REPORT,VIEWS,PREV,TARGET,read,dump,evidence,venue,S,V
from scripts import stage32_form_rebuild as F,stage210_verified_persons as Old
def main():
    status=read(REPORT/'state.json',{})
    assert status['status']=='HPR_READY' and all(v['complete'] for v in status['monday'].values())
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
    summary={'target':TARGET,'as_of':PREV,'monday_expected':expected,'monday_counted':one['runners'],'monday_gaps':one['identity_gaps'],'fourteen_day_gaps':fourteen['identity_gaps'],'effective_coverage':eff,'coverage_requests':race_requests,'people_ready':people_ok,'actual_person_evidence_records':len(reviewed)}
    dump(REPORT/'person-summary.json',summary);dump(REPORT/'person-review-requests.json',gaps);dump(REPORT/'person-race-coverage-requests.json',race_requests)
    status.update(people=summary,status='READY_FOR_SCORING' if people_ok else 'PERSON_RECOVERY_REQUIRED',score_ready=people_ok)
    dump(REPORT/'state.json',status)
    print('STAGE239_PERSON',json.dumps(summary),flush=True)
if __name__=='__main__':main()
