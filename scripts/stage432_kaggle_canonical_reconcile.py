#!/usr/bin/env python3
"""V143 full-field reconciliation into isolated candidate, not an approved scoring checkpoint."""
import collections as C
import csv, functools, hashlib, itertools, json, os, re, sqlite3, sys, tempfile
from pathlib import Path
import import_historical_ukie as I
from scripts import rules_race_scope as Scope
import stage4_match_all_recurring_races as R

src,db,ref,out=map(Path,sys.argv[1:5]);out.mkdir(parents=True,exist_ok=True)
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def ck(v):
    x=I.normname(re.sub(r'\s*\((?:GB|IRE|AW|RH)\)\s*$', '',str(v or ''),flags=re.I))
    return {'KEMPTONPARK':'KEMPTON','BANGOR':'BANGORONDEE','CHELMSFORDCITY':'CHELMSFORD','CATTERICKBR':'CATTERICK','CATTERICKBRIDGE':'CATTERICK'}.get(x,x)
def n(v):return I.normname(v)
def present(v):return v is not None and str(v).strip().upper() not in ('','-','N/A','NA','NULL','NAN')
def same(a,b):
    if not present(a) or not present(b):return False
    if isinstance(a,(int,float)) and isinstance(b,(int,float)):return abs(a-b)<0.00001
    return str(a).strip()==str(b).strip()
def status(pos,o):
    if pos is not None and str(pos).replace('.0','').isdigit() and float(pos)>0:return ('FINISHED',int(float(pos)))
    v=re.sub(r'[^A-Z0-9]','',str(o or '').upper())
    return ({'NONRUNNER':'NR','PU':'PU','P':'PU','PULLEDUP':'PU','FELL':'F','UNSEATEDRIDER':'UR','UNSEATED':'UR','BROUGHTDOWN':'BD','RANOUT':'RO','REFUSED':'REF','REFUSEDTO RACE':'REF','DISQUALIFIED':'DQ','DSQ':'DQ','DQ':'DQ','SU':'SU','SLIPPEDUP':'SU'}.get(v,v or 'UNKNOWN'),None)
def identity(x,y):
    if n(x['horse_name'])!=n(y['horse']):return False
    # Source lacks horse IDs. Require BOTH pedigree parents, or an exact shared ID if present.
    if any(present(x[k]) and present(y[k]) and n(x[k])!=n(y[k]) for k in ('sire','dam')):return False
    if all(present(x[k]) and present(y[k]) and n(x[k])==n(y[k]) for k in ('sire','dam')):return True
    return present(x['horse_source_id']) and present(y['horse_id']) and str(x['horse_source_id'])==str(y['horse_id'])
def rank_ok(x):
    st=[r['status'] for r in x.values()]
    return bool(st and any(a==('FINISHED',1) for a in st) and all(a[0] in ('FINISHED','F','PU','UR','BD','RO','DQ','SU','RR','REF','DNF','CO','VO','UR','L','R','U','B') for a in st))
before=(sha(db),sha(ref))
refs={}
with ref.open(encoding='utf-8-sig',newline='') as f:
    for r in csv.DictReader(f):
        assert r['stage2_race_id'] not in refs
        refs[r['stage2_race_id']]=r
cx=sqlite3.connect(db);cx.row_factory=sqlite3.Row
cx.execute('pragma foreign_keys=ON')
cx.execute('pragma synchronous=NORMAL')
old_counts={t:cx.execute('select count(*) from '+t).fetchone()[0] for t in ('historical_races','historical_runs')}
old_dates=cx.execute('select min(race_date),max(race_date) from historical_races').fetchone()
manual_ids={x[0] for x in cx.execute('select id from historical_races where source<>?',(I.SOURCE,))}
assert not cx.execute('select 1 from sqlite_master where name=?',('kaggle_v143_reconciliation',)).fetchone()
cx.execute('create table kaggle_v143_reconciliation (race_id text primary key references historical_races(id), kaggle_raw_race_id text not null, version integer not null check(version=143), status text not null, changed_cells integer not null, changed_columns text not null, supplemental_columns text not null, held_columns text not null)')
@functools.lru_cache(maxsize=24)
def day(d):
    bycourse=C.defaultdict(list); byid={}
    for x in cx.execute('select * from historical_races where race_date=?',(d,)):
        r=dict(x);r['runs']={};r['duplicate_name']=False
        byid[r['id']]=r;bycourse[ck(r['course'])].append(r)
    for x in cx.execute('select u.* from historical_runs u join historical_races r on u.race_id=r.id where r.race_date=?',(d,)):
        if status(x['finish_pos'],x['outcome'])[0]=='NR':continue
        r=byid[x['race_id']];k=n(x['horse_name'])
        if k in r['runs']:r['duplicate_name']=True
        r['runs'][k]=dict(x)
    return bycourse
