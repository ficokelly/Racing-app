#!/usr/bin/env python3
"""Stage247: resume verified Wednesday results, and publish the frozen 14D paper feed first.

No inferred results, changed model weights, post-off scores, or replacement of
another date's forecasts. The same complete-day and HPR readiness checks apply.
"""
import collections as C, datetime as D, hashlib, json, os, pathlib as P, shutil, sqlite3, subprocess as S, sys
from scripts import stage247_controller as Controller

T=Controller.normalized()
from scripts import stage239_trial_publish as Publish
W,DB,OUT,DATA=T.W,T.DB,T.REPORT,T.DATA
TARGET,PREV=T.TARGET,T.PREV
CENSUS={
    'haydock':'12:05 12:35 13:05 13:35 14:05 14:40 15:13',
    'catterick':'12:20 12:50 13:20 13:50 14:20 14:50 15:22',
    'southwell':'13:25 13:55 14:30 15:00 15:30 16:00 16:30 17:00 17:30',
    'newcastle':'15:18 15:50 16:20 16:50 17:20 17:50 18:20 18:50 19:20',
    'dundalk':'15:40 16:10 16:40 17:10 17:40 18:10 18:45',
}
CENSUS_SOURCES=['https://www.racingpost.com/racecards/2026-12-02/','https://paddocksense.com/racing/2026-12-02/']
def preoff(rows,margin=0):
    assert rows and all(D.datetime.fromisoformat(r['race_time'].replace('Z','+00:00'))>T.now()+D.timedelta(seconds=margin) for r in rows),'PRE_OFF_WINDOW_CLOSED'
def output(k,v):
    Controller.output(k,str(v).lower())
def already_done():
    z=T.read(DATA/'racecards.json',{}); m=T.read(Publish.MARK,{})
    live=T.read(DATA/'hpr/shards/manifest.json',{})
    valid=(m.get('target')==TARGET and m.get('status')=='PUBLISHED_TRIAL' and
           m.get('card_fingerprints')==Publish.fingerprint(z) and
           m.get('hpr_ledger_sha256')==live.get('ledger_sha256') and
           not m.get('combined_14d_pending_race_ids') and
           Publish.FEED.is_file() and Publish.ALT.is_file() and
           T.sha(Publish.FEED)==m.get('trial_feed_sha256') and T.sha(Publish.ALT)==m.get('combined_14d_feed_sha256'))
    if valid:
        base=T.read(Publish.FEED);alt=T.read(Publish.ALT)
        assert base['day']==TARGET and alt['model']=='Combined 14D'
        br={r['race_id']:r for r in base['races'] if r['date']==TARGET}
        ar={r['race_id']:r for r in alt['races'] if r['date']==TARGET}
        assert set(br)==set(ar)==set(m['card_fingerprints']) and len(br)==m['races']
        for k,r in ar.items():
            assert {h['horse_id'] for h in r['runners']}=={h['horse_id'] for h in br[k]['runners']}
        T.dump(OUT/'state.json',{'target':TARGET,'status':'ALREADY_PUBLISHED_UNCHANGED','races':len(ar),'marker':m})
        print('STAGE247_PRIORITY_ALREADY_PUBLISHED',len(ar),flush=True)
    return valid
