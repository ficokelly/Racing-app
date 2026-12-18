#!/usr/bin/env python3
"""Stage436: independently corroborated SP conversion reconciliation; isolated candidate only."""
import collections as C
import csv, functools, hashlib, json, math, re, sqlite3, sys, unicodedata
from pathlib import Path
import import_historical_ukie as I
from scripts import rules_race_scope as Scope
import stage4_match_all_recurring_races as R

root,src,out=map(Path,sys.argv[1:4]);out.mkdir(parents=True,exist_ok=True)
db=root/'candidate.sqlite';ref=root/'candidate-reference.csv'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
prior=json.loads((root/'targeted-summary.json').read_text())
assert prior['status']=='V143_TARGETED_CANDIDATE_NOT_PROMOTED' and prior['promotion_ready'] is False
assert sha(db)==prior['candidate_db_sha256'] and sha(ref)==prior['reference_sha256'] and sha(root/'review-post-targeted.jsonl')==prior['remaining_review_sha256']
def n(x):return I.normname(x)
def ck(v):
    x=n(re.sub(r'\((?:GB|IRE|AW|RH)\)',' ',str(v or ''),flags=re.I))
    return {'KEMPTONPARK':'KEMPTON','BANGOR':'BANGORONDEE','CHELMSFORDCITY':'CHELMSFORD','CATTERICKBR':'CATTERICK','CATTERICKBRIDGE':'CATTERICK','DUNDALKAW':'DUNDALK'}.get(x,x)
def present(v):return v is not None and str(v).strip().upper() not in ('','-','N/A','NA','NULL','NAN')
def state(pos,outcome):
    if pos is not None and str(pos).replace('.0','').isdigit() and float(pos)>0:return ('FINISHED',int(float(pos)))
    v=re.sub(r'[^A-Z0-9]','',str(outcome or '').upper())
    return ({'NONRUNNER':'NR','P':'PU','PULLEDUP':'PU','FELL':'F','UNSEATEDRIDER':'UR','UNSEATED':'UR','BROUGHTDOWN':'BD','RANOUT':'RO','REFUSED':'REF','DISQUALIFIED':'DQ','DSQ':'DQ','SLIPPEDUP':'SU'}.get(v,v or 'UNKNOWN'),None)
def identity(x,y):
    return n(x['horse_name'])==n(y['horse_name']) and all(present(x[k]) and present(y[k]) and n(x[k])==n(y[k]) for k in ('sire','dam'))
# These exact conversion pairs were independently confirmed against final results.
# Apply only after the full field, pedigree, identity, outcome and scope guards pass.
VERIFIED_SP_PAIRS=[
 (3.1176470588235294,3.125,'https://www.racingpost.com/results/36/newbury/2026-11-05/930486/'),
 (1.730769,1+8/11,'https://www.sportinglife.com/racing/results/2026-11-24/wolverhampton/950656/midnite-it-s-actually-pretty-good-apprentice-handicap'),
 (1.529412,1+8/15,'https://www.racingpost.com/results/394/southwell-aw/2026-12-03/932878/'),
 (2.37931,1+11/8,'https://www.racingpost.com/results/10/catterick/2026-12-02/932648/'),
 (1.166667,1+2/11,'https://www.racingpost.com/results/394/southwell-aw/2026-11-28/931886/'),
 (1.1,1+1/11,'https://www.racingpost.com/results/87/wetherby/2026-11-25/931659/'),
 (2.62069,1+13/8,'https://www.sportinglife.com/racing/meeting/2026-12-03/wincanton/122923'),
 (1.827586,1+5/6,'https://www.racingpost.com/results/61/southwell/2026-12-01/932628/'),
]
def proof(a,b):
    if not present(a) or not present(b):return None
    for old,new,url in VERIFIED_SP_PAIRS:
        if abs(float(a)-old)<=0.000001 and abs(float(b)-new)<=0.00000001:return url
    return None
