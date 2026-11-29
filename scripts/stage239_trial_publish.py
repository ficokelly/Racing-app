#!/usr/bin/env python3
"""Stage239 trial orchestration: fingerprint, encrypted checkpoint manifest and
stale-protected publication. Only the target day may be replaced."""
import collections as C, datetime as D, hashlib, json, os, pathlib as P, shutil, sqlite3, subprocess as S, sys
from scripts.stage239_trial_recovery import TARGET,PREV,BASE,DATA,W,DB,REPORT,VIEWS,read,dump,sha,digest,now,active_runner
import stage87_hpr_storage as Store
MARK=DATA/('stage239-trial-completion-'+TARGET+'.json')
FEED=DATA/('stage239-trial-combined-'+TARGET+'.json')
LIVE=DATA/'strategy-roi-combined.json'
ALT=DATA/'strategy-combined-14d.json'
CARD_FIELDS=('race_id','race_time','course','race_name','type','surface','distance_f','going','race_class','pattern','horse','horse_id','sire','dam','trainer','trainer_id','jockey','jockey_id','age','sex','lbs','draw','ofr','form','last_run','headgear','performance_rating','speed_rating','course_wins','distance_wins','course_distance_wins','last_handicap_winning_mark','course_winner','distance_winner')
def fingerprint(doc):
    by=C.defaultdict(list)
    for r in doc.get('runners',[]):
        if r.get('date')==TARGET and active_runner(r):
            by[str(r['race_id'])].append({k:r.get(k) for k in CARD_FIELDS})
    return {rid:digest(sorted(rows,key=lambda x:str(x['horse_id']))) for rid,rows in by.items()}
def poll():
    doc=read(DATA/'racecards.json',{});fp=fingerprint(doc)
    W.mkdir(exist_ok=True);REPORT.mkdir(exist_ok=True)
    dump(W/'raw-cards.json',doc);dump(W/'card-fingerprints.json',fp)
    prev=read(MARK,{})
    completed=prev.get('target')==TARGET and prev.get('status')=='PUBLISHED_TRIAL' and FEED.is_file() and prev.get('trial_feed_sha256')==sha(FEED)
    current=read(DATA/'hpr/shards/manifest.json',{})
    completed=completed and prev.get('hpr_ledger_sha256')==current.get('ledger_sha256')
    completed=completed and ALT.is_file() and prev.get('combined_14d_feed_sha256')==sha(ALT)
    oldfp=prev.get('card_fingerprints',{}) if completed else {}
    pending=set(prev.get('combined_14d_pending_race_ids',[])) if completed else set()
    changed=sorted(k for k in fp if oldfp.get(k)!=fp[k] or k in pending);removed=sorted(set(oldfp)-set(fp))
    dump(W/'changes.json',{'prior_completed':bool(completed),'changed_races':changed,'removed_races':removed,'fingerprints':fp})
    if not fp:status='AWAITING_TUESDAY_CARDS'
    elif completed and not changed and not removed:status='ALREADY_PUBLISHED_UNCHANGED'
    else:status='CARDS_AVAILABLE'
    dump(REPORT/'poll.json',{'target':TARGET,'status':status,'race_count':len(fp),'changed_races':changed,'removed_races':removed,'collected_at':doc.get('collected_at')})
    print('STAGE239_POLL',status,len(fp),'changed',len(changed),'removed',len(removed),flush=True)
    with open(os.environ['GITHUB_OUTPUT'],'a') as f:print('proceed='+str(status=='CARDS_AVAILABLE').lower(),file=f)
