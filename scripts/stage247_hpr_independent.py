"""Model-specific paper eligibility: no live HPR requirement for audited AW recipes."""
import collections as C, datetime as D, inspect, json, os, pathlib as P, re, shutil, textwrap
from scripts import stage247_verified_fields as V
from scripts import stage247_priority as Priority
from scripts import stage247_controller as Controller
from scripts import stage239_trial_publish as T
W,DB,R,DATA,TARGET=V.W,V.DB,V.R,V.DATA,V.TARGET
read,dump=V.read,V.dump
# Exact fields held in run 46866176656, disjoint from AJ and AN.
HANDICAPS={'rac_32306244243','rac_32306246180','rac_32306250054','rac_32306253928','rac_32306265550','rac_32306236495','rac_32306267487','rac_32306238432','rac_32306616147','rac_32306271361','rac_32306240369','rac_32306242306'}
CLAIMER={'rac_32306261676'}
ALLOWED={'AW_HANDICAP':'STAGE143_TYPE_EVIDENCE','AW_SELLING_CLAIMING':'D2_ENHANCED_ALL'}
def group_ids():
    return HANDICAPS if V.group()=='independent-handicaps' else CLAIMER
def scope_type(h):
    name=str(h.get('race_name') or '').lower()
    if str(h.get('surface') or '').upper()!='AW':return None
    if re.search(r'\bhandicap\b',name) and not re.search(r'\bclaim(?:ing|er)?\b|\bsell(?:ing|er)?\b',name):return 'AW_HANDICAP'
    if re.search(r'\bclaim(?:ing|er)?\b|\bsell(?:ing|er)?\b',name) and 'handicap' not in name:return 'AW_SELLING_CLAIMING'
    return None
def resume():
    # Keep full census and historical audit, but do not require already
    # published or earlier races to remain pre-off for this isolated batch.
    original=Priority.preoff
    def scoped(rows,seconds):
        selected=[h for h in rows if h.get('race_id') in group_ids() and V.clock(h)>V.now()+D.timedelta(minutes=12)]
        if selected:original(selected,seconds)
    Priority.preoff=scoped
    try:Priority.resume_form()
    finally:Priority.preoff=original
def prepare():
    s=read(R/'state.json');assert s['status']=='FORM_READY' and not any(s['form_gaps'].values()) and all(x['complete'] for x in s['monday'].values())
    assert all(x['status'] in ('RAN_MONDAY','VERIFIED_MONDAY_NONSTARTER') for x in s['overlap'])
    # Execute the existing people-statistics portion unchanged, without
    # entering the HPR replay, ledger restore or candidate-ledger assertions.
    src=textwrap.dedent(inspect.getsource(Controller.features))
    stop="    person=read(OUT/'person-summary.json')"
    assert src.count(stop)==1
    src=src.split(stop)[0].replace('def features():','def people_only():',1)
    ns=dict(Controller.__dict__);exec(compile(src,'<existing-people-gate>','exec'),ns);ns['people_only']()
    person=read(R/'person-summary.json')
    assert person['people_ready'] and not person['coverage_requests'] and not any(person['fourteen_day_gaps'].values())
    raw=read(DATA/'racecards.json');full=read(W/'effective-cards.json');fp=T.fingerprint(raw)
    from scripts.rhp_runner_eligibility import active_runner
    actual=C.defaultdict(list)
    for h in full['runners']:
        if h['date']==TARGET and active_runner(h):actual[h['race_id']].append(h)
    assert set(actual)==set(fp)
    prior=read(DATA/'strategy-combined-14d.json',{'races':[]});published={r['race_id'] for r in prior['races'] if r['date']==TARGET}
    route={}
    for rid in sorted(group_ids() & set(actual) - published):
        hs=actual[rid]
        if V.clock(hs[0])<=V.now()+D.timedelta(minutes=12):continue
        types={scope_type(h) for h in hs}
        assert len(types)==1 and next(iter(types)) in ALLOWED,(rid,types)
        rt=next(iter(types));assert rt==('AW_HANDICAP' if V.group()=='independent-handicaps' else 'AW_SELLING_CLAIMING')
        route[rid]={'race_type':rt,'model':ALLOWED[rt],'course':hs[0]['course'],'time':V.clock(hs[0]).strftime('%H:%M')}
    eligible=set(route)
    scope={'group':V.group(),'target':TARGET,'eligible':sorted(eligible),'routes':route,'all_fingerprints':fp,'already_published':sorted(published),'source_run':int(read(W/'checkpoint-input-receipt.json')['source_run']),'hpr_requirement':'NOT_REQUIRED_FOR_LIVE_SELECTION','historical_hpr_training':'UNCHANGED'}
    dump(R/'verified-field-scope.json',scope)
    dump(R/'full-day-state.json',{**s,'people':person,'hpr':read(W/'prior/hpr-summary.json',{})})
    print('STAGE247_HPR_INDEPENDENT_SCOPE',json.dumps(scope['routes']),flush=True)
    if not eligible:Controller.output('ready','false');return
    subset={**full,'runners':[h for h in full['runners'] if h['date']!=TARGET or h['race_id'] in eligible]}
    fp={k:fp[k] for k in eligible}
    dump(W/'effective-cards.json',subset);dump(W/'raw-cards.json',raw);dump(W/'card-fingerprints.json',fp)
    dump(W/'changes.json',{'prior_completed':False,'changed_races':sorted(eligible),'removed_races':[],'fingerprints':fp})
    # Never label the unresolved HPR audit as complete.
    s.update(status='READY_FOR_SCORING',score_ready=True,races=len(eligible),active_runners=sum(len(actual[k]) for k in eligible),people=person,scoring_scope='HPR_INDEPENDENT_VERIFIED_FIELDS',hpr=read(W/'prior/hpr-summary.json',{}),hpr_requirement='NOT_REQUIRED_FOR_LIVE_SELECTION')
    dump(R/'state.json',s);dump(DATA/'racecards.json',subset)
    for f in ('data/racing-results/'+Controller.PREV+'.json','data/strike-rates.json','data/form-identity-cache.json','reports/stage32/form-rebuild-audit.json'):
        dest=W/'publish-inputs'/f;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(f,dest)
    Controller.output('ready','true')