def precise(a,b):
    if not present(a) or not present(b):return True
    a,b=float(a),float(b)
    if not all(map(math.isfinite,(a,b))) or a<1 or b<1:return False
    if abs(a-b)<1e-8:return True
    if proof(a,b):return True
    return abs(a-b)<0.005001 and any(abs(a-round(a,d))<1e-8 and abs(a-round(b,d))<1e-8 for d in range(2,7))
def norm(v):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(v or '').lower()) if not unicodedata.combining(c))
def person_key(v,role):
    s=norm(v).strip()
    if role=='jockey':s=re.sub(r'\s*\((?:3|5|7|10)\)\s*$','',s)
    s=s.replace("'",'').replace('\u2019','').replace('-','')
    ms=[]
    for p in re.split(r'\s*(?:&|\band\b)\s*',s):
        words=re.findall(r'[a-z0-9]+',p)
        while words and words[0] in ('mr','mrs','ms','miss','dr','sir','lady'):words.pop(0)
        ms.append(words)
    if len(ms)==2 and len(ms[0])==1 and len(ms[-1])>=2:ms[0].append(ms[-1][-1])
    return ' & '.join(' '.join(t) for t in ms)
sex={'g':'g','gelding':'g','f':'f','filly':'f','m':'m','mare':'m','c':'c','colt':'c','h':'h','horse':'h','r':'r','rig':'r'}
cx=sqlite3.connect(db);cx.row_factory=sqlite3.Row;cx.execute('pragma foreign_keys=ON')
refs={};rawrefs=C.defaultdict(list)
with ref.open(encoding='utf-8-sig',newline='') as f:
    rd=csv.DictReader(f);columns=rd.fieldnames
    for x in rd:
        assert x['stage2_race_id'] not in refs
        refs[x['stage2_race_id']]=x
        if x.get('source_race_id'):rawrefs[x.get('date'),str(x['source_race_id'])].append(x['stage2_race_id'])
review=[json.loads(line) for line in (root/'review-post-targeted.jsonl').open()]
target_reasons={'HELD_SP','SP_PRECISION_RESOLVED_FULL_FIELD_ENRICHMENT_PENDING'}
targets={}
for e in review:
    if e['reason'] not in target_reasons:continue
    k=(e['date'],str(e['source_race_id']))
    assert k not in targets,('duplicate target',k)
    targets[k]=e
assert targets and all(k[0]<='2026-12-17' and v.get('canonical_race_id') for k,v in targets.items())
groups=C.defaultdict(list);counts=C.Counter()
for fn,opener in I.source_iter(src):
    with opener() as f:
        rd=csv.DictReader(f);m=I.mapping(rd.fieldnames or [])
        if not all(m.get(k) for k in ('race_date','race_id','course','horse','finish')):continue
        for row in rd:
            def v(k):return I.value(row,m,k)
            d=v('race_date')[:10];raw=v('race_id');k=(d,raw)
            if k not in targets:continue
            co=v('course');ran=I.number(row.get('ran'));ran=int(ran) if ran is not None else None
            title=str(row.get('race_name') or '').strip();off=str(row.get('off') or '').strip()
            pos,oc=I.intpos(v('finish'));st=state(pos,oc)
            age=I.number(v('age'));draw=I.number(v('draw'))
            y={'horse_name':v('horse'),'horse_name_norm':n(v('horse')),'horse_source_id':v('horse_id') or None,'horse_country':v('country') or None,'foaled':v('foaled') or None,'finish_pos':pos,'outcome':oc,'trainer':v('trainer') or None,'jockey':v('jockey') or None,'official_rating':I.number(v('rating')),'weight_lbs':I.weight_lbs(v('weight')),'sp_decimal':I.odds(v('sp')),'draw':int(draw) if draw is not None else None,'age':int(age) if age is not None else None,'sex':v('sex') or None,'sire':v('sire') or None,'dam':v('dam') or None,'rpr':I.number(v('rpr')),'topspeed':I.number(v('ts')),'race_comment':v('comment') or None,'beaten':v('beaten') or None}
            for c in ('official_rating','rpr','topspeed','age'):
                if y[c] is not None and y[c]<=0:y[c]=None
            groups[k].append({'course':co,'ran':ran,'title':title,'off':off,'type':v('race_type'),'dist':I.distance_f(v('distance'),m['distance'] or '') if m.get('distance') else None,'going':v('going'),'class':v('race_class'),'state':st,'run':y})