def checkpoint():
    # The checkpoint may be reused without saving another encrypted database when
    # only a report changes. A changed declaration census is retained with it.
    state=read(REPORT/'state.json',{})
    if not DB.is_dir() or not (DB/'manifest.json').is_file():return
    old=read(DB/'manifest.json');views={}
    for v in VIEWS:
        p=DB/v/'candidate.sqlite';ref=DB/v/'candidate-reference.csv'
        with sqlite3.connect(p) as c:
            assert c.execute('pragma quick_check').fetchone()[0]=='ok' and not c.execute('pragma foreign_key_check').fetchone()
            d=c.execute('select max(race_date),count(*) from historical_races').fetchone()
            n=c.execute('select count(*) from historical_runs').fetchone()[0]
            assert d[0]<TARGET
        views[v]={'through':d[0],'races':d[1],'runners':n,'database_sha256':sha(p),'reference_sha256':sha(ref)}
    # Persist only derived control state, no plaintext licensed datasets outside the encrypted bundle.
    hpr=read(REPORT/'hpr-review-requests.json',[])
    state['hpr_retry_dates']=sorted({str(e[0]) for r in hpr for e in r.get('invalid_events',[]) if isinstance(e,list) and e and str(e[0])<TARGET})
    dump(DB/'trial-state.json',state)
    census=sha(DB/'trial-monday-cards.json') if (DB/'trial-monday-cards.json').is_file() else None
    final=sha(DB/'trial-verified-monday.json') if (DB/'trial-verified-monday.json').is_file() else None
    same=old.get('schema')=='stage239-history-v1' and old.get('views')==views and old.get('monday_census_sha256')==census and old.get('monday_final_sha256')==final
    previous=read(W/'checkpoint-input-receipt.json',{})
    manifest={'schema':'stage239-history-v1','target_exclusive':TARGET,'views':views,'monday_census_sha256':census,'monday_final_sha256':final,'source_history_run':46292321767,'production_changed':False}
    if same and previous:
        dump(REPORT/'checkpoint-manifest.json',old);dump(REPORT/'checkpoint-receipt.json',previous)
        save=False
    else:
        dump(DB/'manifest.json',manifest);dump(REPORT/'checkpoint-manifest.json',manifest);save=True
    with open(os.environ['GITHUB_OUTPUT'],'a') as f:print('save='+str(save).lower(),file=f)
    # Retry dates from a newer report may be reused even if the encrypted DB did not change.
    dump(REPORT/'state.json',state)
def subset():
    z=read(W/'effective-cards.json');chg=read(W/'changes.json')
    keep=set(chg['changed_races'])
    if not chg['prior_completed']:keep=set(fingerprint(z))
    z['runners']=[r for r in z['runners'] if r.get('date')!=TARGET or r['race_id'] in keep]
    dump(DATA/'racecards.json',z)
    with open(os.environ['GITHUB_OUTPUT'],'a') as f:print('score='+str(bool(keep)).lower(),file=f)
    print('STAGE239_SCORE_SUBSET',len(keep),flush=True)
def finalize():
    from scripts.stage239_trial_score import nap_nb
    chg=read(W/'changes.json');state=read(REPORT/'state.json');fresh=read(REPORT/'combined-selections.json',{})
    assert state['score_ready']
    fp=chg['fingerprints'];replace=set(chg['changed_races'])|set(chg['removed_races'])
    old=read(FEED,{}) if chg['prior_completed'] else {}
    rows=[r for r in old.get('races',[]) if r.get('date')==TARGET and r['race_id'] not in replace and r['race_id'] in fp]
    rows+=fresh.get('races',[])
    assert set(r['race_id'] for r in rows)==set(fp) and len(rows)==len(fp)
    cards=read(W/'effective-cards.json');actual=C.defaultdict(set)
    for r in cards['runners']:
        if r.get('date')==TARGET and active_runner(r):actual[r['race_id']].add(r['horse_id'])
    for r in rows:
        rr=r['runners'];assert {h['horse_id'] for h in rr}==actual[r['race_id']] and len(rr)==len(actual[r['race_id']])
        assert [int(h['rank']) for h in rr]==list(range(1,len(rr)+1))
        assert abs(sum(h['estimated_win_probability'] for h in rr)-1)<1e-8
        assert r['selection']['horse']==rr[0]['horse']
        assert D.datetime.fromisoformat(r['race_time'].replace('Z','+00:00'))>now()
    nap_nb(rows);rows.sort(key=lambda r:r['race_time'])
    out={**old,**fresh,'version':1,'model':'Stage196F route-first','day':TARGET,'generated_at':now().isoformat(),'status':'VALIDATED_TRIAL_CANDIDATE','races':rows,'issues':[],'model_parity_verified':False,'routing_preserved':True,'odds_used_to_select':False,'nap_nb_policy':'Stage153 original: min 5, >=13% effective score gap, max 1 NAP and 1 NB per specialist, sparse excluded'}
    dump(REPORT/'combined-selections.json',out)
    state.update(status='SELECTIONS_VALIDATED',selection_races=len(rows),selection_runners=sum(r['field_size'] for r in rows),naps=sum(r.get('nap_nb')=='NAP' for r in rows),next_bests=sum(r.get('nap_nb')=='NB' for r in rows))
    dump(REPORT/'state.json',state)
