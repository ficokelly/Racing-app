"""Stage246NL: scoped paper forecast repair from the approved pre-off checkpoint."""
import collections as C, datetime as D, json, os, pathlib as P, subprocess as S, sys
from scripts import stage239_trial_publish as T
from scripts import stage242_combined_14d as A
from scripts import stage246nh_priority as H
B=P.Path('stage239-work'); R=P.Path('stage239-output'); FEED=P.Path('data/strategy-combined-14d.json')
GROUPS={
'dc':['rac_32306190007','rac_32306585155','rac_32306120275','rac_32306135771','rac_32306122212'],
'd142':['rac_32306126086','rac_32306116401'],
'g5':['rac_32306191944'],
'a':['rac_32306193881'],
'd':['rac_32306097031','rac_32306139645'],
'classifier':['rac_32306197755','rac_32306199692','rac_32306108653','rac_32306149330']}
def group():return os.environ['REPAIR_GROUP']
def scope():
    z=A.read(FEED);assert z['day']==T.TARGET=='2026-12-01'
    old={r['race_id']:r for r in z.get('saved_stale_races',[]) if r['date']==T.TARGET}
    wanted=set(GROUPS[group()]);assert wanted<=set(old),'Target field already repaired or absent; inspect feed'
    doc=A.read('data/racecards.json');now=A.now();eligible={r['race_id'] for r in doc['runners'] if r.get('date')==T.TARGET and r['race_id'] in wanted and A.active(r) and A.stamp(r['race_time'])>now+D.timedelta(minutes=12)}
    R.mkdir(exist_ok=True);B.mkdir(exist_ok=True)
    A.dump(R/'target-scope.json',{'group':group(),'requested':sorted(wanted),'eligible':sorted(eligible),'held':sorted(wanted-eligible)})
    assert eligible,'No requested fields remain safely pre-off'
    A.dump('data/racecards.json',{**doc,'runners':[r for r in doc['runners'] if r.get('date')!=T.TARGET or r['race_id'] in eligible]})
    print('STAGE246NL_SCOPE',group(),len(eligible),flush=True)
def patch():
    H.patch()
    p=P.Path('stage196-work/engine.py');s=p.read_text()
    # Direct-only groups have no frozen specialist output; actual direct
    # ranks are independently generated and checked by H.score_direct.
    anchor="assert audit['selected']>0,'No verified picks; inspect audit'"
    assert s.count(anchor)==1
    s=s.replace(anchor,"assert audit['selected']>0 or all(r['model'] in ('A','D','D(c)') for r in results),'No verified specialist output'")
    compile(s,str(p),'exec');p.write_text(s)
def publish():
    z=A.read(R/'combined-14d-selections.json');oldfp=A.read(B/'card-fingerprints.json');fp=T.fingerprint(A.read('data/racecards.json'))
    requested=set(GROUPS[group()]);assert z['status']=='VERIFIED_RANKINGS' and not z['pending_race_ids']
    assert set(oldfp)=={r['race_id'] for r in z['races']}<=requested
    for r in z['races']:
        assert [h['rank'] for h in r['runners']]==list(range(1,len(r['runners'])+1))
        assert abs(sum(h['estimated_win_probability'] for h in r['runners'])-1)<1e-8
        assert A.stamp(r['selection']['published_at'])<A.stamp(r['race_time'])
    def git(*args,cwd=None):return S.check_output(['git',*args],cwd=cwd,text=True).strip()
    for attempt in range(8):
        git('fetch','origin','main');dest=P.Path(os.environ['RUNNER_TEMP'])/('target-publish-'+str(attempt))
        S.run(['git','worktree','add','--detach',str(dest),'origin/main'],check=True)
        try:
            now=A.now();valid=[];held=[]
            for r in z['races']:
                rid=r['race_id']
                if fp.get(rid)!=oldfp[rid] or A.stamp(r['race_time'])<=now:
                    held.append({'race_id':rid,'course':r['course'],'time':r['time'],'reason':'CHANGED_AGAIN_OR_OFF'});continue
                q=dict(r,source_scoring_run=os.environ['GITHUB_RUN_ID'],app_published_at=now.isoformat(),declaration_validation='MATCHED')
                q['selection']=dict(r['selection'],published_at=now.isoformat());valid.append(q)
            old=A.read(dest/FEED);assert old['day']==T.TARGET
            replaced={r['race_id'] for r in valid}
            assert replaced<=requested
            assert not any(r['date']==T.TARGET and r['race_id'] in replaced for r in old['races']),'Concurrent repair already published'
            before=[r for r in old['races'] if r['date']!=T.TARGET or r['race_id'] not in replaced]
            archive=[r for r in old.get('saved_stale_races',[]) if r['date']!=T.TARGET or r['race_id'] not in replaced]
            assert {r['race_id'] for r in old.get('saved_stale_races',[]) if r['date']==T.TARGET}>=replaced
            pending=sorted(set(old.get('pending_race_ids',[]))-replaced)
            out={**old,'races':sorted(before+valid,key=lambda r:(r['date'],r['race_time'])),'saved_stale_races':archive,'pending_race_ids':pending,'publication_status':'FULL_VERIFIED' if not pending else 'SAVED_SNAPSHOT_WITH_DECLARATION_CHANGES'}
            report={'group':group(),'requested':sorted(requested),'scored':len(z['races']),'published':len(valid),'held':held,'pending_race_ids':pending,'preserved_existing':len(before)}
            A.dump(R/'target-publication.json',report)
            assert valid,'No current verified fields to publish; retain saved forecasts'
            A.dump(dest/FEED,out)
            git('config','user.name','github-actions[bot]',cwd=dest);git('config','user.email','41898282+github-actions[bot]@users.noreply.github.com',cwd=dest)
            git('add','--',str(FEED),cwd=dest);git('commit','-m','Stage246NL: publish verified targeted paper forecasts '+group(),cwd=dest)
            if S.run(['git','push','origin','HEAD:main'],cwd=dest).returncode:continue
            git('fetch','origin','main',cwd=dest);check=json.loads(git('show','origin/main:'+str(FEED),cwd=dest))
            assert all(r in check['races'] for r in before+valid)
            assert not any(r['race_id'] in replaced and r['date']==T.TARGET for r in check.get('saved_stale_races',[]))
            report.update(status='PUBLISHED',commit=git('rev-parse','origin/main',cwd=dest));A.dump(R/'target-publication.json',report)
            print('STAGE246NL_PUBLISHED',json.dumps(report),flush=True);return
        finally:S.run(['git','worktree','remove','--force',str(dest)],check=False)
    raise RuntimeError('Target publication retries exhausted')
if __name__=='__main__':
    {'scope':scope,'patch':patch,'publish':publish}[sys.argv[1]]()