print('TARGETED_V143_SOURCE_GROUPS',json.dumps({'requested':len(targets),'found':len(groups)}),flush=True)
cx.execute('create table if not exists kaggle_v143_targeted_actions (race_id text primary key references historical_races(id),source_race_id text not null,action text not null,source_version int not null,added_runners int not null,changed_cells int not null,held_columns text not null)')
aliases={(x['role'],x['canonical_key'],x['kaggle_key']):(x['first_verified_date'],x['last_verified_date']) for x in cx.execute('select * from kaggle_v143_person_alias_registry')}
def person_equal(a,b,role,d):
    ka,kb=person_key(a,role),person_key(b,role)
    if ka==kb:return True
    dates=aliases.get((role,ka,kb))
    return bool(dates and dates[0]<=d<=dates[1])
@functools.lru_cache(maxsize=20000)
def known_id(name,sire,dam):
    ids=set()
    for x in cx.execute('select distinct horse_source_id,sire,dam from historical_runs where horse_name_norm=? and horse_source_id is not null and horse_source_id<>?',(name,'')):
        if n(x['sire'])==n(sire) and n(x['dam'])==n(dam):ids.add(str(x['horse_source_id']))
    return (next(iter(ids)) if len(ids)==1 else None,len(ids))
def day(d):
    races={}
    for x in cx.execute('select * from historical_races where race_date=?',(d,)):races[x['id']]={**dict(x),'runs':{}}
    for x in cx.execute('select u.* from historical_runs u join historical_races r on u.race_id=r.id where r.race_date=?',(d,)):
        if state(x['finish_pos'],x['outcome'])[0]=='NR':continue
        r=races[x['race_id']]
        h=n(x['horse_name'])
        if h in r['runs']:r['duplicated_name']=True
        r['runs'][h]=dict(x)
    return races
runcols=[x[1] for x in cx.execute('pragma table_info(historical_runs)')]
addedrefs=[];results=[];resolved_keys=set();changed_cells=0;added_runs=0;added_races=0
def verdict(e,status,**kw):
    counts[status]+=1;results.append({'date':e['date'],'course':e['course'],'source_race_id':e['source_race_id'],'original_reason':e['reason'],'status':status,**kw})
def surface(co,typ,going):
    if n(typ) in ('HURDLE','CHASE','NHFLAT','NATIONALHUNTFLAT','STEEPLECHASE','HUNTERCHASE'):return 'Turf'
    if n(typ)!='FLAT':return None
    if '(AW)' in co.upper() or ck(co) in ('DUNDALK','CHELMSFORD','WOLVERHAMPTON') or re.search(r'\bstandard\b',going,re.I):return 'AW'
    if re.search(r'\b(?:good|soft|heavy|firm|yielding)\b',going,re.I):return 'Turf'
    return None
