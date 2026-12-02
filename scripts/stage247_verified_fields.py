"""Paper-only Wednesday priority: publish complete independently verified fields.
No runner is omitted from a race, and unresolved HPR fields remain explicitly held.
"""
import collections as C, datetime as D, json, os, pathlib as P, shutil, sqlite3, subprocess as S, sys
from scripts import stage247_priority as Priority
from scripts import stage247_controller as Controller
from scripts import stage239_trial_publish as T
from scripts import stage239_trial_hpr as H
W,DB,R,DATA=Controller.W,Controller.DB,Controller.OUT,Controller.DATA
TARGET=Controller.TARGET
def read(p,default=None):return Controller.read(p,default)
def dump(p,z):Controller.dump(p,z)
def clock(r):return D.datetime.fromisoformat(r['race_time'].replace('Z','+00:00'))
def now():return D.datetime.now(D.timezone.utc)
def group():return os.environ['PRIORITY_GROUP']
def in_group(r):
    t=clock(r).strftime('%H:%M')
    if group()=='claiming-hurdle':return r['race_id']=='rac_32306203566' and t=='12:50'
    # Difference of the two audited complete-field reports, runs
    # 46855324266 and 46866176656. Do not duplicate the active AJ batch.
    newly_verified={
        'new-jumps':{('13:20','catterick'),('13:50','catterick'),('14:20','catterick'),('14:50','catterick'),('15:13','haydock')},
        'new-aw':{('15:40','dundalk'),('15:50','newcastle'),('16:50','newcastle'),('17:30','southwell'),('18:10','dundalk')},
    }
    if group() in newly_verified:return (t,Controller.normalized().venue(r['course'])) in newly_verified[group()]
    return (t<='12:20' if group()=='first-two' else '12:20'<t<='13:05' if group()=='next-three' else t>'13:05')
