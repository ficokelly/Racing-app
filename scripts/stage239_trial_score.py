#!/usr/bin/env python3
"""Materialize the original Stage196F route-first engine without changing its recipes.
Use the final trial database candidates and preserve source scores for the
existing Stage153 NAP/NB policy; no new model weights or thresholds.
"""
import csv, json, pathlib as P, re, textwrap, hashlib, collections as C, math, datetime as D, os, sys
from scripts.stage239_trial_recovery import TARGET,W,DB,REPORT,DATA,read,dump
from scripts.rhp_runner_eligibility import active_runner

def materialize():
    state=read(REPORT/'state.json',{})
    assert state['score_ready'] and state['status']=='READY_FOR_SCORING'
    work=P.Path('stage196-work');out=P.Path('stage196-output');work.mkdir(exist_ok=True);out.mkdir(exist_ok=True)
    path=P.Path('.github/workflows/stage196f-route-first-combined.yml');source=path.read_text()
    def extract(name,marker):
        m=re.search(r'(?m)^([ ]*)cat > '+re.escape(name)+r" <<'"+marker+r"'\n([\s\S]*?)^\1"+marker+r'[ ]*$',source)
        assert m,('Missing original heredoc',name)
        return textwrap.dedent(m.group(2))+'\n'
    routes=extract('stage196-work/routes.json','ROUTES');route_doc=json.loads(routes)
    assert len(route_doc) in (38,39)
    if len(route_doc)==39:
        h=route_doc['HURDLE_CLAIMING_SELLING'];assert h['model']=='D137_HPR_ABILITY_OR_WEIGHT' and h['research_status']=='provisional_small_sample'
    (work/'routes.json').write_text(routes)
    s=extract('stage196-work/engine.py','PY')
    def replace(old,new):
        nonlocal s
        assert s.count(old)==1,('Changed engine anchor',old[:150],s.count(old))
        s=s.replace(old,new,1)
    start=s.index('base=W/')
    end=s.index('# The refreshed private database is independent;',start)
    s=s[:start]+'''from rhp_runner_eligibility import active_runner
persistent=ROOT/'stage239-work/restored'
db=W/'prior.sqlite';ref=W/'prior-reference.csv'
legacy_db=W/'g5-original.sqlite';legacy_ref=W/'g5-original-reference.csv'
for p,view,f in [(db,'shared','candidate.sqlite'),(ref,'shared','candidate-reference.csv'),(legacy_db,'g5-stage167','candidate.sqlite'),(legacy_ref,'g5-stage167','candidate-reference.csv')]:
 shutil.copy2(persistent/view/f,p)
target=W/'unused-original.sqlite'
gate=json.loads((ROOT/'stage239-output/state.json').read_text())
assert gate['score_ready'] and gate['target']==DAY
pre=json.loads((ROOT/'data/racecards.json').read_text());active=[r for r in pre['runners'] if r.get('date')==DAY and active_runner(r)]
assert active and len({r['horse_id'] for r in active})==len(active)
assert all(stamp(r['race_time'])>NOW()+dt.timedelta(minutes=10) for r in active),'Target fields no longer wholly pre-off'
assert all(r.get('horse_id') and r.get('sire') and r.get('dam') and r.get('trainer') and r.get('jockey') and r.get('lbs') for r in active),'Incomplete current metadata'
preaudit={'active':len(active),'races':len({r['race_id'] for r in active}),'final_input_gate':True,'target':DAY}
dump(O/'preflight.json',preaudit)
''' + s[end:]
    replace("hpr=W/'hpr.sqlite';S.run([sys.executable,'scripts/stage87_hpr_storage.py','restore','--dir','data/hpr/shards','--db',str(hpr)],check=True,timeout=1200)",'''hpr=W/'hpr.sqlite';shutil.copy2(ROOT/'stage239-work/hpr-candidate.sqlite',hpr)
with sqlite3.connect(hpr) as hc:
 assert hc.execute('pragma quick_check').fetchone()[0]=='ok'
 assert not hc.execute('select 1 from hpr_ratings where race_date>=? limit 1',(DAY,)).fetchone(),'Target-date HPR present'
''')
    replace('# Capture only genuine, fresh declarations for the target day. Remove settlement fields and current price inputs.', '''# Validated G5 small-card guard: preserve original model and require complete field.
gp=ROOT/'scripts/stage128_g5_today_paper.py'
gs=gp.read_text();guard="    if len(data)<40:raise RuntimeError('Too few horses scored; refuse misleading partial card output')"
assert gs.count(guard)==1
replacement="    if data.empty:raise RuntimeError('No complete race scored')\\n    for rid, group in data.groupby('race_id'):\\n        expected=Counter(G.identity(r) for r in groups.get(str(rid),[]))\\n        actual=Counter(str(x) for x in group['identity'])\\n        if len(group)<4 or '' in expected or expected!=actual or any(n!=1 for n in expected.values()):\\n            raise RuntimeError('Incomplete or duplicate scored field: '+str(rid))"
gs=gs.replace(guard,replacement);compile(gs,str(gp),'exec');gp.write_text(gs)
# Capture only genuine, fresh declarations for the target day. Remove settlement fields and current price inputs.''')
    replace("'--models',g5,'--db',db,'--reference',ref,'--hpr',hpr", "'--models',g5,'--db',legacy_db,'--reference',legacy_ref,'--hpr',hpr")
    replace('assert sum(map(len,family_fields.values()))==sum(t in routes for t in assigned.values())', '''assert sum(map(len,family_fields.values()))==sum(t in routes for t in assigned.values())
assert sum(map(len,fields.values()))==preaudit['active'] and len(fields)==preaudit['races'],'Final gate/score field mismatch'
assert all(t in routes for t in assigned.values()),'Unmapped race type' ''')
    replace('verified_cache={}', '''def stage239_score(row):
 for key in ('model_win_probability','win_probability','raw_probability','model_score_not_calibrated_probability','raw_score_not_calibrated_win_pct','raw_model_score_not_calibrated_win_pct','raw_score'):
  try:
   v=float(row.get(key))
   if math.isfinite(v):return v
  except (TypeError,ValueError):pass
 return None
verified_cache={}''')
    # Preserve the exact source metric, not a probability-derived invented confidence gap.
    replace("raw_source_probability=r.get('win_probability','') if m.startswith('G5_') else '')","raw_source_probability=r.get('win_probability','') if m.startswith('G5_') else '',raw_model_score=stage239_score(r),raw_driver_json=r.get('driver_json',''))")
    # Ensure math is available irrespective of original engine imports.
    s="import math\n"+s
    compile(s,'stage239-engine.py','exec');(work/'engine.py').write_text(s)
    dump(out/'source-provenance.json',{'engine_source':str(path),'source_sha256':hashlib.sha256(source.encode()).hexdigest(),'engine_sha256':hashlib.sha256(s.encode()).hexdigest(),'routes_sha256':hashlib.sha256(routes.encode()).hexdigest(),'policy':'Original Stage196F route map and recipes, corrected G5 input view, no weight changes'})