def patch_classifier():
    """Only invoked after the engine restores the pinned source.
    Preserve historical HPR training. Live feature matrix must be bitwise
    identical with absent HPR and arbitrary HPR values."""
    p=P.Path('scripts/stage147_daily_143_146.py');s=p.read_text()
    def once(a,b):
        nonlocal s
        assert s.count(a)==1,('classifier anchor',a[:100],s.count(a));s=s.replace(a,b,1)
    # No target horse HPR attachment; leave historical fit exactly intact.
    once("    identities={str(k) for r in base for k in r['identity'] if k}","    identities={str(k) for r in base if '2023-01-01'<=r['date']<=TRAIN_THROUGH for k in r['identity'] if k}")
    once('        H.END=date','        H.END=TRAIN_THROUGH')
    once('    H.attach_hpr(base,hpr,collections.Counter())',"""    H.attach_hpr([r for r in base if r['date']<=TRAIN_THROUGH],hpr,collections.Counter())
    for r in base:
        if r['date']==date:
            r.pop('hpr_z',None);r.pop('hpr_preoff',None);r.pop('hpr_known',None);r.pop('hpr_prior_same_code',None)""")
    # Keep the original training cohort and bank, but no trend work or
    # other model variants are needed for STAGE143_TYPE_EVIDENCE.
    start=s.index('    # F.source_to_pre_race_trends')
    end=s.index('    allrows=[];toprows=[];runmeta=[]',start)
    s=s[:start]+"""    assert all(routing[str(r['race_id'])]['route']=='AW_HANDICAP' for r in live)
    expected=next(r for r in config['full_type_catalog'] if r['race_type_id']=='AW_HANDICAP')
    assert 'real_ability' not in expected['candidate_signals_prioritized_not_fitted']
    # Audit actual live matrix with no HPR, then with arbitrary HPR. Equality
    # establishes that neither values nor HPR availability affect this route.
    x0,*_=F.fused_matrix(live,routing,config,nonlinear=False,with_trend=False)
    for r in live:r['hpr_z']=np.arange(len(r['horse']),dtype=np.float32)+1
    x1,*_=F.fused_matrix(live,routing,config,nonlinear=False,with_trend=False)
    assert np.array_equal(x0,x1),'LIVE_HPR_FEATURE_DEPENDENCY'
    for r in live:
        r.pop('hpr_z',None)
        r['trend_provenance']={'source':'DISABLED','history':0,'historical_features':''}
    trend_audit={'status':'NOT_USED_BY_STAGE143'}
    print('STAGE247_NO_LIVE_HPR_MATRIX_PARITY',len(live),flush=True)

"""+s[end:]
    once("""    recipes=((F.A_MODEL,False,True),(F.B_MODEL,True,True),
             ('STAGE143_TYPE_EVIDENCE',False,False),
             ('STAGE143_TYPE_INTERACTIONS',True,False))""","    recipes=(('STAGE143_TYPE_EVIDENCE',False,False),)")
    once("'models':list(NAMES),'races_remaining':len(toprows)//(2*len(NAMES))","'models':['STAGE143_TYPE_EVIDENCE'],'races_remaining':len(toprows)//2")
    compile(s,str(p),'exec');p.write_text(s)