def resume_form():
    # The encrypted checkpoint's actual result bytes and its manifest must agree.
    m=T.read(DB/'manifest.json')
    old=T.read(DB/'trial-state.json',{})
    prior=T.read(DB/'trial-verified-monday.json')
    assert m['target_exclusive']==TARGET and prior and prior['date']==PREV
    assert T.sha(DB/'trial-verified-monday.json')==m['monday_final_sha256']
    assert T.sha(DB/'trial-monday-cards.json')==m['monday_census_sha256']
    assert old.get('target')==TARGET and old.get('monday_final_races')==39 and not old.get('monday_pending')
    assert all(v['complete'] and v['expected']==v['matched'] for v in old['monday'].values())
    z,active,target,previous,errors=T.card_snapshot()
    assert not errors and len(previous)==39,errors
    preoff(active,600)
    expected={(c,60*int(t[:2])+int(t[3:])) for c,ts in CENSUS.items() for t in ts.split()}
    actual={(k[1],k[2]) for k in target}
    census={'target':TARGET,'expected':len(expected),'actual':len(actual),'missing':sorted(expected-actual),'unexpected':sorted(actual-expected),'sources':CENSUS_SOURCES,'scope':'Independent published race-slot census; fresh provider runner identities audited separately.'}
    T.dump(OUT/'independent-fixture-census.json',census)
    assert len(expected)==39 and actual==expected,('INDEPENDENT_FIXTURE_CENSUS_CONFLICT',census)
    finals0=prior['results']
    assert len(finals0)==39 and all(T.S.trusted(r) and T.rank_complete(T.states(r['runners'])) and not any(T.S.state(h)[0]=='UNKNOWN' for h in r['runners']) for r in finals0)
    ev=T.evidence()
    finals,held,outcomes=T.monday_results(previous,{PREV:finals0},ev)
    assert len(finals)==39 and not held,('FRESH_DECLARATION_RESULT_CONFLICT',held)
    def signature(r):return T.venue(r['course']),tuple(sorted(T.states(r['runners']).items()))
    wanted=C.Counter(signature(r) for r in finals0)
    assert C.Counter(signature(r) for r in finals)==wanted and all(n==1 for n in wanted.values())
    overlaps=T.overlap(active,previous)
    for o in overlaps:
        assert o['status']!='OVERLAP_IDENTITY_CONFLICT'
        st=outcomes.get(o['horse_id'])
        assert st and st!='UNKNOWN',o
        o['status']='VERIFIED_MONDAY_NONSTARTER' if st in ('NR','ABANDONED') else 'RAN_MONDAY'
    initial=T.read(DB/'trial-tuesday-initial.json',{})
    effective=[]
    for r in active:
        card=dict(r);o=outcomes.get(r['horse_id'])
        if o not in (None,'NR','ABANDONED','UNKNOWN'):card['last_run']=1
        elif o in ('NR','ABANDONED') and T.E.expected(card,TARGET)==PREV:
            p=initial.get(card['horse_id'],{})
            assert p.get('expected') and p['expected']<PREV,('NONSTARTER_PREVIOUS_FORM_UNVERIFIED',card['horse'])
            card['last_run']=p['last_run']
        effective.append(card)
    monday={};reviews={};gaps={}
    n=sum(len(T.states(r['runners'])) for r in finals)
    for v in T.VIEWS:
        db=DB/v/'candidate.sqlite';ref=DB/v/'candidate-reference.csv'
        with sqlite3.connect(db) as c:
            assert c.execute('pragma quick_check').fetchone()==('ok',)
            assert not c.execute('pragma foreign_key_check').fetchone()
            rows=c.execute('select r.id,r.course,u.horse_name,u.finish_pos,u.outcome from historical_races r join historical_runs u on r.id=u.race_id where r.race_date=?',(PREV,)).fetchall()
            by=C.defaultdict(list)
            for rid,co,horse,pos,outcome in rows:
                st=T.S.state({'position':pos,'status':outcome})
                if st[0]!='NR':by[(rid,T.venue(co))].append((T.V.n(horse),st))
            assert all(len(rr)==len(dict(rr)) for rr in by.values())
            got=C.Counter((co,tuple(sorted(rr))) for (rid,co),rr in by.items())
            assert got==wanted,('PREVIOUS_DAY_DB_FIELD_CONFLICT',v,len(got),len(wanted))
        monday[v]={'expected':n,'matched':n,'complete':True,'mismatches':[],'extra':[]}
        review=T.audit(db,ref,effective,overlaps,True,ev)[0]
        assert len(review)==len(active)
        reviews[v]=review;gaps[v]=T.review_gaps(review)
        T.dump(OUT/(v+'-form-review.json'),review)
    ready=not any(gaps.values())
    s={**old,'status':'FORM_READY' if ready else 'TARGETED_RECOVERY_REQUIRED','score_ready':False,
       'target':TARGET,'prior_day':PREV,'races':len(target),'active_runners':len(active),'card_collected_at':z['collected_at'],
       'monday_declared_races':len(previous),'monday_final_races':len(finals),'monday_pending':[],
       'monday':monday,'overlap':overlaps,'form_gaps':{v:len(g) for v,g in gaps.items()},
       'form_status':{v:dict(C.Counter(r['status'] for r in rr)) for v,rr in reviews.items()},
       'card_errors':[],'history_changed':False,'card_census_scope':census['scope'],'independent_fixture_census':census,
       'recovery_mode':'VERIFIED_CHECKPOINT_READBACK_FRESH_FORM_AUDIT'}
    T.dump(OUT/'state.json',s);T.dump(OUT/'review-requests.json',[{'view':v,**r} for v,g in gaps.items() for r in g])
    T.dump(W/'effective-cards.json',{**z,'runners':[r for r in z['runners'] if r['date']!=TARGET]+effective})
    T.dump(W/'verified-monday.json',{'date':PREV,'results':finals})
    T.dump(DB/'trial-verified-monday.json',{'date':PREV,'results':finals})
    print('STAGE247_PRIORITY_FORM',json.dumps({'races':len(target),'prior_results':len(finals),'starters':n,'form_gaps':s['form_gaps'],'overlap':overlaps},default=str),flush=True)
    output('form_ready',ready)
