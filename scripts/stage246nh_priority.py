"""Stage246NH: paper-only priority challenger, no baseline forecast dependency."""
import collections as C, csv, json, os, pathlib as P, shutil, subprocess as S, sys
from scripts import stage242_combined_14d as A
from scripts import stage239_trial_publish as T
from scripts import stage239_trial_score as Q
W=P.Path('stage196-work'); O=P.Path('stage196-output'); R=P.Path('stage239-output'); B=P.Path('stage239-work')
def patch():
    p=W/'engine.py';s=A.patch_specialist(p.read_text())
    def once(a,b):
        nonlocal s
        assert s.count(a)==1,(a,s.count(a))
        s=s.replace(a,b,1)
    # Independent clean extraction directory avoids the G2/G5 collision.
    once("g3=W/'g3';g5=W/'g5';download(", "g3=W/'g3-for-g5';g5=W/'g5';download(")
    once("if model.startswith('E92_'):return 'E92'","if model in ('A','D','D(c)'):return 'direct_'+model\n if model.startswith('E92_'):return 'E92'")
    # Direct models run after the frozen specialist recipes, using current adapters.
    once("for family in sorted(family_fields,key=lambda f:min(k[2] for k in family_fields[f])):","for family in sorted(family_fields,key=lambda f:min(k[2] for k in family_fields[f])):\n if family.startswith('direct_'):continue")
    once("if audit['selected']!=len(results):raise SystemExit('PARTIAL COVERAGE: valid selections preserved; inspect missing races')","assert all(r['status']=='PAPER_SELECTION' or (r['model'] in ('A','D','D(c)') and r['status']=='NO_EXACT_MODEL_OUTPUT') for r in results),'Unexpected specialist coverage gap'")
    compile(s,str(p),'exec');p.write_text(s)
    routes=A.read(W/'routes.json');A.dump(R/'original-routes.json',routes)
    for k,v in A.read(A.CONF)['overrides'].items():
        routes[k].update({a:b for a,b in v.items() if a!='family'})
    A.dump(W/'routes.json',routes)
    print('STAGE246NH_PRIORITY_ROUTES_READY',flush=True)
def score_direct():
    conf=A.read(A.CONF);over=conf['overrides'];state=A.read(R/'state.json');day=state['target']
    assert state['score_ready'] and day=='2026-12-01'
    doc=A.read(B/'effective-cards.json');bundle=A.read(A.DATA/'stage225-calibration-parameters.json')
    assert bundle['parity']['status']=='PASS' and bundle['history_through']<day
    cards=C.defaultdict(list)
    for h in doc['runners']:
        if h.get('date')==day and A.active(h):cards[A.key(h)].append(h)
    summary=list(csv.DictReader((O/'interim-combined.csv').open()))
    full=list(csv.DictReader((O/'all-runners.csv').open()))
    by=C.defaultdict(list)
    for h in full:by[A.key(h)].append(h)
    assert len(summary)==len(cards) and {A.key(r) for r in summary}==set(cards)
    # Keep baseline comparison empty for new-only publication. Do not invent ranks.
    A.snapshot=lambda _:None
    base={}; todo=C.defaultdict(list);out=[]
    for r in summary:
        k=A.key(r);hs=cards[k];first=hs[0];rt=r['race_type'];spec=over.get(rt)
        assert A.stamp(first['race_time'])>A.now() and all(h['race_id']==first['race_id'] for h in hs)
        assert r['model']==(spec['model'] if spec else A.read(R/'original-routes.json')[rt]['model'])
        b={'date':day,'race_id':first['race_id'],'race_time':first['race_time'],'course':r['course'],'time':r['time'],'race_name':r['race_name'],'race_type':rt,'race_group':'aw' if rt.startswith('AW_') else 'flat' if rt.startswith('TURF_') else 'jumps','field_size':len(hs),'runners':[{'horse':h['horse'],'horse_id':h['horse_id'],'trainer':h.get('trainer'),'jockey':h.get('jockey'),'official_rating':h.get('ofr'),'age':h.get('age'),'weight':h.get('lbs'),'draw':h.get('draw')} for h in hs],'probability_calibration_source_run':bundle['source_run'],'candidate_history':True}
        base[k]=b
        if spec and spec['family'] in ('A','D','Dc'):todo[spec['family']].append(b)
    # Export unchanged-route fields with their original probability method.
    unchanged=[r for r in summary if r['race_type'] not in over]
    if unchanged:
        oldcards=(A.DATA/'racecards.json').read_bytes();oldsum=(O/'interim-combined.csv').read_bytes();oldfull=(O/'all-runners.csv').read_bytes()
        def write(p,rr):
            with p.open('w',newline='') as f:
                wr=csv.DictWriter(f,fieldnames=list(rr[0]));wr.writeheader();wr.writerows(rr)
        try:
            ks={A.key(r) for r in unchanged}; ids={base[k]['race_id'] for k in ks}
            A.dump(A.DATA/'racecards.json',A.card_subset(doc,ids,day))
            write(O/'interim-combined.csv',unchanged);write(O/'all-runners.csv',[h for h in full if A.key(h) in ks])
            Q.export()
            out.extend(A.fallback(r,None) for r in A.read(R/'combined-selections.json')['races'])
        finally:
            (A.DATA/'racecards.json').write_bytes(oldcards);(O/'interim-combined.csv').write_bytes(oldsum);(O/'all-runners.csv').write_bytes(oldfull)
            A.dump(R/'state.json',state)
    ranked={}
    saved=(A.DATA/'racecards.json').read_bytes()
    protected=['strategy-probabilities.json','strategy-d-probabilities.json','strategy-d-history.json','strategy-d-results.json','strategy-z-probabilities.json','strategy-z-paper-history.json','strategy-z-results.json','strategy-dc-probabilities.json','strategy-dc-schedule.json','strike-rates.json','form-identity-cache.json']
    backups={n:(A.DATA/n).read_bytes() if (A.DATA/n).exists() else None for n in protected}
    try:
        for family,rs in todo.items():
            ranked.update(A.run_direct(family,rs,doc,day,B/'restored/shared/candidate.sqlite',R/'challenger'/family))
    finally:
        (A.DATA/'racecards.json').write_bytes(saved)
        for n,b in backups.items():
            if b is None:(A.DATA/n).unlink(missing_ok=True)
            else:(A.DATA/n).write_bytes(b)
    for r in summary:
        rt=r['race_type'];spec=over.get(rt)
        if not spec:continue
        k=A.key(r);rr=ranked.get(k) if spec['family'] in ('A','D','Dc') else by.get(k)
        assert rr,('NO_EXACT_CHALLENGER_OUTPUT',k,spec)
        if spec['family'] not in ('A','D','Dc'):
            assert r['status']=='PAPER_SELECTION' and all(h['model']==spec['model'] for h in rr)
        out.append(A.validate_rank(base[k],rr,spec['model'],rt,bundle,spec,'priority:'+spec['family']))
    A.finish({'races':list(base.values())},out,[],conf,day)
    z=A.read(R/'combined-14d-selections.json')
    assert z['status']=='VERIFIED_RANKINGS' and not z['pending_race_ids']
    assert len(z['races'])==len(cards)
    print('STAGE246NH_PRIORITY_COMPLETE',len(z['races']),flush=True)