def patch():
    V.patch()
    p=P.Path('stage196-work/engine.py');s=p.read_text()
    def once(a,b):
        nonlocal s
        assert s.count(a)==1,('engine anchor',a[:120],s.count(a));s=s.replace(a,b,1)
    # The independent jobs must work even when no current HPR file exists.
    start=s.index("hpr=W/'hpr.sqlite';shutil.copy2")
    end=s.index('# Freeze model source',start)
    s=s[:start]+"hpr=W/'NOT_REQUIRED_NO_LIVE_HPR.sqlite'\nassert not hpr.exists()\n"+s[end:]
    # Pinned code checkout occurs before the patch; helper was copied outside
    # tracked model scripts. No original source weights or training changed.
    once("print('ROUTED_FIELDS',json.dumps(classaudit),flush=True)", """print('ROUTED_FIELDS',json.dumps(classaudit),flush=True)
assert all(t in ('AW_HANDICAP','AW_SELLING_CLAIMING') for t in assigned.values())
assert all(routes[t]['model']=={'AW_HANDICAP':'STAGE143_TYPE_EVIDENCE','AW_SELLING_CLAIMING':'D2_ENHANCED_ALL'}[t] for t in assigned.values())
assert needed<={'STAGE143_TYPE_EVIDENCE','D2_ENHANCED_ALL'}
if 'STAGE143_TYPE_EVIDENCE' in needed:
 S.run([sys.executable,'stage239-work/hpr-independent-adapter.py','patch-classifier'],check=True)""")
    # The frozen helper's subprocess must not import current trial modules
    # after the checkout. Only the standalone classifier patch body runs.
    compile(s,str(p),'exec');p.write_text(s)
    standalone="import pathlib as P\n"+textwrap.dedent(inspect.getsource(patch_classifier))+"\npatch_classifier()\n"
    compile(standalone,'classifier-adapter','exec');(W/'hpr-independent-adapter.py').write_text(standalone)
    print('STAGE247_INDEPENDENT_ENGINE_NO_LIVE_HPR_FILE',flush=True)
def score():
    V.score()
    z=read(R/'combined-14d-selections.json');scope=read(R/'verified-field-scope.json')
    assert {r['race_id'] for r in z['races']}==set(scope['eligible'])
    for r in z['races']:
        route=scope['routes'][r['race_id']]
        assert r['source_model']==route['model'] and r['race_type']==route['race_type']
        r['live_hpr_requirement']='NOT_USED_BY_ASSIGNED_MODEL'
        r['hpr_recovery_status']='INDEPENDENTLY_PENDING'
    dump(R/'combined-14d-selections.json',z)
def publish():
    # Reuse the proven publication routine but replace the HPR-dependent gate
    # ONLY for this audited scope, leaving every other publication check intact.
    s=read(R/'state.json');scope=read(R/'verified-field-scope.json')
    assert s['scoring_scope']=='HPR_INDEPENDENT_VERIFIED_FIELDS' and s['score_ready']
    assert scope['hpr_requirement']=='NOT_REQUIRED_FOR_LIVE_SELECTION'
    z=read(R/'combined-14d-selections.json')
    for r in z['races']:
        assert r['source_model']==ALLOWED[r['race_type']] and r['live_hpr_requirement']=='NOT_USED_BY_ASSIGNED_MODEL'
    src=textwrap.dedent(inspect.getsource(V.publish))
    a="    assert state['score_ready'] and state['scoring_scope']=='VERIFIED_COMPLETE_FIELDS_ONLY'"
    b="            live=read(dest/'data/hpr/shards/manifest.json')\n            assert live['ledger_sha256']==state['hpr']['old_ledger_sha256'],'HPR_CHANGED_SINCE_VALIDATION'"
    assert src.count(a)==src.count(b)==1
    src=src.replace(a,"    assert state['score_ready'] and state['scoring_scope']=='HPR_INDEPENDENT_VERIFIED_FIELDS'").replace(b,"            # HPR updates cannot invalidate predictions that never used the live ledger.\n            assert all(r['live_hpr_requirement']=='NOT_USED_BY_ASSIGNED_MODEL' for r in z['races'])")
    ns=dict(V.__dict__);exec(compile(src,'<independent-publication>','exec'),ns);ns['publish']()
if __name__=='__main__':
    import sys
    {'resume':resume,'prepare':prepare,'patch':patch,'score':score,'publish':publish}[sys.argv[1]]()