def process(k,e,rr):
    global changed_cells,added_runs,added_races
    d,raw=k
    if not rr:return verdict(e,'HELD_SOURCE_NOT_FOUND')
    meta={(r['course'],r['title'],r['off'],r['type'],r['dist'],r['going'],r['class'],r['ran']) for r in rr}
    if len(meta)!=1:return verdict(e,'HELD_SOURCE_METADATA_CONFLICT')
    co,title,off,typ,dist,going,cls,ran=next(iter(meta));reg=R.region(co);surf=surface(co,typ,going)
    if re.search(r'\b(?:arab|arabian)\s+(?:race|stakes)\b',title,re.I):
        resolved_keys.add(k);return verdict(e,'EXCLUDED_ARAB_RACE',title=title)
    if Scope.classify(typ,title,reg)!=Scope.RULES:return verdict(e,'HELD_SCOPE',title=title)
    if not off or not typ or not dist or not going or not surf:return verdict(e,'HELD_SOURCE_METADATA_INCOMPLETE',title=title,source_type=typ,going=going)
    target={}
    for z in rr:
        y=z['run'];h=n(y['horse_name']);st=z['state']
        if st[0]=='NR':continue
        if not h or h in target or not all(present(y[c]) for c in ('trainer','jockey','sire','dam','sex','age')):
            return verdict(e,'HELD_SOURCE_IDENTITY_OR_FIELD_INCOMPLETE',horse=y['horse_name'])
        if st[0] not in ('FINISHED','F','PU','UR','BD','RO','DQ','SU','RR','REF','DNF','CO','VO','L','R','U','B'):return verdict(e,'HELD_SOURCE_OUTCOME_UNKNOWN',horse=y['horse_name'],outcome=st)
        target[h]=(y,st)
    if not target or not ran or ran!=len(target) or not any(st==('FINISHED',1) for y,st in target.values()):return verdict(e,'HELD_SOURCE_FIELD_COUNT_OR_WINNER',title=title,expected=ran,actual=len(target))
    races=day(d);same=[r for r in races.values() if ck(r['course'])==ck(co) and set(r['runs'])&set(target)];other=[r['id'] for r in races.values() if ck(r['course'])!=ck(co) and set(r['runs'])&set(target)]
    raw_matches=[x for x in rawrefs.get((d,raw),[]) if x in races]
    existing=e.get('canonical_race_id')
    if existing:
        if existing not in races or len(same)!=1 or same[0]['id']!=existing:return verdict(e,'HELD_CANONICAL_LINK_CONFLICT',existing=existing,other=other)
        r=same[0]
    elif len(same)==1:r=same[0]
    elif not same:r=None
    else:return verdict(e,'HELD_MULTIPLE_CANDIDATE_FIELDS',matched_ids=[x['id'] for x in same])
    if other:return verdict(e,'HELD_SAME_DAY_OTHER_EVENT_OVERLAP',other=other)
    if raw_matches and (r is None or raw_matches!=[r['id']]):return verdict(e,'HELD_RAW_REFERENCE_CONFLICT',raw_reference_ids=raw_matches)
    if r is not None:
        rid=r['id'];old=r['runs']
        if r.get('duplicated_name') or not old or not set(old)<=set(target):return verdict(e,'HELD_EXISTING_ROSTER_NOT_SUBSET',canonical_id=rid)
        if len(old)<2 and set(old)!=set(target):return verdict(e,'HELD_PARTIAL_SINGLE_RUNNER_AMBIGUOUS',canonical_id=rid)
        if not refs.get(rid) or Scope.classify(r['race_type'],refs[rid].get('race_name'),refs[rid].get('region_scope'))!=Scope.RULES:return verdict(e,'HELD_CANONICAL_SCOPE',canonical_id=rid)
        if n(r['race_type'])!=n(typ):return verdict(e,'HELD_RACE_TYPE',canonical_id=rid,canonical=r['race_type'],kaggle=typ)
        if cx.execute('select 1 from kaggle_v143_reconciliation where race_id=?',(rid,)).fetchone():return verdict(e,'HELD_ALREADY_RECONCILED_SOURCE_RACE',canonical_id=rid)
        for h,x in old.items():
            y,st=target[h]
            if not identity(x,y) or state(x['finish_pos'],x['outcome'])!=st:return verdict(e,'HELD_IDENTITY_OR_OUTCOME',canonical_id=rid,horse=x['horse_name'])
            if not precise(x['sp_decimal'],y['sp_decimal']):return verdict(e,'HELD_MATERIAL_SP',canonical_id=rid,horse=x['horse_name'],canonical=x['sp_decimal'],kaggle=y['sp_decimal'])
    else:
        rid=I.SOURCE+':'+d+':'+I.normhead(co)+':'+re.sub('[^a-zA-Z0-9_-]','',raw)[:90]
        old={}
        if rid in refs or cx.execute('select 1 from historical_races where id=?',(rid,)).fetchone():return verdict(e,'HELD_CANONICAL_KEY_COLLISION',canonical_id=rid)
    additions=[]
    used_ids={str(x['horse_source_id']) for x in old.values() if present(x['horse_source_id'])}
    for h,(y,st) in target.items():
        if h in old:continue
        yi=dict(y);sid,howmany=known_id(yi['horse_name_norm'],yi['sire'],yi['dam'])
        if howmany>1:return verdict(e,'HELD_MULTIPLE_HISTORICAL_HORSE_IDS',horse=yi['horse_name'])
        yi['horse_source_id']=sid
        if sid and sid in used_ids:return verdict(e,'HELD_DUPLICATE_HORSE_ID',horse=yi['horse_name'])
        if sid and cx.execute('select 1 from historical_runs u join historical_races r on u.race_id=r.id where r.race_date=? and u.horse_source_id=? and r.id<>?',(d,sid,rid)).fetchone():return verdict(e,'HELD_HORSE_ID_OTHER_EVENT',horse=yi['horse_name'])
        if sid:used_ids.add(sid)
        yi['race_id']=rid;yi['runner_key']='id:'+sid if sid else 'name:'+yi['horse_name_norm']
        if r and cx.execute('select 1 from historical_runs where race_id=? and runner_key=?',(rid,yi['runner_key'])).fetchone():return verdict(e,'HELD_RUNNER_KEY_COLLISION',horse=yi['horse_name'])
        additions.append(yi)
    # All checks complete: apply entire field atomically.
    changes=C.Counter();held=C.Counter();supplemental=C.Counter();held_detail=[]
    if r is None:
        cx.execute('insert into historical_races values(?,?,?,?,?,?,?,?,?)',(rid,d,co,typ,surf,dist,going,cls or None,I.SOURCE))
        newref={'stage2_race_id':rid,'date':d,'course':co,'race_type':typ,'race_name':title,'region_scope':reg,'source_race_id':raw}
        refs[rid]=newref;addedrefs.append(newref);rawrefs[d,raw].append(rid);added_races+=1
    for yi in additions:
        cx.execute('insert into historical_runs values('+','.join('?' for _ in runcols)+')',tuple(yi[c] for c in runcols));added_runs+=1
    for h,x in old.items():
        y,st=target[h];updates={}
        for c in ('trainer','jockey','sex','age','official_rating','weight_lbs','sp_decimal','draw','rpr','topspeed','race_comment','beaten','horse_country','foaled'):
            a,b=x[c],y[c]
            if not present(b):
                if present(a):supplemental[c]+=1
                continue
            if a==b:continue
            if c in ('trainer','jockey') and present(a):
                if person_equal(a,b,c,d):continue
                held[c]+=1;held_detail.append({'horse':x['horse_name'],'column':c,'canonical':a,'kaggle':b});continue
            if c=='sex' and present(a) and not (sex.get(norm(a)) and sex.get(norm(a))==sex.get(norm(b))):
                held[c]+=1;held_detail.append({'horse':x['horse_name'],'column':c,'canonical':a,'kaggle':b});continue
            if c in ('age','horse_country','foaled') and present(a):
                held[c]+=1;held_detail.append({'horse':x['horse_name'],'column':c,'canonical':a,'kaggle':b});continue
            updates[c]=b;changes[c]+=1
        if updates:cx.execute('update historical_runs set '+','.join('"'+c+'"=?' for c in updates)+' where race_id=? and runner_key=?',(*updates.values(),rid,x['runner_key']))
    status='SOURCE_FIELD_ADDED' if r is None else 'SOURCE_PARTIAL_FIELD_COMPLETED' if additions else 'SOURCE_FIELDS_ENRICHED'
    changed_cells+=sum(changes.values());resolved_keys.add(k)
    cx.execute('insert into kaggle_v143_targeted_actions values(?,?,?,?,?,?,?)',(rid,raw,status,143,len(additions),sum(changes.values()),json.dumps(held,sort_keys=True)))
    cx.execute('insert into kaggle_v143_reconciliation values(?,?,?,?,?,?,?,?)',(rid,raw,143,'EXACT_SOURCE_FIELD_PROTECTED_CONFLICTS_HELD' if held else 'EXACT_SOURCE_FIELD_RECONCILED',sum(changes.values()),json.dumps(changes,sort_keys=True),json.dumps(supplemental,sort_keys=True),json.dumps(held,sort_keys=True)))
    verdict(e,status,canonical_id=rid,title=title,added_runners=len(additions),source_runner_count=len(target),changed_cells=sum(changes.values()),protected_fields_held=dict(held),protected_detail=held_detail,sp_conversion_evidence=[{'horse':x['horse_name'],'old':x['sp_decimal'],'kaggle':target[h][0]['sp_decimal'],'url':proof(x['sp_decimal'],target[h][0]['sp_decimal'])} for h,x in old.items() if proof(x['sp_decimal'],target[h][0]['sp_decimal'])])
    cx.commit()
