#!/usr/bin/env python3
"""Combined 14D frozen challenger. Consume only a Stage239 verified snapshot.
Never alter the original route map, rank history, app feed or model weights.
"""
import base64,collections as C,copy,csv,datetime as D,gzip,json,math,os,pathlib as P,re,shutil,sqlite3,subprocess as S,sys,unicodedata
ROOT=P.Path.cwd(); DATA=ROOT/'data'; REPORT=ROOT/'stage239-output'; WORK=ROOT/'stage239-work'
CONF=DATA/'combined-14d-route-map.json'; FEED=DATA/'strategy-combined-14d.json'
UTC=D.timezone.utc
def now():return D.datetime.now(UTC)
def stamp(x):
    t=D.datetime.fromisoformat(str(x).replace('Z','+00:00'))
    assert t.tzinfo is not None
    return t.astimezone(UTC)
def read(p,default=None):return json.loads(P.Path(p).read_text()) if P.Path(p).is_file() else default
def dump(p,z):
    p=P.Path(p);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(z,indent=2,ensure_ascii=False)+'\n')
def norm(x):return re.sub('[^a-z0-9]','',unicodedata.normalize('NFKD',str(x or '')).encode('ascii','ignore').decode().lower())
def horse(x):return norm(re.sub(r'\s*\([A-Za-z]{2,3}\)\s*$','',str(x or '')))
def course(x):
    n=norm(re.sub(r'\s*\((?:AW|GB|IRE|UK)\)\s*$','',str(x or ''),flags=re.I))
    return {'kemptonpark':'kempton','chelmsfordcity':'chelmsford','bangor':'bangorondee','dundalkaw':'dundalk'}.get(n,n)
def key(r):
    t=r.get('time') or r.get('time_utc') or r.get('off_utc') or str(r.get('race_time') or '')[11:16]
    return (str(r.get('date') or ''),course(r.get('course') or r.get('meeting')),str(t)[:5])
def num(x):
    try:
        v=float(x);return v if math.isfinite(v) else None
    except (ValueError,TypeError):return None
def process(args,log,timeout=5400):
    log=P.Path(log);log.parent.mkdir(parents=True,exist_ok=True)
    with log.open('w') as f:
        p=S.run([str(x) for x in args],cwd=ROOT,stdout=f,stderr=S.STDOUT,timeout=timeout,env={**os.environ,'PYTHONPATH':'.:scripts','PYTHONUNBUFFERED':'1'})
    if p.returncode:raise RuntimeError('exit '+str(p.returncode)+'; '+str(log.relative_to(ROOT)))
def snapshot(base):
    rr=sorted(base['runners'],key=lambda x:int(x['rank']))
    return {'source_model':base['source_model'],'rank1':rr[0]['horse'],'rank2':rr[1]['horse'],'rank1_horse_id':rr[0].get('horse_id'),'rank2_horse_id':rr[1].get('horse_id'),'rank1_win_pct':rr[0].get('estimated_win_pct'),'rank2_win_pct':rr[1].get('estimated_win_pct'),'published_at':base.get('published_at') or base.get('selection',{}).get('published_at') or base.get('verified_at')}
def fallback(base,requested,reason=None):
    r=copy.deepcopy(base);r['model']='Combined 14D';r['comparison_baseline']=snapshot(base)
    r['requested_model']=requested['model'] if requested else base['source_model']
    r['alternate_status']='FALLBACK' if requested else 'UNCHANGED'
    r['fallback_reason']=reason if requested else None
    r['selection']=dict(r['selection'],published_at=now().isoformat(),kind='RECORDED_PRE_OFF',pre_off_valid=True)
    r['published_at']=r['selection']['published_at']
    return r