def number(v):
    try:
        n=float(v)
        return n if math.isfinite(n) else None
    except (TypeError,ValueError):return None
def nap_nb(races):
    # Stage153 approved policy: initial filter >=.13, field >=5,
    # no provisional small sample; highest and second-highest per specialist.
    bymodel=C.defaultdict(list)
    for r in races:
        r['nap_nb']=None
        gap=r.get('confidence_evidence',{}).get('relative_gap')
        if r.get('selection') and r['field_size']>=5 and gap is not None and gap>=.13 and r.get('sample_status')!='SPARSE':
            bymodel[r['source_model']].append((gap,r))
    for model,rr in bymodel.items():
        rr.sort(key=lambda t:(-t[0],t[1]['race_time'],t[1]['course']))
        rr[0][1]['nap_nb']='NAP'
        if len(rr)>1 and rr[1][0]>=.10:rr[1][1]['nap_nb']='NB'
def export():
    from scripts.stage225_probability_layer import estimate
    o=P.Path('stage196-output');state=read(REPORT/'state.json')
    assert state['score_ready']
    summary=list(csv.DictReader((o/'interim-combined.csv').open()))
    full=list(csv.DictReader((o/'all-runners.csv').open()))
    routes=read(o/'routes.json');bundle=read(DATA/'stage225-calibration-parameters.json')
    assert bundle['parity']['status']=='PASS' and bundle['history_through']<TARGET
    import unicodedata
    def norm(s):return re.sub('[^a-z0-9]','',unicodedata.normalize('NFKD',str(s or '')).encode('ascii','ignore').decode().lower())
    def key(r):return r['date'],norm(r['course']),r['time']
    groups=C.defaultdict(list)
    for r in full:groups[key(r)].append(r)
    cards=read(DATA/'racecards.json');current=C.defaultdict(list)
    for r in cards['runners']:
        if r.get('date')==TARGET and active_runner(r):current[(TARGET,norm(r['course']),r['race_time'][11:16])].append(r)
    now=D.datetime.now(D.timezone.utc);rows=[]
    assert len(summary)==len(current) and {key(r) for r in summary}==set(current)
    for r in summary:
        assert r['status']=='PAPER_SELECTION',(key(r),r['status'])
        k=key(r);rt=r['race_type'];model=r['model'];rr=sorted(groups[k],key=lambda h:int(float(h['rank'])));card=current[k]
        assert len(rr)>=2 and len(rr)==len(card) and {norm(h['horse']) for h in rr}=={norm(h['horse']) for h in card}
        assert all(h['model']==model and h['race_type']==rt for h in rr) and routes[rt]['model']==model
        assert norm(rr[0]['horse'])==norm(r['rank1']) and norm(rr[1]['horse'])==norm(r['rank2'])
        off=D.datetime.fromisoformat(card[0]['race_time'].replace('Z','+00:00'));assert off>now,'OFF_BEFORE_EXPORT'
        native=[number(h.get('raw_source_probability')) for h in rr]
        if any(x is None for x in native):native=None
        scores=[number(h.get('raw_model_score')) for h in rr]
        valid_scores=all(x is not None for x in scores) and all(a>=b-1e-8 for a,b in zip(scores,scores[1:]))
        estimates=estimate(rr,model,rt,bundle,native=native,scores=scores if valid_scores else None)
        names={norm(h['horse']):h for h in card};runners=[]
        for h in estimates:
            c=names[norm(h['horse'])]
            row={'horse':h['horse'],'horse_id':c.get('horse_id'),'rank':int(float(h['rank'])),'source_model':model,'research_score':number(h.get('raw_model_score')),'trainer':c.get('trainer'),'jockey':c.get('jockey'),'official_rating':c.get('ofr'),'age':c.get('age'),'weight':c.get('lbs'),'draw':c.get('draw')}
            row.update({a:h[a] for a in ('estimated_win_probability','estimated_win_pct','probability_basis','calibration_races')})
            from scripts.stage243_commentary import driver
            evidence=driver(h)
            if evidence:row['model_drivers']=evidence
            runners.append(row)
        sim=routes[rt];gap=(scores[0]-scores[1])/max(abs(scores[0]),abs(scores[1]),.01) if valid_scores else None
        row={'date':TARGET,'course':r['course'],'time':r['time'],'race_time':card[0]['race_time'],'race_id':card[0]['race_id'],'race_name':r['race_name'],'race_type':rt,'race_group':'aw' if rt.startswith('AW_') else 'flat' if rt.startswith('TURF_') else 'jumps','source_model':model,'model':'Stage196F route-first','field_size':len(runners),'runners':runners,'selection':{'horse':runners[0]['horse'],'rank':1,'kind':'RECORDED_PRE_OFF','published_at':r['verified_at'],'pre_off_valid':True},'selection_status':'RESEARCH_ONLY','sample_status':'SPARSE' if sim['priced']<10 else 'MIN10','research_status':'provisional_small_sample' if sim['priced']<10 else 'validated_historical_route','probability_estimate_status':'AVAILABLE','probability_calibration_source_run':bundle['source_run'],'historical_simulation':{'start':'2026-10-25','end':'2026-11-23','rank':1,'roi_pct':sim['roi_pct'],'strike_rate_pct':sim['strike_rate_pct'],'priced_races':sim['priced']},'historical_roi_pct':sim['roi_pct'],'historical_strike_rate_pct':sim['strike_rate_pct'],'historical_races':sim['priced'],'confidence_evidence':{'relative_gap':round(gap,4) if gap is not None else None,'field_size':len(runners)},'verified_at':r['verified_at'],'candidate_history':True}
        if sim.get('research_status')=='provisional_small_sample':
            row.update(sample_status='SPARSE',research_status='provisional_small_sample',historical_simulation={'start':sim['history_start'],'end':sim['history_end'],'rank':1,'roi_pct':sim['roi_pct'],'strike_rate_pct':sim['strike_rate_pct'],'priced_races':sim['priced'],'in_sample':True,'source':sim['evidence_source']},route_provenance=sim['evidence_source'])
        rows.append(row)
    nap_nb(rows)
    result={'version':1,'model':'Stage196F route-first','day':TARGET,'generated_at':now.isoformat(),'status':'VALIDATED_TRIAL_CANDIDATE','races':rows,'issues':[],'model_parity_verified':False,'routing_preserved':True,'odds_used_to_select':False,'nap_nb_policy':'Stage153: min 5 runners, effective 13% score gap, max 1 NAP and 1 NB per specialist, exclude sparse samples'}
    dump(REPORT/'combined-selections.json',result)
    state.update(status='SELECTIONS_VALIDATED',score_ready=True,selection_races=len(rows),selection_runners=sum(r['field_size'] for r in rows),naps=sum(r.get('nap_nb')=='NAP' for r in rows),next_bests=sum(r.get('nap_nb')=='NB' for r in rows))
    dump(REPORT/'state.json',state)
    print('STAGE239_SELECTIONS',json.dumps({'races':len(rows),'runners':state['selection_runners'],'naps':state['naps'],'next_bests':state['next_bests']}),flush=True)
def selftest():
    rr=[{'selection':{'horse':'A'},'field_size':5,'confidence_evidence':{'relative_gap':g},'sample_status':'MIN10','source_model':'M','race_time':'2026-12-01T12:00:00Z','course':str(i)} for i,g in enumerate((.5,.4,.12,.13))]
    nap_nb(rr);assert [r['nap_nb'] for r in rr]==['NAP','NB',None,None]
    print('STAGE239_SCORE_SELFTEST_PASS')
if __name__=='__main__':
    {'materialize':materialize,'export':export,'self-test':selftest}[sys.argv[1]]()