def publish():
    state=read(REPORT/'state.json');assert state['status']=='SELECTIONS_VALIDATED' and state['score_ready']
    z=read(REPORT/'combined-selections.json');assert z['day']==TARGET and not z['issues']
    alt=read(REPORT/'combined-14d-selections.json');assert alt['day']==TARGET and alt['model']=='Combined 14D'
    assert len(alt['races'])==len(z['races']) and {r['race_id'] for r in alt['races']}=={r['race_id'] for r in z['races']}
    baseraces={r['race_id']:r for r in z['races']}
    for r in alt['races']:
        b=baseraces[r['race_id']];assert {h['horse_id'] for h in r['runners']}=={h['horse_id'] for h in b['runners']}
        assert [int(h['rank']) for h in r['runners']]==list(range(1,len(r['runners'])+1)) and r['selection']['horse']==r['runners'][0]['horse']
        assert r['comparison_baseline']['rank1']==b['runners'][0]['horse'] and r['comparison_baseline']['rank2']==b['runners'][1]['horse']
        assert D.datetime.fromisoformat(r['race_time'].replace('Z','+00:00'))>now()
        assert abs(sum(h['estimated_win_probability'] for h in r['runners'])-1)<1e-8
    # Final runner-level fingerprint check after fresh collection, before writing any live data.
    fp=read(W/'card-fingerprints.json');latest=read(DATA/'racecards.json')
    assert fingerprint(latest)==fp,'Declarations changed during scoring; next iteration scores changed fields only'
    # Build and independently restore the append-only candidate HPR ledger.
    staging=W/'hpr-shards-publish';staging.mkdir(exist_ok=True)
    candidate=W/'hpr-candidate.sqlite';check=W/'hpr-independent.sqlite'
    Store.archive(candidate,staging);restored=Store.restore(staging,check)
    with sqlite3.connect(candidate) as c:assert Store.ledger(c)==(restored['total_rows'],restored['ledger_sha256'])
    assert restored['total_rows']==state['hpr']['new_rows']
    def git(*args,cwd=None):return S.check_output(['git',*args],cwd=cwd,text=True).strip()
    original_head=git('rev-parse','HEAD');base_hpr=state['hpr']['old_ledger_sha256']
    # Publish using a fresh worktree: model files were deliberately frozen in the scoring checkout.
    for attempt in range(3):
        git('fetch','origin','main');head=git('rev-parse','origin/main')
        dest=P.Path(os.environ['RUNNER_TEMP'])/('stage239-publish-'+str(attempt))
        S.run(['git','worktree','add','--detach',str(dest),head],check=True)
        try:
            d=dest/'data'
            live=read(d/'hpr/shards/manifest.json')
            assert live['ledger_sha256'] in (base_hpr,restored['ledger_sha256']),'Concurrent HPR ledger changed; refusing stale write'
            persons=read(d/'strike-rates.json',{})
            assert str(persons.get('as_of') or '')<=PREV,'Newer person statistics already published'
            # Avoid overwriting a concurrent results correction. Both data files must
            # still match the exact starting repository revision or the candidate.
            files=('data/racing-results/'+PREV+'.json','data/strike-rates.json','data/form-identity-cache.json','reports/stage32/form-rebuild-audit.json')
            # The prior-day final archive and stats are verified candidate files; compare
            # previous head blobs, never silently overwrite a different concurrent result.
            for f in files:
                candidate_file=P.Path(f)
                assert candidate_file.is_file()
                old=S.run(['git','show',original_head+':'+f],capture_output=True)
                remote=dest/f
                if remote.is_file() and (old.returncode or remote.read_bytes()!=old.stdout):
                    assert remote.read_bytes()==candidate_file.read_bytes(),('Concurrent source update; revalidate',f)
                remote.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(candidate_file,remote)
            if live['ledger_sha256']!=restored['ledger_sha256']:
                shutil.rmtree(d/'hpr/shards');shutil.copytree(staging,d/'hpr/shards')
            # Only replace the target day; preserve all other dates and settlement files.
            app=read(dest/LIVE,{'version':1,'races':[]});assert isinstance(app.get('races'),list)
            app['races']=sorted([r for r in app['races'] if r.get('date')!=TARGET]+z['races'],key=lambda r:(r.get('date',''),r.get('race_time','')))
            app.update(day=TARGET,generated_at=z['generated_at'],trial_source='Stage239',model_parity_verified=False)
            dump(dest/LIVE,app);dump(dest/FEED,z)
            # Independently version the challenger, retaining its earlier prediction dates.
            previous_alt=read(dest/ALT,{'version':1,'races':[]});assert isinstance(previous_alt.get('races'),list)
            altapp={**alt,'races':sorted([r for r in previous_alt['races'] if r.get('date')!=TARGET]+alt['races'],key=lambda r:(r.get('date',''),r.get('race_time','')))}
            dump(dest/ALT,altapp)
            done={'schema':'stage239-completion-v1','target':TARGET,'status':'PUBLISHED_TRIAL','card_fingerprints':fp,'hpr_ledger_sha256':restored['ledger_sha256'],'trial_feed_sha256':sha(dest/FEED),'combined_14d_feed_sha256':sha(dest/ALT),'combined_14d_races':len(alt['races']),'combined_14d_pending_race_ids':alt['pending_race_ids'],'run_id':os.environ['GITHUB_RUN_ID'],'races':len(z['races']),'runners':sum(r['field_size'] for r in z['races']),'published_at':now().isoformat()}
            dump(dest/MARK,done)
            git('config','user.name','github-actions[bot]',cwd=dest);git('config','user.email','41898282+github-actions[bot]@users.noreply.github.com',cwd=dest)
            git('add','--','data/hpr/shards',*files,str(LIVE),str(FEED),str(ALT),str(MARK),cwd=dest)
            if S.run(['git','diff','--cached','--quiet'],cwd=dest).returncode:
                git('commit','-m','Stage239: verified Tuesday trial inputs and combined selections',cwd=dest)
                if S.run(['git','push','origin','HEAD:main'],cwd=dest).returncode!=0:continue
            # Read back the published feed and completion marker on origin/main.
            git('fetch','origin','main',cwd=dest)
            check=json.loads(git('show','origin/main:'+str(FEED),cwd=dest));mark=json.loads(git('show','origin/main:'+str(MARK),cwd=dest))
            livefeed=json.loads(git('show','origin/main:'+str(LIVE),cwd=dest))
            assert check==z and mark==done and [r for r in livefeed['races'] if r.get('date')==TARGET]==z['races']
            altcheck=json.loads(git('show','origin/main:'+str(ALT),cwd=dest))
            assert [r for r in altcheck['races'] if r.get('date')==TARGET]==alt['races'] and sha(dest/ALT)==mark['combined_14d_feed_sha256']
            state.update(status='PUBLISHED_TRIAL',published_commit=git('rev-parse','origin/main',cwd=dest),published_hpr_rows=restored['total_rows'])
            dump(REPORT/'state.json',state);dump(REPORT/'publication.json',done)
            print('STAGE239_PUBLISHED',json.dumps(done),flush=True);return
        finally:
            S.run(['git','worktree','remove','--force',str(dest)],check=False)
    raise RuntimeError('Publication retries exhausted')
if __name__=='__main__':
    {'poll':poll,'checkpoint':checkpoint,'subset':subset,'finalize':finalize,'publish':publish}[sys.argv[1]]()