def validate_rank(base,ranked,model,rt,bundle,sim,source):
    from scripts.stage225_probability_layer import estimate
    from scripts.stage243_commentary import driver,direct_drivers
    rr=sorted(ranked,key=lambda h:int(float(h['rank'])))
    direct_drivers(rr,model,rt)
    ref={horse(h['horse']):h for h in base['runners']}
    assert len(ref)==len(base['runners'])==len(rr)>=2
    assert {horse(h['horse']) for h in rr}==set(ref)
    assert [int(float(h['rank'])) for h in rr]==list(range(1,len(rr)+1))
    for h in rr:
        if h.get('horse_id'):assert str(h['horse_id'])==str(ref[horse(h['horse'])]['horse_id'])
    native=[num(h.get('probability') if model=='A' else h.get('raw_source_probability') if 'raw_source_probability' in h else h.get('win_probability')) for h in rr]
    scores=[next((num(h.get(k)) for k in ('raw_model_score','research_score','score','model_score_not_calibrated_probability','raw_score_not_calibrated_win_pct') if num(h.get(k)) is not None),None) for h in rr]
    good=all(x is not None for x in scores) and all(a>=b-1e-8 for a,b in zip(scores,scores[1:]))
    if model=='A':
        assert all(p is not None and p>=0 for p in native) and abs(sum(native)-1)<1e-4 and all(a>=b-1e-8 for a,b in zip(native,native[1:]))
        total=sum(native); est=[dict(h,estimated_win_probability=p/total,estimated_win_pct=100*p/total,probability_basis='NATIVE_VALIDATED_MODEL_A',calibration_races=None) for h,p in zip(rr,native)]
    else:
        est=estimate(rr,model,rt,bundle,native=native if all(x is not None for x in native) else None,scores=scores if good else None)
    runners=[]
    for i,h in enumerate(est):
        original=ref[horse(h['horse'])]
        new=dict(original,rank=i+1,source_model=model,research_score=scores[i])
        # Never inherit a different model's explanation for a changed route.
        for k in ('model_drivers','commentary','commentary_method','form_evidence'):new.pop(k,None)
        evidence=driver(h)
        if evidence:new['model_drivers']=evidence
        new.update({k:h[k] for k in ('estimated_win_probability','estimated_win_pct','probability_basis','calibration_races')})
        runners.append(new)
    assert abs(sum(h['estimated_win_probability'] for h in runners)-1)<1e-8
    gap=(scores[0]-scores[1])/max(abs(scores[0]),abs(scores[1]),.01) if good else None
    r=copy.deepcopy(base);r.update(model='Combined 14D',source_model=model,requested_model=model,alternate_status='APPLIED',fallback_reason=None,comparison_baseline=snapshot(base),runners=runners,selection={'horse':runners[0]['horse'],'rank':1,'kind':'RECORDED_PRE_OFF','pre_off_valid':True,'published_at':now().isoformat()},selection_status='RESEARCH_ONLY',sample_status='MIN10',research_status='retrospective_in_sample_route',historical_simulation={'start':'2026-11-16','end':'2026-11-29','rank':1,'roi_pct':sim['roi_pct'],'strike_rate_pct':sim['strike_rate_pct'],'priced_races':sim['priced'],'in_sample':True},historical_roi_pct=sim['roi_pct'],historical_strike_rate_pct=sim['strike_rate_pct'],historical_races=sim['priced'],confidence_evidence={'relative_gap':round(gap,4) if gap is not None else None,'field_size':len(runners)},probability_estimate_status='AVAILABLE',challenger_source=source,published_at=now().isoformat())
    assert stamp(r['published_at'])<stamp(r['race_time'])
    return r
def card_subset(doc,ids,day):
    out=dict(doc);counts=C.Counter(r['race_id'] for r in doc['runners'] if r.get('date')==day and r['race_id'] in ids and active(r))
    out['runners']=[]
    bad={'position','finish_pos','result','outcome','sp','sp_decimal','starting_price','beaten','race_result','result_status','overall_beaten','distance_beaten_total','odds','price','bookmaker_odds','current_odds','paddypower_decimal','paddy_power_decimal'}
    for r in doc['runners']:
        if r.get('date')==day and r['race_id'] in ids and active(r):
            q={k:v for k,v in r.items() if k not in bad};q['field_size']=str(counts[r['race_id']]);out['runners'].append(q)
    assert set(counts)==set(ids)
    return out
def active(r):
    from scripts.rhp_runner_eligibility import active_runner
    return active_runner(r)