def prepare():
    # The preceding resume step already revalidated all prior results and the
    # fresh form in both DBs. Rebuild people with the same proven routine, but
    # read back the checkpoint's HPR audit instead of replaying the 712 careers.
    source=W/'prior';m=read(DB/'manifest.json');candidate=DB/'candidate-hpr.sqlite'
    p=read(source/'hpr-summary.json');check=read(source/'candidate-hpr-checksum.json')
    assert m['target_exclusive']==p['target']==check['target']==TARGET
    assert p['original_preserved'] and p['idempotent']
    assert Controller.sha(candidate)==check['sha256']==m['candidate_hpr_sha256']
    oldstate=read(R/'state.json');assert oldstate['status']=='FORM_READY' and not any(oldstate['form_gaps'].values()) and all(x['complete'] for x in oldstate['monday'].values())
    full=read(W/'effective-cards.json');raw=read(DATA/'racecards.json')
    cards=[r for r in full['runners'] if r['date']==TARGET and H.active_runner(r)]
    assert cards and len({r['horse_id'] for r in cards})==len(cards)
    oldmain=H.main
    def readback():
        # People rebuild must not alter previously audited DB or reference bytes.
        for v in H.VIEWS:
            assert Controller.sha(DB/v/'candidate.sqlite')==m['views'][v]['database_sha256']
            assert Controller.sha(DB/v/'candidate-reference.csv')==m['views'][v]['reference_sha256']
        live=read(DATA/'hpr/shards/manifest.json')
        verified_live=W/'priority-live-hpr.sqlite'
        # Restore via the original storage routine, not Controller's temporary
        # replay-source override. A concurrent live revision must not be lost.
        import importlib
        storage=importlib.reload(H.Store)
        actual=storage.restore(DATA/'hpr/shards',verified_live)
        assert actual['ledger_sha256']==live['ledger_sha256'] and actual['total_rows']==live['total_rows']
        with storage.read_db(candidate) as c:
            n,ledger=storage.ledger(c)
            assert n==p['new_rows'] and not c.execute('select 1 from hpr_ratings where race_date>=? limit 1',(TARGET,)).fetchone()
            c.execute('attach database ? as live',(str(verified_live.resolve()),))
            assert not c.execute(f'SELECT {storage.FIELDS} FROM live.hpr_ratings EXCEPT SELECT {storage.FIELDS} FROM main.hpr_ratings LIMIT 1').fetchone(),'LIVE_HPR_NOT_SUBSET_OF_VERIFIED_CANDIDATE'
            c.execute('detach database live')
            views={};req=[]
            for v in H.VIEWS:
                previous={r['horse_id']:r for r in read(source/(v+'-hpr-review.json'))}
                form={r['horse_id']:r for r in read(R/(v+'-form-review.json'))}
                out=[]
                for card in cards:
                    hid=card['horse_id'];f=form[hid];r=previous.get(hid);k=H.identity(card);expected=f.get('eligible_latest')
                    ok=bool(r and r['status']=='VERIFIED' and r['expected']==r['latest_verified_hpr']==expected and k)
                    if ok and expected:
                        ok=bool(c.execute('select 1 from hpr_ratings where horse_key=? and race_date=? and model_version=? limit 1',(k,expected,H.H.VERSION)).fetchone())
                    elif ok:
                        ok=f['status'] in ('VERIFIED_DEBUTANT','POINT_TO_POINT_EXCLUDED','FRENCH_FORM_EXCLUDED','VOID_NONSTART_EXCLUDED','OVERSEAS_FORM_EXCLUDED') and not f.get('eligible_starts')
                    if ok:out.append(r)
                    else:
                        q={**(r or {}),'horse':card['horse'],'horse_id':hid,'expected':expected,'status':'HPR_GAP'}
                        out.append(q);req.append({'view':v,**q})
                dump(R/(v+'-hpr-review.json'),out)
                views[v]={'active':len(cards),'verified':sum(x['status']=='VERIFIED' for x in out),'gaps':sum(x['status']!='VERIFIED' for x in out)}
        shutil.copy2(candidate,W/'hpr-candidate.sqlite')
        h={**p,'old_rows':n,'old_ledger_sha256':ledger,'new_rows':n,'views':views,'status':'HPR_RECOVERY_REQUIRED' if req else 'HPR_READY','changes':{'inserted':0,'revised':0},'reused_verified_checkpoint':True,'production_live_digest':live['ledger_sha256']}
        dump(R/'hpr-summary.json',h);dump(R/'hpr-review-requests.json',req)
    H.main=readback
    try:Controller.features()
    finally:H.main=oldmain
    state=read(R/'state.json');person=state['people']
    assert person['people_ready'] and not person['coverage_requests'] and not any(person['fourteen_day_gaps'].values())
    assert all(v['complete'] for v in state['monday'].values()) and not any(state['form_gaps'].values())
    fullfp=T.fingerprint(raw)
    actual=C.defaultdict(list)
    for h in cards:actual[h['race_id']].append(h)
    assert set(actual)==set(fullfp)
    good=set.intersection(*[{r['horse_id'] for r in read(R/(v+'-hpr-review.json')) if r['status']=='VERIFIED'} for v in H.VIEWS])
    held={rid:[h['horse'] for h in hs if h['horse_id'] not in good] for rid,hs in actual.items() if any(h['horse_id'] not in good for h in hs)}
    existing=read(DATA/'strategy-combined-14d.json',{'races':[]})
    published={r['race_id'] for r in existing['races'] if r.get('date')==TARGET}
    # Exact classifier output from Stage247AJ next-three (job 143382985576).
    # No approved frozen route for this claiming/selling hurdle. Keep the
    # whole race pending rather than changing the approved route map.
    unrouted={}
    rid='rac_32306203566'
    if rid in actual:
        h=actual[rid][0]
        assert Controller.normalized().venue(h['course'])=='catterick' and clock(h).strftime('%H:%M')=='12:50' and 'claiming hurdle' in h['race_name'].lower()
        conf=read(DATA/'combined-14d-route-map.json')
        approved=conf.get('inherited_provisional_routes',{}).get('HURDLE_CLAIMING_SELLING',{})
        if approved.get('model')!='D137_HPR_ABILITY_OR_WEIGHT' or approved.get('evidence_grade')!='provisional_small_sample' or group()!='claiming-hurdle':
            unrouted[rid]='HURDLE_CLAIMING_SELLING: HELD_FOR_DEDICATED_PROVISIONAL_ROUTE'
    eligible={rid for rid,hs in actual.items() if rid not in held and rid not in unrouted and rid not in published and in_group(hs[0]) and clock(hs[0])>now()+D.timedelta(minutes=12)}
    scope={'held_unrouted':unrouted,'group':group(),'target':TARGET,'full_races':len(actual),'full_active':len(cards),'eligible':sorted(eligible),'held_hpr':held,'all_fingerprints':fullfp,'already_published':sorted(published),'source_run':int(read(W/'checkpoint-input-receipt.json')['source_run'])}
    dump(R/'verified-field-scope.json',scope);dump(R/'full-day-state.json',state)
    print('STAGE247_VERIFIED_FIELD_SCOPE',group(),[(actual[k][0]['course'],actual[k][0]['race_time'],len(actual[k])) for k in sorted(eligible)],'held',len(held),flush=True)
    if not eligible:
        Controller.output('ready','false');return
    assert all(h['horse_id'] in good for k in eligible for h in actual[k])
    subset={**full,'runners':[r for r in full['runners'] if r['date']!=TARGET or r['race_id'] in eligible]}
    fp={k:fullfp[k] for k in eligible}
    dump(W/'effective-cards.json',subset);dump(W/'raw-cards.json',raw);dump(W/'card-fingerprints.json',fp)
    dump(W/'changes.json',{'prior_completed':False,'changed_races':sorted(eligible),'removed_races':[],'fingerprints':fp})
    h=state['hpr'];n=sum(len(actual[k]) for k in eligible)
    # This status describes only the explicitly scoped complete fields. The
    # preserved full-day report still records every unresolved HPR runner.
    state.update(status='READY_FOR_SCORING',score_ready=True,races=len(eligible),active_runners=n,scoring_scope='VERIFIED_COMPLETE_FIELDS_ONLY',full_day_hpr_status=h['status'],hpr={**h,'status':'HPR_READY','views':{v:{'active':n,'verified':n,'gaps':0} for v in H.VIEWS}})
    dump(R/'state.json',state);dump(DATA/'racecards.json',subset)
    for f in ('data/racing-results/'+Controller.PREV+'.json','data/strike-rates.json','data/form-identity-cache.json','reports/stage32/form-rebuild-audit.json'):
        dest=W/'publish-inputs'/f;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(f,dest)
    Controller.output('ready','true')