def features():
    # A previous run may already have built a Wednesday HPR candidate before
    # failing later in scoring. Reuse it only after exact checksum, coverage,
    # pedigree/date and unchanged-history verification; otherwise use the
    # controller's normal incremental HPR replay on the verified checkpoint.
    from scripts import stage239_trial_hpr as H
    original=H.main
    def reuse_or_replay():
        p=T.read(W/'prior/hpr-summary.json',{});check=T.read(W/'prior/candidate-hpr-checksum.json',{})
        m=T.read(DB/'manifest.json');candidate=DB/'candidate-hpr.sqlite'
        live=T.read(DATA/'hpr/shards/manifest.json')
        # Never reuse a candidate over a newer production ledger. The original
        # replay restores the published shards with digest verification, checks
        # exact historical event links and preserves every live row.
        if live['total_rows']>p.get('new_rows',0) or (live['total_rows']==p.get('new_rows',0) and live['ledger_sha256']!=p.get('replay_base_ledger_sha256',p.get('old_ledger_sha256'))):
            return original()
        if not (p.get('target')==TARGET and p.get('status')=='HPR_READY' and p.get('original_preserved') and p.get('idempotent') and
                check.get('target')==TARGET and check.get('sha256')==m.get('candidate_hpr_sha256')==T.sha(candidate) and
                all(x.get('gaps')==0 for x in p.get('views',{}).values()) and T.read(W/'prior/hpr-review-requests.json',None)==[]):
            return original()
        if any(T.sha(DB/v/'candidate.sqlite')!=m['views'][v]['database_sha256'] or T.sha(DB/v/'candidate-reference.csv')!=m['views'][v]['reference_sha256'] for v in T.VIEWS):
            return original()
        cards=[r for r in T.read(W/'effective-cards.json')['runners'] if r['date']==TARGET and T.active_runner(r)]
        assert cards and len({r['horse_id'] for r in cards})==len(cards)
        reused={}
        with H.Store.read_db(candidate) as c:
            n,ledger=H.Store.ledger(c)
            if n!=p['new_rows'] or c.execute('select 1 from hpr_ratings where race_date>=? limit 1',(TARGET,)).fetchone():return original()
            for v in T.VIEWS:
                rows=T.read(W/'prior'/(v+'-hpr-review.json'),[])
                old={r['horse_id']:r for r in rows}
                form={r['horse_id']:r for r in T.read(OUT/(v+'-form-review.json'))}
                out=[]
                for card in cards:
                    hid=card['horse_id'];f=form[hid];r=old.get(hid);k=H.identity(card);expected=f.get('eligible_latest')
                    if not r or r.get('status')!='VERIFIED' or r.get('expected')!=expected or r.get('latest_verified_hpr')!=expected:return original()
                    if not k:return original()
                    actual=c.execute('select max(race_date) from hpr_ratings where horse_key=? and model_version=? and race_date<?',(k,H.H.VERSION,TARGET)).fetchone()[0]
                    if actual!=expected:return original()
                    if not expected and f['status'] not in ('VERIFIED_DEBUTANT','POINT_TO_POINT_EXCLUDED','FRENCH_FORM_EXCLUDED'):return original()
                    out.append(r)
                reused[v]=out
        shutil.copy2(candidate,H.CAND)
        for v,rr in reused.items():T.dump(OUT/(v+'-hpr-review.json'),rr)
        h={**p,'old_rows':n,'old_ledger_sha256':ledger,'new_rows':n,'changes':{'inserted':0,'revised':0},'views':{v:{'active':len(cards),'verified':len(cards),'gaps':0} for v in T.VIEWS},'reused_verified_checkpoint':True}
        T.dump(OUT/'hpr-summary.json',h);T.dump(OUT/'hpr-review-requests.json',[])
        print('STAGE247_PRIORITY_HPR_REUSED',n,len(cards),flush=True)
    H.main=reuse_or_replay
    try:
        Controller.features()
        h=T.read(OUT/'hpr-summary.json',{})
        if h:
            with H.Store.read_db(W/'hpr-candidate.sqlite') as c:
                assert not c.execute('select 1 from hpr_ratings where race_date>=? limit 1',(TARGET,)).fetchone(),'TARGET_DAY_HPR_PRESENT'
            live=T.read(DATA/'hpr/shards/manifest.json')
            assert h['old_ledger_sha256']==live['ledger_sha256'],'HPR_SOURCE_LEDGER_MISMATCH'
    finally:H.main=original