def run_direct(family,bases,doc,day,db,folder):
    """The original live model adapters run against the already recovered shared history.
    Their usual live outputs are local only and are restored before trial publication."""
    folder.mkdir(parents=True,exist_ok=True); p=DATA/'racecards.json'; dump(p,card_subset(doc,{r['race_id'] for r in bases},day))
    start=now()
    if family=='D':
        dest=DATA/'strategy-d-probabilities.json'
        process([sys.executable,'scripts/stage38_model_dz_live.py','live','--repo','.', '--db',db,'--day',day],folder/'D.log')
    elif family=='Dc':
        # The Stage81 overlay modifies a private disposable copy, never the checkpoint.
        local=folder/'dc.sqlite';shutil.copy2(db,local)
        dest=DATA/'strategy-dc-probabilities.json'
        try:
            process([sys.executable,'scripts/rhp_stage83_dc_integrated.py','--db',local,'--stage81',DATA/'rhp-stage81-ukie-2021plus-hashes.csv.gz','--day',day,'--slot','combined-14d','--out',folder/'dc-report'],folder/'Dc.log')
        finally:local.unlink(missing_ok=True)
    elif family=='A':
        # The exact validated Stage16 scoring modules are embedded in Stage13, not tracked as loose files.
        source=(ROOT/'.github/workflows/stage13-strategy-learning.yml').read_text()
        found=[]
        for encoded,path in re.findall(r"printf '%s' '([A-Za-z0-9+/=]+)' \| base64 --decode \| gzip --decompress > ([\w/.-]+\.py)",source):
            if path.startswith('scripts/stage16_') or path=='stage10_exact_history.py':
                code=gzip.decompress(base64.b64decode(encoded)).decode();compile(code,path,'exec');P.Path(path).write_text(code);found.append(path)
        assert 'scripts/stage16_score.py' in found and 'scripts/stage16_history_model.py' in found
        model=read(DATA/'strategy-historical-model.json');assert model['state']=='VALIDATED' and model['history_integrity_version']=='stage25-2026-11-starter-identity-v2'
        # Same identity-aware Stage24 preparation used by Stage13; isolated copy.
        local=folder/'a.sqlite';shutil.copy2(db,local);dest=folder/'a-probabilities.json'
        try:
            process([sys.executable,'scripts/stage24_history_integrity.py','prepare','--db',local,'--repo','.', '--strict','--assert-form'],folder/'A-prepare.log')
            process([sys.executable,'scripts/stage16_score.py','--cards',p,'--model',DATA/'strategy-historical-model.json','--online',DATA/'strategy-online-calibration.json','--db',local,'--day',day,'--out',dest],folder/'A.log')
        finally:local.unlink(missing_ok=True)
    else:raise ValueError(family)
    z=read(dest);assert z and stamp(z['generated_at'])>=start-D.timedelta(seconds=2)
    if family=='A':assert z['state']=='VALIDATED'
    result={}
    for r in z['races']:
        if r.get('date')!=day or r.get('complete_field') is not True:continue
        pub=stamp(r.get('published_at') or z['generated_at'])
        if pub<start-D.timedelta(seconds=2) or pub>=stamp(r['race_time']):continue
        rr=r['runners']
        if family=='A' and any(h.get('rank') is None for h in rr):
            assert all(num(h.get('probability')) is not None for h in rr)
            rr=[dict(h,rank=i+1) for i,h in enumerate(sorted(rr,key=lambda h:-float(h['probability'])))]
        k=key(r);assert k not in result
        result[k]=rr
    return result