for k,e in sorted(targets.items()):process(k,e,groups.get(k,[]))
if addedrefs:
    with ref.open('a',encoding='utf-8',newline='') as f:csv.DictWriter(f,fieldnames=columns,extrasaction='ignore').writerows(addedrefs)
assert cx.execute('pragma quick_check').fetchone()[0]=='ok' and not cx.execute('pragma foreign_key_check').fetchone()
final_counts={t:cx.execute('select count(*) from '+t).fetchone()[0] for t in ('historical_races','historical_runs')}
assert not added_races and not added_runs
assert final_counts=={'historical_races':prior['canonical_counts']['historical_races']+added_races,'historical_runs':prior['canonical_counts']['historical_runs']+added_runs}
assert cx.execute('select max(race_date) from historical_races').fetchone()[0]=='2026-12-17'
cx.close()
(root/'sp-correction-results.json').write_text(json.dumps(results,indent=2,sort_keys=True)+'\n')
# Keep unresolved targeted cases and all other original review decisions. The new
# targeted-results file retains protected detail from partially enriched fields.
with (root/'review-post-sp-correction.jsonl').open('w') as f:
    for e in review:
        if e['reason'] in target_reasons and (e['date'],str(e['source_race_id'])) in resolved_keys:continue
        f.write(json.dumps(e)+'\n')