def publish_new():
    # Same validation contract as Stage239 publish; the original feed is NOT
    # modified in this transaction. It is published separately afterwards.
    state=T.read(OUT/'state.json');base=T.read(OUT/'combined-selections.json');alt=T.read(OUT/'combined-14d-selections.json')
    assert state['score_ready'] and state['status']=='SELECTIONS_VALIDATED' and not any(state['form_gaps'].values())
    assert state['hpr']['status']=='HPR_READY' and all(v['gaps']==0 for v in state['hpr']['views'].values())
    assert state['people']['people_ready'] and not state['people']['coverage_requests'] and all(v['complete'] for v in state['monday'].values())
    assert base['day']==alt['day']==TARGET and not base['issues'] and alt['model']=='Combined 14D' and not alt['pending_race_ids']
    br={r['race_id']:r for r in base['races']};ar={r['race_id']:r for r in alt['races']}
    fp=T.read(W/'card-fingerprints.json');latest=T.read(DATA/'racecards.json')
    assert set(br)==set(ar)==set(fp)==set(Publish.fingerprint(latest)) and Publish.fingerprint(latest)==fp
    assert len(br)==len(base['races'])==len(alt['races'])==39
    preoff(list(ar.values()),60)
    for k,r in ar.items():
        b=br[k];rr=r['runners']
        assert r['alternate_status'] in ('APPLIED','UNCHANGED') and r['selection_status']=='RESEARCH_ONLY'
        assert {h['horse_id'] for h in rr}=={h['horse_id'] for h in b['runners']} and len(rr)==len(b['runners'])==len({h['horse_id'] for h in rr})
        assert [int(h['rank']) for h in rr]==list(range(1,len(rr)+1)) and r['selection']['horse']==rr[0]['horse']
        assert r['comparison_baseline']['rank1']==b['runners'][0]['horse'] and r['comparison_baseline']['rank2']==b['runners'][1]['horse']
        assert abs(sum(h['estimated_win_probability'] for h in rr)-1)<1e-8
        assert D.datetime.fromisoformat(r['selection']['published_at'].replace('Z','+00:00'))<D.datetime.fromisoformat(r['race_time'].replace('Z','+00:00'))
    staging=W/'hpr-shards-priority';candidate=W/'hpr-candidate.sqlite';readback=W/'hpr-priority-readback.sqlite'
    Publish.Store.archive(candidate,staging);restored=Publish.Store.restore(staging,readback)
    with sqlite3.connect(candidate) as c:assert Publish.Store.ledger(c)==(restored['total_rows'],restored['ledger_sha256'])
    assert restored['total_rows']==state['hpr']['new_rows']
    def git(*args,cwd=None):return S.check_output(['git',*args],cwd=cwd,text=True).strip()
    original_head=git('rev-parse','HEAD');base_hpr=state['hpr']['old_ledger_sha256']
    marker=DATA/('stage247-priority-14d-'+TARGET+'.json')
    for attempt in range(3):
        preoff(list(ar.values()),60)
        git('fetch','origin','main');head=git('rev-parse','origin/main')
        dest=P.Path(os.environ['RUNNER_TEMP'])/('stage247-priority-'+str(attempt))
        S.run(['git','worktree','add','--detach',str(dest),head],check=True)
        try:
            live=T.read(dest/'data/hpr/shards/manifest.json')
            assert live['ledger_sha256'] in (base_hpr,restored['ledger_sha256']),'CONCURRENT_HPR_CHANGE'
            persons=T.read(dest/'data/strike-rates.json',{})
            assert str(persons.get('as_of') or '')<=PREV
            files=('data/racing-results/'+PREV+'.json','data/strike-rates.json','data/form-identity-cache.json','reports/stage32/form-rebuild-audit.json')
            for f in files:
                candidate_file=P.Path(f);assert candidate_file.is_file()
                old=S.run(['git','show',original_head+':'+f],capture_output=True);remote=dest/f
                if remote.is_file() and (old.returncode or remote.read_bytes()!=old.stdout):
                    assert remote.read_bytes()==candidate_file.read_bytes(),('CONCURRENT_SOURCE_CHANGE',f)
                remote.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(candidate_file,remote)
            if live['ledger_sha256']!=restored['ledger_sha256']:
                shutil.rmtree(dest/'data/hpr/shards');shutil.copytree(staging,dest/'data/hpr/shards')
            prev=T.read(dest/Publish.ALT,{'races':[]});assert isinstance(prev['races'],list)
            merged={**alt,'races':sorted([r for r in prev['races'] if r.get('date')!=TARGET]+alt['races'],key=lambda r:(r.get('date',''),r.get('race_time','')))}
            T.dump(dest/Publish.ALT,merged)
            receipt={'target':TARGET,'status':'PUBLISHED_14D_FIRST','research_only':True,'run_id':os.environ['GITHUB_RUN_ID'],'races':len(ar),'runners':sum(r['field_size'] for r in ar.values()),'card_fingerprints':fp,'hpr_ledger_sha256':restored['ledger_sha256'],'combined_14d_feed_sha256':T.sha(dest/Publish.ALT),'published_at':T.now().isoformat(),'original_feed_modified':False}
            T.dump(dest/marker,receipt)
            git('config','user.name','github-actions[bot]',cwd=dest);git('config','user.email','41898282+github-actions[bot]@users.noreply.github.com',cwd=dest)
            git('add','--','data/hpr/shards',*files,str(Publish.ALT),str(marker),cwd=dest)
            assert not git('diff','--cached','--name-only','--',str(Publish.LIVE),str(Publish.FEED),str(Publish.MARK),cwd=dest)
            preoff(list(ar.values()),30)
            if S.run(['git','diff','--cached','--quiet'],cwd=dest).returncode:
                git('commit','-m','Stage247: publish verified Combined 14D paper feed first',cwd=dest)
                preoff(list(ar.values()),15)
                if S.run(['git','push','origin','HEAD:main'],cwd=dest).returncode:continue
            git('fetch','origin','main',cwd=dest)
            readalt=json.loads(git('show','origin/main:'+str(Publish.ALT),cwd=dest))
            assert [r for r in readalt['races'] if r['date']==TARGET]==alt['races']
            assert json.loads(git('show','origin/main:'+str(marker),cwd=dest))==receipt
            T.dump(OUT/'priority-publication.json',receipt)
            print('STAGE247_PRIORITY_14D_PUBLISHED',json.dumps(receipt),flush=True);return
        finally:S.run(['git','worktree','remove','--force',str(dest)],check=False)
    raise RuntimeError('PRIORITY_PUBLICATION_RETRIES_EXHAUSTED')