counts=C.Counter();bysource=C.defaultdict(C.Counter);cells=C.defaultdict(C.Counter);files=[]
manual_matched=set();manual_accepted=set();seen=set();canonical_seen=set()
# Candidate-sensitive fields only; retain stable names, IDs, canonical dates/result keys and existing scope.
numeric={'official_rating':'rating','rpr':'rpr','topspeed':'ts','draw':'draw','age':'age'}
string={'trainer':'trainer','jockey':'jockey','sex':'sex','sire':'sire','dam':'dam','race_comment':'comment','beaten':'beaten','horse_country':'country','foaled':'foaled'}
# Blank source values must not erase richer verified supplemental evidence.
protected={'trainer','jockey','sire','dam','horse_country','foaled','age','sex'}
holdf=(out/'review.jsonl').open('w',encoding='utf-8')
def hold(reason,key,r=None,detail=None):
    counts[reason]+=1
    holdf.write(json.dumps({'reason':reason,'date':key[0],'course':key[1],'source_race_id':key[2],'canonical_race_id':r and r['id'],'original_source':r and r['source'],'detail':detail},default=str)+'\n')
def assess(key,rows):
    if key in seen:raise RuntimeError('same race key across source files: abort rather than apply incomplete groups')
    seen.add(key);counts['complete_source_groups']+=1
    d,co,raw=key
    meta={(r['course'],r['title'],r['type'],r['ran']) for r in rows}
    if len(meta)!=1:
        hold('HELD_INCONSISTENT_SOURCE_RACE_METADATA',key,detail=list(meta));return
    venue,title,typ,ran=next(iter(meta)); region=R.region(venue)
    if region not in ('GB','IRELAND'):
        counts['outside_or_unresolved_ukie']+=1;return
    scope=Scope.classify(typ,title,region)
    if scope!=Scope.RULES:
        counts['outside_or_review_rules_scope']+=1;return
    target={}
    for y in rows:
        if y['status'][0]=='NR':continue
        y['status']=tuple(y['status'])
        h=n(y['horse'])
        if not h or h in target:
            hold('HELD_DUPLICATE_OR_BLANK_SOURCE_RUNNER',key);return
        target[h]=y
    if not target:return
    if ran and ran>0 and ran!=len(target):
        hold('HELD_SOURCE_RUNNER_COUNT_MISMATCH',key,detail={'ran':ran,'active':len(target)});return
    if not rank_ok(target):
        hold('HELD_INCOMPLETE_SOURCE_OUTCOMES',key);return
    options=day(d).get(co,[])
    exact=[r for r in options if not r['duplicate_name'] and set(r['runs'])==set(target)]
    rawmatch=[r for r in options if str(refs.get(r['id'],{}).get('source_race_id',''))==raw]
    if len(exact)!=1 or (rawmatch and (len(rawmatch)!=1 or rawmatch[0]['id']!=exact[0]['id'])):
        overlaps=[{'id':r['id'],'source':r['source'],'overlap':len(set(r['runs'])&set(target)),'current_runners':len(r['runs'])} for r in options if set(r['runs'])&set(target) or r in rawmatch]
        hold('HELD_NO_UNIQUE_EXACT_ROSTER' if overlaps or exact else 'SOURCE_FIELD_WITHOUT_CANONICAL_MATCH',key,detail={'title':title,'source_runners':len(target),'overlaps':overlaps});return
    r=exact[0];rid=r['id'];s=r['source'];stat=bysource[s]
    if rid in canonical_seen:raise RuntimeError('multiple source fields match same canonical race; stop candidate')
    canonical_seen.add(rid);stat['roster_matched']+=1
    if rid in manual_ids:manual_matched.add(rid)
    rf=refs.get(rid)
    if not rf or Scope.classify(r['race_type'],rf.get('race_name'),rf.get('region_scope'))!=Scope.RULES:
        stat['held_scope']+=1;hold('HELD_CANONICAL_SCOPE',key,r);return
    if any(not identity(x,target[h]) for h,x in r['runs'].items()):
        stat['held_identity']+=1;hold('HELD_IDENTITY',key,r, [x['horse_name'] for h,x in r['runs'].items() if not identity(x,target[h])]);return
    if any(status(x['finish_pos'],x['outcome'])!=target[h]['status'] for h,x in r['runs'].items()):
        stat['held_outcome']+=1;hold('HELD_OUTCOME',key,r,[{'horse':x['horse_name'],'canonical':status(x['finish_pos'],x['outcome']),'kaggle':target[h]['status']} for h,x in r['runs'].items() if status(x['finish_pos'],x['outcome'])!=target[h]['status']]);return
    if any(present(x['sp_decimal']) and present(target[h]['data']['sp_decimal']) and not same(x['sp_decimal'],target[h]['data']['sp_decimal']) for h,x in r['runs'].items()):
        stat['held_sp']+=1;hold('HELD_SP',key,r,[{'horse':x['horse_name'],'canonical':x['sp_decimal'],'kaggle':target[h]['data']['sp_decimal']} for h,x in r['runs'].items() if present(x['sp_decimal']) and present(target[h]['data']['sp_decimal']) and not same(x['sp_decimal'],target[h]['data']['sp_decimal'])]);return
    # Existing course/type/distance remain stable. Compare source race type before enrichment.
    if n(r['race_type'])!=n(typ):
        stat['held_race_type']+=1;hold('HELD_RACE_TYPE',key,r,{'canonical':r['race_type'],'kaggle':typ});return
    changed=C.Counter();supplemental=C.Counter();held=C.Counter()
    for h,x in r['runs'].items():
        y=target[h];updates={}
        for col,val in y['data'].items():
            st=cells[s+'|'+col];old=x[col]
            if not present(val):
                if present(old):st['supplemental_only']+=1;supplemental[col]+=1
                continue
            if same(old,val):st['matches']+=1;continue
            # Preserve stable identity/person labels. Contradictions require review; formatting
            # equivalents do not introduce new trainer/jockey keys or horse aliases.
            if col in protected and present(old):
                if n(old)==n(val):st['equivalent_preserved']+=1
                else:
                    st['held_nonblank_conflict']+=1;held[col]+=1
                    hold('HELD_PROTECTED_FIELD_CONFLICT',key,r,{'horse':x['horse_name'],'field':col,'canonical':old,'kaggle':val})
                continue
            # Keep zero/negative invalid numeric ratings/weights out; draw=0 may be legitimate NH.
            if col in ('rpr','topspeed','official_rating','weight_lbs','age') and isinstance(val,(float,int)) and val<=0:
                st['invalid_source_value_held']+=1;continue
            st['filled_blank' if not present(old) else 'replaced_existing']+=1
            changed[col]+=1;updates[col]=val
        if updates:
            cx.execute('update historical_runs set '+','.join('"'+k+'"=?' for k in updates)+' where race_id=? and runner_key=?',(*updates.values(),rid,x['runner_key']))
            stat['changed_runners']+=1
    stage='EXACT_SOURCE_FIELD_PROTECTED_CONFLICTS_HELD' if held else 'EXACT_SOURCE_FIELD_RECONCILED'
    cx.execute('insert into kaggle_v143_reconciliation values(?,?,?,?,?,?,?,?)',(rid,raw,143,stage,sum(changed.values()),json.dumps(changed,sort_keys=True),json.dumps(supplemental,sort_keys=True),json.dumps(held,sort_keys=True)))
    stat['exact_source_fields']+=1;stat['modified_fields']+=bool(changed);stat['changed_cells']+=sum(changed.values());stat['protected_holds']+=sum(held.values())
    if rid in manual_ids and not held:manual_accepted.add(rid)