def patch():
    # Reuse yesterday's independent challenger path, not an original-model run.
    from scripts import stage246nl_targeted as N
    N.patch()
    p=P.Path('scripts/stage246nh_priority.py');s=p.read_text()
    old="assert state['score_ready'] and day=='2026-12-01'"
    assert s.count(old)==1
    s=s.replace(old,"assert state['score_ready'] and day==T.TARGET")
    compile(s,str(p),'exec');p.write_text(s)
    print('STAGE247_DIRECT_PRIORITY_PATCH_OK',flush=True)
def score():
    # The frozen specialist engine may have restored tracked scripts; the
    # workflow restores the current adapters and the configured target first.
    from scripts import stage246nh_priority as N
    N.score_direct()
    if group()=='claiming-hurdle':
        z=read(R/'combined-14d-selections.json');assert len(z['races'])==1
        r=z['races'][0];assert r['race_id']=='rac_32306203566' and r['race_type']=='HURDLE_CLAIMING_SELLING' and r['source_model']=='D137_HPR_ABILITY_OR_WEIGHT'
        assert r['research_status']=='provisional_small_sample' and r['historical_races']==15 and r['historical_roi_pct']==80.46 and r['nap_nb'] is None
        # No original forecast has yet been published. Do not invent a baseline comparison.
        r['comparison_baseline']=None;dump(R/'combined-14d-selections.json',z)