def patch_specialist(engine):
    def once(a,b):
        nonlocal engine
        assert engine.count(a)==1,('changed anchor',a[:100],engine.count(a))
        engine=engine.replace(a,b,1)
    once("if model=='STAGE143_TYPE_EVIDENCE':return 'classifier'","if model in ('STAGE143_TYPE_EVIDENCE','STAGE146_A_RETRAINED_TRENDS'):return 'classifier'")
    once("if model=='D142_LONG_FORM_HPR':return 'D142_LONG_FORM'","if model=='D142_LONG_FORM_HPR':return 'D142_LONG_FORM'\n if model=='D142_LONG_CORE_FORM_OR_WEIGHT':return 'D142_CORE_OR_WEIGHT'")
    once("def family_G5():","def family_D142_CORE_OR_WEIGHT():\n global allrows\n if 'D142_LONG_CORE_FORM_OR_WEIGHT' in needed:allrows+=run('D142_CORE_OR_WEIGHT','scripts/stage151_d142_core_form_or_weight_today.py',common,'stage151-d142-core-form-weight-all-runners.csv')\ndef family_G5():")
    once("'D142_LONG_FORM':family_D142_LONG_FORM,","'D142_LONG_FORM':family_D142_LONG_FORM,'D142_CORE_OR_WEIGHT':family_D142_CORE_OR_WEIGHT,")
    compile(engine,'stage242-engine.py','exec');return engine
def run_specialist(bases,doc,day,engine,routes,folder,conf):
    w=ROOT/'stage196-work';o=ROOT/'stage196-output'
    p=DATA/'racecards.json';dump(p,card_subset(doc,{r['race_id'] for r in bases},day))
    # Reuse the already materialized baseline engine; remove its heavy disposable data.
    shutil.rmtree(w,ignore_errors=True)
    if o.exists():
        dest=REPORT/'baseline-scorer'
        if dest.exists():shutil.rmtree(dest)
        shutil.move(o,dest)
    w.mkdir();o.mkdir()
    new=copy.deepcopy(routes)
    for t in {r['race_type'] for r in bases}:new[t].update({k:v for k,v in conf['overrides'][t].items() if k!='family'})
    dump(w/'routes.json',new);(w/'engine.py').write_text(patch_specialist(engine))
    process([sys.executable,w/'engine.py'],folder/'specialists.log',timeout=12000)
    rows=list(csv.DictReader((o/'interim-combined.csv').open()))
    full=list(csv.DictReader((o/'all-runners.csv').open()))
    by=C.defaultdict(list)
    for r in full:by[key(r),r['model']].append(r)
    result={}
    for r in rows:
        k=key(r)
        if r['status']=='PAPER_SELECTION':result[k,r['model']]=by[k,r['model']]
    return result