def scan_file(fn,opener,sortdir):
    with opener() as f:
        reader=csv.DictReader(f);m=I.mapping(reader.fieldnames or [])
        fi={'path':fn,'recognized':all(m.get(k) for k in ('race_date','race_id','course','horse','finish')),'rows':0,'min':None,'max':None}
        files.append(fi)
        if not fi['recognized']:return
        p=sortdir/'race-sort.sqlite'
        if p.exists():p.unlink()
        with sqlite3.connect(p) as stage:
            stage.execute('pragma journal_mode=OFF');stage.execute('pragma synchronous=OFF')
            stage.execute('create table src(d text,co text,raw text,seq integer,payload text,primary key(d,co,raw,seq)) without rowid')
            batch=[]
            for row in reader:
                def v(k):return I.value(row,m,k)
                rd=v('race_date');d=rd[:10] if re.fullmatch(r'\d{4}-\d{2}-\d{2}',rd[:10]) else I.dateparse(rd)
                co,raw,h=v('course'),v('race_id'),v('horse')
                fi['rows']+=1
                if not d or not co or not raw or not h:counts['invalid_source_identity_rows']+=1;continue
                if d>'2026-12-17':counts['future_source_rows_excluded']+=1;continue
                fi['min']=d if not fi['min'] or d<fi['min'] else fi['min'];fi['max']=d if not fi['max'] or d>fi['max'] else fi['max']
                ran=I.number(row.get('ran'));ran=int(ran) if ran is not None else None
                pos,o=I.intpos(v('finish'))
                y={k:v(k) for k in ('horse','horse_id','sire','dam')}
                y.update(course=co,title=str(row.get('race_name') or '').strip(),type=v('race_type'),ran=ran,status=status(pos,o))
                y['data']={**{k:I.number(v(a)) for k,a in numeric.items()},**{k:v(a) for k,a in string.items()},'weight_lbs':I.weight_lbs(v('weight')),'sp_decimal':I.odds(v('sp'))}
                batch.append((d,ck(co),raw,fi['rows'],json.dumps(y,ensure_ascii=False,separators=(',',':'))))
                if len(batch)>=10000:stage.executemany('insert into src values(?,?,?,?,?)',batch);stage.commit();batch.clear()
            if batch:stage.executemany('insert into src values(?,?,?,?,?)',batch);stage.commit()
            print('SOURCE_GROUP_SORT_READY',json.dumps(fi),flush=True)
            for key,rs in itertools.groupby(stage.execute('select d,co,raw,payload from src order by d,co,raw,seq'),key=lambda x:x[:3]):
                assess(key,[json.loads(r[3]) for r in rs])
                if counts['complete_source_groups']%5000==0:cx.commit()
        p.unlink();cx.commit()
        print('FILE_RECONCILED',json.dumps({'path':fn,'counts':dict(counts),'canonical_fields_matched':len(canonical_seen),'supplemental_matches':len(manual_matched)}),flush=True)