def publish():
    from scripts import stage242_combined_14d as A
    z=read(R/'combined-14d-selections.json');scope=read(R/'verified-field-scope.json');fp=read(W/'card-fingerprints.json');state=read(R/'state.json')
    assert state['score_ready'] and state['scoring_scope']=='VERIFIED_COMPLETE_FIELDS_ONLY'
    assert z['day']==TARGET and z['status']=='VERIFIED_RANKINGS' and not z['pending_race_ids']
    assert set(fp)==set(scope['eligible'])=={r['race_id'] for r in z['races']} and len(z['races'])==len(fp)
    cards=read(DATA/'racecards.json');livefp=T.fingerprint(cards);by=C.defaultdict(set)
    for h in cards['runners']:
        if h['date']==TARGET and H.active_runner(h):by[h['race_id']].add(h['horse_id'])
    for r in z['races']:
        rr=r['runners'];assert [h['rank'] for h in rr]==list(range(1,len(rr)+1))
        assert len({h['horse_id'] for h in rr})==len(rr)==r['field_size']
        assert r['selection']['horse']==rr[0]['horse'] and r['selection']['pre_off_valid'] and r['selection_status']=='RESEARCH_ONLY'
        assert abs(sum(h['estimated_win_probability'] for h in rr)-1)<1e-8
        assert A.stamp(r['selection']['published_at'])<clock(r)
    feed=P.Path('data/strategy-combined-14d.json')
    def git(*args,cwd=None):return S.check_output(['git',*args],cwd=cwd,text=True).strip()
    for attempt in range(6):
        git('fetch','origin','main');dest=P.Path(os.environ['RUNNER_TEMP'])/('verified-field-publish-'+str(attempt))
        S.run(['git','worktree','add','--detach',str(dest),'origin/main'],check=True)
        try:
            live=read(dest/'data/hpr/shards/manifest.json')
            assert live['ledger_sha256']==state['hpr']['old_ledger_sha256'],'HPR_CHANGED_SINCE_VALIDATION'
            old=read(dest/feed,{'races':[]});prior={r['race_id']:r for r in old['races'] if r['date']==TARGET}
            valid=[];held=[]
            for r in z['races']:
                rid=r['race_id']
                if rid in prior:continue
                if livefp.get(rid)!=fp[rid] or {h['horse_id'] for h in r['runners']}!=by[rid] or clock(r)<=now()+D.timedelta(seconds=45):
                    held.append({'race_id':rid,'reason':'DECLARATION_CHANGED_OR_OFF'});continue
                q={**r,'source_scoring_run':os.environ['GITHUB_RUN_ID'],'declaration_validation':'MATCHED','app_published_at':now().isoformat()}
                q['selection']=dict(r['selection'],published_at=q['app_published_at']);valid.append(q)
            if not valid:
                dump(R/'priority-publication.json',{'status':'NOTHING_NEW_SAFE_TO_PUBLISH','group':group(),'held':held});return
            added={r['race_id'] for r in valid};today=set(prior)|added
            pending=sorted(set(livefp)-today)
            out={**z,'races':sorted(old['races']+valid,key=lambda r:(r['date'],r['race_time'])),'status':'PARTIAL_VERIFIED' if pending else 'VERIFIED_RANKINGS','pending_race_ids':pending,'comparison_status':'ORIGINAL_PENDING','publication_status':'PARTIAL_VERIFIED' if pending else 'FULL_VERIFIED','publication_run_id':os.environ['GITHUB_RUN_ID']}
            # No HPR shards, original feed, historical datasets or old-day
            # rankings are modified by this scoped paper publication.
            dump(dest/feed,out)
            git('config','user.name','github-actions[bot]',cwd=dest);git('config','user.email','41898282+github-actions[bot]@users.noreply.github.com',cwd=dest)
            git('add','--',str(feed),cwd=dest)
            assert git('diff','--cached','--name-only',cwd=dest)==str(feed)
            git('commit','-m','Stage247AJ: publish verified Combined 14D fields '+group(),cwd=dest)
            assert all(clock(r)>now()+D.timedelta(seconds=15) for r in valid),'PRE_OFF_WINDOW_CLOSED'
            if S.run(['git','push','origin','HEAD:main'],cwd=dest).returncode:continue
            git('fetch','origin','main',cwd=dest);result=json.loads(git('show','origin/main:'+str(feed),cwd=dest))
            assert all(r in result['races'] for r in valid) and all(r in result['races'] for r in old['races'])
            report={'status':'PUBLISHED','target':TARGET,'group':group(),'published':len(valid),'race_ids':sorted(added),'pending_race_ids':pending,'held':held,'commit':git('rev-parse','origin/main',cwd=dest)}
            dump(R/'priority-publication.json',report);print('STAGE247_VERIFIED_FIELDS_PUBLISHED',json.dumps(report),flush=True);return
        finally:S.run(['git','worktree','remove','--force',str(dest)],check=False)
    raise RuntimeError('PUBLICATION_CONFLICT_RETRIES_EXHAUSTED')
if __name__=='__main__':
    {'prepare':prepare,'patch':patch,'score':score,'publish':publish}[sys.argv[1]]()