def assemble():
    conf=read(CONF);state=read(REPORT/'state.json');base=read(REPORT/'combined-selections.json')
    assert state['score_ready'] and state['status']=='SELECTIONS_VALIDATED' and base['day']==state['target']
    day=base['day'];assert os.environ.get('TARGET_DAY',day)==day
    report=REPORT/'challenger';report.mkdir(exist_ok=True)
    doc=read(WORK/'effective-cards.json');chg=read(WORK/'changes.json')
    bundle=read(DATA/'stage225-calibration-parameters.json')
    assert bundle['parity']['status']=='PASS' and bundle['history_through']<day
    overrides=conf['overrides'];assert len(overrides)==9 and all(v['priced']>=10 for v in overrides.values())
    old={r['race_id']:r for r in read(FEED,{'races':[]}).get('races',[]) if r.get('date')==day}
    fresh_ids=set(chg['changed_races']) if chg.get('prior_completed') else {r['race_id'] for r in base['races']}
    todo=C.defaultdict(list);rows=[];issues=[]
    for r in base['races']:
        assert stamp(r['race_time'])>now()
        spec=overrides.get(r['race_type']);prior=old.get(r['race_id'])
        if not spec:rows.append(fallback(r,None));continue
        if r['race_id'] not in fresh_ids and prior and prior.get('alternate_status')=='APPLIED' and prior.get('requested_model')==spec['model'] and {h['horse_id'] for h in prior['runners']}=={h['horse_id'] for h in r['runners']}:
            prior=copy.deepcopy(prior);prior['comparison_baseline']=snapshot(r);rows.append(prior);continue
        todo[spec['family']].append(r)
    saved_cards=(DATA/'racecards.json').read_bytes()
    # Protect recovered candidate files and current standalone feeds from temporary scoring writes.
    protected=['strategy-probabilities.json','strategy-d-probabilities.json','strategy-d-history.json','strategy-d-results.json','strategy-z-probabilities.json','strategy-z-paper-history.json','strategy-z-results.json','strategy-dc-probabilities.json','strategy-dc-schedule.json','strike-rates.json','form-identity-cache.json']
    backups={n:(DATA/n).read_bytes() if (DATA/n).exists() else None for n in protected}
    engine_path=ROOT/'stage196-work/engine.py';route_path=ROOT/'stage196-work/routes.json'
    engine=engine_path.read_text() if engine_path.exists() else None
    routes=read(route_path)
    ranked={}
    try:
        # Baseline engine froze tracked Python files. Restore original current standalone adapters
        # only in this ephemeral runner, retaining recovered data, baseline ranks and state.
        if any(todo.get(k) for k in ('A','D','Dc')):
            S.run(['git','restore','--source',os.environ['GITHUB_SHA'],'--worktree','--','*.py'],check=True)
        for family in ('D','Dc','A'):
            if not todo.get(family):continue
            try:
                for k,v in run_direct(family,todo[family],doc,day,WORK/'restored/shared/candidate.sqlite',report/family).items():
                    ranked[k,overrides[todo[family][0]['race_type']]['model']]=v
            except Exception as e:issues.append({'family':family,'error':str(e)})
        spec=[r for f in ('classifier','D142_CORE_OR_WEIGHT','G5') for r in todo.get(f,[])]
        if spec:
            try:
                assert engine and routes,'missing validated baseline engine; retry affected fields'
                ranked.update(run_specialist(spec,doc,day,engine,routes,report,conf))
            except Exception as e:issues.append({'family':'specialists','error':str(e)})
        for family,rs in todo.items():
            for r in rs:
                sim=overrides[r['race_type']];rr=ranked.get((key(r),sim['model']))
                try:
                    if not rr:raise ValueError('No verified fresh complete-field ranking')
                    rows.append(validate_rank(r,rr,sim['model'],r['race_type'],bundle,sim,'verified_trial:'+family))
                except Exception as e:
                    issues.append({'race_id':r['race_id'],'course':r['course'],'time':r['time'],'model':sim['model'],'error':str(e)})
                    rows.append(fallback(r,sim,str(e)))
    finally:
        (DATA/'racecards.json').write_bytes(saved_cards)
        for n,b in backups.items():
            if b is None:(DATA/n).unlink(missing_ok=True)
            else:(DATA/n).write_bytes(b)
    finish(base,rows,issues,conf,day)
def finish(base,rows,issues,conf,day):
    from scripts.stage239_trial_score import nap_nb
    assert len(rows)==len(base['races']) and {r['race_id'] for r in rows}=={r['race_id'] for r in base['races']}
    assert all(stamp(r['race_time'])>now() for r in rows)
    # A fallback is not the selected challenger recipe; never mark it NAP or NB.
    nap_nb([r for r in rows if r['alternate_status']!='FALLBACK'])
    for r in rows:
        if r['alternate_status']=='FALLBACK':r['nap_nb']=None
    rows.sort(key=lambda r:r['race_time']);pending=[r['race_id'] for r in rows if r['alternate_status']=='FALLBACK']
    out={'version':1,'model':'Combined 14D','day':day,'generated_at':now().isoformat(),'status':'PARTIAL_FALLBACK' if pending else 'VERIFIED_RANKINGS','races':rows,'issues':issues,'pending_race_ids':pending,'route_map_version':conf['source_run'],'retrospective':conf['retrospective'],'routing_policy':conf['selection_policy'],'model_parity_verified':False}
    from scripts.stage243_commentary import enrich
    cards=read(WORK/'effective-cards.json') or read(DATA/'racecards.json')
    enrich(out,cards,WORK/'restored/shared/candidate.sqlite',WORK/'restored/g5-stage167/candidate.sqlite')
    dump(REPORT/'combined-14d-selections.json',out)
    print('STAGE242_COVERAGE',json.dumps({'date':day,'races':len(rows),'applied':sum(r['alternate_status']=='APPLIED' for r in rows),'unchanged':sum(r['alternate_status']=='UNCHANGED' for r in rows),'fallback':len(pending),'issues':issues}),flush=True)