def patch_controller():
    """Use a newer digest-proven HPR checkpoint, not a stale baseline."""
    p=P.Path('scripts/stage247_controller.py');s=p.read_text()
    def replace(a,b):
        nonlocal s
        assert s.count(a)==1,('CHANGED_CONTROLLER_ANCHOR',a[:140])
        s=s.replace(a,b,1)
    replace("    baseline=read(W/'baseline/hpr-summary.json')","\n".join([
        "    baseline_dir=W/'baseline'",
        "    baseline=read(baseline_dir/'hpr-summary.json')",
        "    prior=read(W/'prior/hpr-summary.json',{})",
        "    prior_check=read(W/'prior/candidate-hpr-checksum.json',{})",
        "    if prior.get('target')==TARGET and prior_check.get('target')==TARGET and prior_check.get('sha256')==sha(DB/'candidate-hpr.sqlite')==read(DB/'manifest.json').get('candidate_hpr_sha256'):",
        "        baseline_dir=W/'prior'",
        "        baseline=prior",
    ]))
    # A newer published ledger is the authoritative replay base. The original
    # append-only checkpoint handoff applies only when production is behind.
    replace("    inherited=None\n    if live['ledger_sha256']!=sha0 and live.get('total_rows',0)<baseline['new_rows']:", "\n".join([
        "    inherited=None",
        "    if live['ledger_sha256']!=sha0 and live.get('total_rows',0)>=baseline['new_rows']:",
        "        print('STAGE247_HPR_NEWER_LIVE_REPLAY',live['total_rows'],live['ledger_sha256'],baseline['new_rows'],flush=True)",
        "    if live['ledger_sha256']!=sha0 and live.get('total_rows',0)<baseline['new_rows']:",
    ]))
    replace("check=read(W/'baseline/candidate-hpr-checksum.json')","check=read(baseline_dir/'candidate-hpr-checksum.json')")
    replace("assert baseline['target']==PREV and baseline['status']=='HPR_READY' and baseline['original_preserved'] and baseline['idempotent']","assert baseline['target'] in (PREV,TARGET) and baseline['status'] in ('HPR_READY','HPR_RECOVERY_REQUIRED') and baseline['original_preserved'] and baseline['idempotent']")
    replace("assert all(v['gaps']==0 for v in baseline['views'].values())","assert baseline['target']==TARGET or (baseline['status']=='HPR_READY' and all(v['gaps']==0 for v in baseline['views'].values()))")
    replace("assert check['target']==PREV and sha(candidate)==check['sha256']==manifest['candidate_hpr_sha256']","assert check['target']==baseline['target'] and sha(candidate)==check['sha256']==manifest['candidate_hpr_sha256']")
    replace("assert live['ledger_sha256']==baseline['old_ledger_sha256'] and live['total_rows']==baseline['old_rows']","assert live['ledger_sha256']==baseline['old_ledger_sha256'] and live['total_rows']==baseline.get('inherited_checkpoint',{}).get('production_rows',baseline['old_rows'])")
    replace("(PREV,)).fetchone()\n            c.execute('attach database ? as live'","(baseline['target'],)).fetchone()\n            c.execute('attach database ? as live'")
    compile(s,str(p),'exec');p.write_text(s)
    print('STAGE247_PRIORITY_HPR_HANDOFF_PATCH_PASS',flush=True)