def publish():
    z=A.read(R/'combined-14d-selections.json');day=z['day'];fp=A.read(B/'card-fingerprints.json')
    assert z['status']=='VERIFIED_RANKINGS' and not z['pending_race_ids'] and z['races']
    assert T.fingerprint(A.read(A.DATA/'racecards.json'))==fp,'DECLARATIONS_CHANGED'
    assert set(fp)=={r['race_id'] for r in z['races']}
    assert all(A.stamp(r['race_time'])>A.now() and r['selection']['pre_off_valid'] for r in z['races'])
    for r in z['races']:
        assert [h['rank'] for h in r['runners']]==list(range(1,len(r['runners'])+1))
        assert abs(sum(h['estimated_win_probability'] for h in r['runners'])-1)<1e-8
    def git(*args,cwd=None):return S.check_output(['git',*args],cwd=cwd,text=True).strip()
    run=os.environ['GITHUB_RUN_ID'];path='data/strategy-combined-14d.json'
    for attempt in range(3):
        git('fetch','origin','main');dest=P.Path(os.environ['RUNNER_TEMP'])/('priority-publish-'+str(attempt))
        S.run(['git','worktree','add','--detach',str(dest),'origin/main'],check=True)
        try:
            old=A.read(dest/path,{'races':[]});out={**z,'races':sorted([r for r in old['races'] if r['date']!=day]+z['races'],key=lambda r:(r['date'],r['race_time'])),'publication_run_id':run,'comparison_status':'ORIGINAL_PENDING'}
            assert all(A.stamp(r['race_time'])>A.now() for r in z['races'])
            A.dump(dest/path,out)
            git('config','user.name','github-actions[bot]',cwd=dest);git('config','user.email','41898282+github-actions[bot]@users.noreply.github.com',cwd=dest)
            git('add','--',path,cwd=dest)
            git('commit','-m','Stage246NH: publish verified Combined 14D paper forecasts first',cwd=dest)
            if S.run(['git','push','origin','HEAD:main'],cwd=dest).returncode:continue
            git('fetch','origin','main',cwd=dest);check=json.loads(git('show','origin/main:'+path,cwd=dest))
            assert check['publication_run_id']==run and [r for r in check['races'] if r['date']==day]==z['races']
            A.dump(R/'priority-publication.json',{'status':'PUBLISHED','target':day,'run_id':run,'races':len(z['races']),'fingerprints':fp,'commit':git('rev-parse','origin/main',cwd=dest)})
            print('STAGE246NH_PUBLISHED',len(z['races']),flush=True);return
        finally:S.run(['git','worktree','remove','--force',str(dest)],check=False)
    raise RuntimeError('Publication retries exhausted')
def attach_old():
    # The original scorer has finished; keep the already-published challenger rankings.
    z=A.read(A.DATA/'strategy-combined-14d.json');day='2026-12-01'
    assert z['day']==day and z['status']=='VERIFIED_RANKINGS' and not z['pending_race_ids']
    assert str(z['publication_run_id'])==os.environ['PRIORITY_RUN']
    base=A.read(R/'combined-selections.json');by={r['race_id']:r for r in base['races']}
    rows=[r for r in z['races'] if r['date']==day];assert set(by)=={r['race_id'] for r in rows}
    for r in rows:
        b=by[r['race_id']];assert {h['horse_id'] for h in r['runners']}=={h['horse_id'] for h in b['runners']}
        r['comparison_baseline']=A.snapshot(b)
    z.update(races=rows,comparison_status='BOTH_VERIFIED')
    A.dump(R/'combined-14d-selections.json',z)
if __name__=='__main__':
    {'patch':patch,'score':score_direct,'publish':publish,'attach-old':attach_old}[sys.argv[1]]()