def fail_closed():
    # Keep baseline operational if a challenger-specific process unexpectedly fails.
    conf=read(CONF);base=read(REPORT/'combined-selections.json')
    assert base and base['races']
    rows=[fallback(r,conf['overrides'].get(r['race_type']),'Challenger workflow incomplete; retry scheduled') for r in base['races']]
    finish(base,rows,[{'error':'Challenger workflow incomplete'}],conf,base['day'])
def selftest():
    conf=read(CONF);assert conf['name']=='Combined 14D' and len(conf['overrides'])==9
    for t,s in conf['overrides'].items():assert s['priced']>=10 and t!='AW_NOVICE'
    engine=(ROOT/'.github/workflows/stage196f-route-first-combined.yml').read_text()
    import textwrap
    m=re.search(r"(?m)^([ ]*)cat > stage196-work/engine.py <<'PY'\n([\s\S]*?)^\1PY[ ]*$",engine)
    assert m;patch_specialist(textwrap.dedent(m.group(2)))
    print('STAGE242_ROUTE_SELFTEST_PASS')

def monday_cards(doc,day):
    """Fingerprint exactly the active, relevant declarations, not live odds."""
    fields=C.defaultdict(list)
    keys=('race_id','race_time','course','race_name','type','surface','distance_f','going','race_class','horse_id','horse','sire','dam','trainer','trainer_id','jockey','jockey_id','age','sex','lbs','draw','ofr','form','last_run','headgear')
    for r in doc['runners']:
        if r.get('date')==day and active(r):fields[r['race_id']].append({k:r.get(k) for k in keys})
    return {k:sorted(v,key=lambda h:str(h['horse_id'])) for k,v in fields.items()}
def monday():
    """Monday deployment: reuse the already-scored Stage241 specialist fields and
    validated original app ranks; independently score only the A/D/D(c) target fields."""
    day='2026-11-30';conf=read(CONF);bundle=read(DATA/'stage225-calibration-parameters.json')
    assert bundle['parity']['status']=='PASS' and bundle['history_through']<day
    report=REPORT/'challenger';report.mkdir(parents=True,exist_ok=True)
    live=read(DATA/'strategy-roi-combined.json')
    base={'day':day,'races':[r for r in live['races'] if r.get('date')==day]}
    assert base['races'] and all(stamp(r['race_time'])>now() for r in base['races'])
    assert len({r['race_id'] for r in base['races']})==len(base['races'])
    verified=read(WORK/'baseline'/'corrected-combined-preview.json')
    orig={key(r):r for r in verified['races']}
    doc=read(DATA/'racecards.json');fp=monday_cards(doc,day)
    assert set(fp)=={r['race_id'] for r in base['races']}
    for r in base['races']:
        q=orig[key(r)]
        assert r['source_model']==q['source_model'] and r['race_type']==q['race_type']
        assert [(h['horse_id'],h['rank']) for h in r['runners']]==[(h['horse_id'],h['rank']) for h in q['runners']]
        assert {h['horse_id'] for h in r['runners']}=={h['horse_id'] for h in fp[r['race_id']]}
        assert stamp(r.get('published_at') or r['selection']['published_at'])<stamp(r['race_time'])
    dump(REPORT/'monday-card-fingerprints.json',fp)
    dump(REPORT/'monday-original.json',base)
    overrides=conf['overrides'];todo=C.defaultdict(list);rows=[];issues=[];ranked={}
    for b in base['races']:
        sim=overrides.get(b['race_type'])
        if sim:todo[sim['family']].append(b)
        else:rows.append(fallback(b,None))
    sp=WORK/'specialists'
    if (sp/'interim-combined.csv').is_file() and (sp/'all-runners.csv').is_file():
        by=C.defaultdict(list)
        for h in csv.DictReader((sp/'all-runners.csv').open()):by[key(h),h['model']].append(h)
        for r in csv.DictReader((sp/'interim-combined.csv').open()):
            if r['status']=='PAPER_SELECTION' and stamp(r['verified_at'])<stamp(orig[key(r)]['race_time']):ranked[key(r),r['model']]=by[key(r),r['model']]
    else:issues.append({'family':'specialists','error':'Stage241 has no usable complete-field artifact'})
    saved=(DATA/'racecards.json').read_bytes()
    try:
        for family in ('D','Dc','A'):
            if not todo.get(family):continue
            try:
                for k,v in run_direct(family,todo[family],doc,day,WORK/'restored/shared/candidate.sqlite',report/family).items():
                    ranked[k,overrides[todo[family][0]['race_type']]['model']]=v
            except Exception as e:issues.append({'family':family,'error':str(e)})
    finally:(DATA/'racecards.json').write_bytes(saved)
    for family,rs in todo.items():
        for r in rs:
            sim=overrides[r['race_type']];rr=ranked.get((key(r),sim['model']))
            try:
                if not rr:raise ValueError('No verified fresh complete-field ranking')
                rows.append(validate_rank(r,rr,sim['model'],r['race_type'],bundle,sim,'monday:'+family))
            except Exception as e:
                issues.append({'race_id':r['race_id'],'course':r['course'],'time':r['time'],'model':sim['model'],'error':str(e)})
                rows.append(fallback(r,sim,str(e)))
    finish(base,rows,issues,conf,day)