def patch_engine():
    """Extract each pinned model artifact exactly once, with a successful receipt.
    A partial extraction cannot be silently reused. Recipes and ranks unchanged.
    """
    p=P.Path('stage196-work/engine.py');s=p.read_text()
    old="dest.mkdir(parents=True,exist_ok=True);S.run(['gh','run','download',str(run),'--repo',os.environ['GITHUB_REPOSITORY'],'--name',name,'--dir',str(dest)],check=True,timeout=1200)"
    new="\n ".join([
        "receipt={'run':str(run),'name':name}",
        "marker=dest/'.stage247-download.json'",
        "if marker.is_file():",
        " assert json.loads(marker.read_text())==receipt,'Frozen artifact identity conflict'",
        " return",
        "assert not dest.exists() or not any(dest.iterdir()),'Unverified prior artifact extraction'",
        "tmp=dest.with_name(dest.name+'.downloading')",
        "shutil.rmtree(tmp,ignore_errors=True);tmp.mkdir(parents=True)",
        "S.run(['gh','run','download',str(run),'--repo',os.environ['GITHUB_REPOSITORY'],'--name',name,'--dir',str(tmp)],check=True,timeout=1200)",
        "(tmp/marker.name).write_text(json.dumps(receipt))",
        "if dest.exists():dest.rmdir()",
        "tmp.rename(dest)",
    ])
    assert s.count(old)==1
    s=s.replace(old,new,1)
    compile(s,str(p),'exec');p.write_text(s)
    proof=T.read(P.Path('stage196-output/source-provenance.json'))
    proof['engine_sha256_after_transport_fix']=T.sha(p)
    proof['transport_fix']='Atomic pinned artifact extraction; verified receipt reuse only.'
    T.dump(P.Path('stage196-output/source-provenance.json'),proof)
    print('STAGE247_PRIORITY_FROZEN_ARTIFACT_PATCH_PASS',flush=True)
if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='already':sys.exit(0 if already_done() else 1)
    {'resume':resume_form,'features':features,'publish-new':publish_new,'patch-controller':patch_controller,'patch-engine':patch_engine}[mode]()