summary={'status':'V143_SP_CANDIDATE_NOT_PROMOTED','promotion_ready':False,'version':143,'through':'2026-12-17','previous_candidate_sha256':prior['candidate_db_sha256'],'candidate_db_sha256':sha(db),'reference_sha256':sha(ref),'canonical_counts':final_counts,'source_target_fields':len(targets),'result_counts':dict(counts),'new_source_races':added_races,'new_source_runners':added_runs,'enriched_cells':changed_cells,'targeted_results_sha256':sha(root/'sp-correction-results.json'),'remaining_review_sha256':sha(root/'review-post-sp-correction.jsonl'),'externally_corroborated_conversion_cells':sum(len(r.get('sp_conversion_evidence',[])) for r in results),'verified_pair_sources':VERIFIED_SP_PAIRS,'remaining_targeted_examples':[r for r in results if r['status'].startswith('HELD')][:30],'notes':['Retained V143 source only, no Kaggle download. Exact scope, complete roster, result and pedigree gates before insertion; no duplicate date/horse/race. Source-native debutant rows without verified provider ID retain null ID, never invented. Material SP/outcome and protected identity/person variance held. No publication or model consumer cutover.']}
(root/'sp-correction-summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
(out/'summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
print('V143_SP_CORRECTION_SUMMARY',json.dumps(summary),flush=True)