def monday_publish():
    day='2026-11-30';z=read(REPORT/'combined-14d-selections.json');base=read(REPORT/'monday-original.json')
    assert z['day']==day and z['races'] and len(z['races'])==len(base['races'])
    assert all(stamp(r['race_time'])>now() for r in z['races'])
    assert monday_cards(read(DATA/'racecards.json'),day)==read(REPORT/'monday-card-fingerprints.json'),'Declarations changed during Monday scoring; refuse stale publication'
    def git(*args,cwd=ROOT):return S.check_output(['git',*args],cwd=cwd,text=True).strip()
    for attempt in range(3):
        git('fetch','origin','main');head=git('rev-parse','origin/main')
        dest=P.Path(os.environ['RUNNER_TEMP'])/('stage242-monday-publish-'+str(attempt))
        S.run(['git','worktree','add','--detach',str(dest),head],check=True)
        try:
            original=read(dest/'data/strategy-roi-combined.json')
            current={r['race_id']:r for r in original['races'] if r.get('date')==day}
            assert set(current)=={r['race_id'] for r in base['races']}
            for r in base['races']:
                q=current[r['race_id']]
                assert q['source_model']==r['source_model'] and [(h['horse_id'],h['rank']) for h in q['runners']]==[(h['horse_id'],h['rank']) for h in r['runners']]
            p=dest/'data/strategy-combined-14d.json';old=read(p,{'races':[]})
            assert not any(stamp(r['race_time'])<=now() for r in z['races'])
            out={**z,'races':sorted([r for r in old['races'] if r.get('date')!=day]+z['races'],key=lambda r:(r['date'],r['race_time'])),'publication_run_id':os.environ['GITHUB_RUN_ID'],'specialist_source_run':46312686858}
            dump(p,out)
            git('config','user.name','github-actions[bot]',cwd=dest);git('config','user.email','41898282+github-actions[bot]@users.noreply.github.com',cwd=dest)
            git('add','--','data/strategy-combined-14d.json',cwd=dest)
            if S.run(['git','diff','--cached','--quiet'],cwd=dest).returncode:
                git('commit','-m','Stage242: independent Monday Combined 14D forecasts',cwd=dest)
                if S.run(['git','push','origin','HEAD:main'],cwd=dest).returncode!=0:continue
            git('fetch','origin','main',cwd=dest);check=json.loads(git('show','origin/main:data/strategy-combined-14d.json',cwd=dest))
            assert [r for r in check['races'] if r['date']==day]==z['races']
            print('STAGE242_MONDAY_PUBLISHED',json.dumps({'race_count':len(z['races']),'pending':z['pending_race_ids'],'commit':git('rev-parse','origin/main',cwd=dest)}),flush=True);return
        finally:S.run(['git','worktree','remove','--force',str(dest)],check=False)
    raise RuntimeError('Monday challenger publication retries exhausted')

if __name__=='__main__':
    {'assemble':assemble,'fallback':fail_closed,'self-test':selftest,'monday':monday,'monday-publish':monday_publish}[sys.argv[1]]()