with tempfile.TemporaryDirectory(prefix='v143-sort-',dir=os.environ.get('RUNNER_TEMP')) as tmp:
    for fn,opener in I.source_iter(src):scan_file(fn,opener,Path(tmp))
assert any(f['recognized'] and f['rows']>0 for f in files)
holdf.close()
cx.commit()
assert {t:cx.execute('select count(*) from '+t).fetchone()[0] for t in old_counts}==old_counts
assert tuple(cx.execute('select min(race_date),max(race_date) from historical_races').fetchone())==tuple(old_dates)
assert cx.execute('pragma quick_check').fetchone()[0]=='ok'
assert not cx.execute('pragma foreign_key_check').fetchone()
cx.close()
assert sha(ref)==before[1]
summary={'status':'V143_ISOLATED_CANDIDATE_NOT_PROMOTED','version':143,'through':old_dates[1],'original_db_sha256':before[0],'candidate_db_sha256':sha(db),'unchanged_reference_sha256':before[1],'canonical_counts_unchanged':old_counts,'source_files':files,'counts':dict(counts),'supplemental_source_races':len(manual_ids),'supplemental_roster_matched':len(manual_matched),'supplemental_exact_reconciled_without_protected_holds':len(manual_accepted),'supplemental_remaining_or_held':len(manual_ids-manual_accepted),'by_original_source':dict(bysource),'field_counts':dict(cells),'review_sha256':sha(out/'review.jsonl'),'promotion_ready':False,'notes':['Full source race grouping on disk, including noncontiguous rows. Only existing exact active fields enriched; unmatched and partial source fields retained in encrypted review for later targeted reconciliation. No row or reference deleted; stable keys preserved. No changes written to approved production state. Requires conflict review, missing field reconciliation, adapter regression and fresh rate rebuild.']}
(out/'summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
print('V143_CANDIDATE_SUMMARY',json.dumps({k:v for k,v in summary.items() if k not in ('source_files','field_counts')}),flush=True)
