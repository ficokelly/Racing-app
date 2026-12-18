#!/usr/bin/env python3
"""Read-only V143 vs verified canonical checkpoint audit; no model inputs changed."""
import collections as C
import csv, functools, hashlib, itertools, json, os, re, sqlite3, sys
from pathlib import Path
import import_historical_ukie as I

src=Path(sys.argv[1]); db=Path(sys.argv[2]); ref=Path(sys.argv[3]); output=Path(sys.argv[4])
def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def ck(v):
    # Conservative venue aliases only; leave uncertain matches for review.
    return I.normname(re.sub(r'\s*\((?:GB|IRE|AW)\)\s*$', '', str(v or ''),flags=re.I))
def name(v): return I.normname(v)
def present(v): return v is not None and str(v).strip() not in ('','-','N/A','NA')
def same(a,b):
    if not present(a) or not present(b): return False
    if isinstance(a,(int,float)) and isinstance(b,(int,float)):return abs(a-b)<0.00001
    return str(a).strip().casefold()==str(b).strip().casefold()
def status(pos,o):
    if pos is not None:return ('FINISHED',int(pos))
    v=str(o or '').upper().replace('-','').replace(' ','')
    return ('NR',None) if v in ('NR','NONRUNNER') else (v,None)
def source_status(p):return status(*I.intpos(p))
def identity(x,y):
    # Same name plus corroborating stable source identity or both matching parents.
    if name(x['horse_name'])!=name(y['horse']):return False
    if any(present(x[k]) and present(y[k]) and name(x[k])!=name(y[k]) for k in ('sire','dam')):return False
    if all(present(x[k]) and present(y[k]) and name(x[k])==name(y[k]) for k in ('sire','dam')):return True
    return present(x['horse_source_id']) and present(y['horse_id']) and str(x['horse_source_id'])==str(y['horse_id'])
before=(sha(db),sha(ref))
refs={}
with ref.open(encoding='utf-8-sig',newline='') as f:
    for r in csv.DictReader(f):
        if r['stage2_race_id'] in refs:raise ValueError('duplicate canonical reference')
        refs[r['stage2_race_id']]=r
cx=sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True);cx.row_factory=sqlite3.Row
cx.execute('pragma query_only=ON')
print('CANONICAL_SOURCE_INVENTORY',json.dumps([dict(x) for x in cx.execute('select source,count(*) as races,min(race_date) as first,max(race_date) as last from historical_races group by source')]),flush=True)
rows_by_source={x['source']:x['n'] for x in cx.execute('select r.source,count(*) n from historical_runs u join historical_races r on r.id=u.race_id group by r.source')}
base={x['source']:dict(x) for x in cx.execute('select source,count(*) as races,min(race_date) as first,max(race_date) as last from historical_races group by source')}
manual_ids={x[0] for x in cx.execute('select id from historical_races where source<>?',(I.SOURCE,))}
@functools.lru_cache(maxsize=24)
def day(d):
    bycourse=C.defaultdict(list); byid={}
    for x in cx.execute('select * from historical_races where race_date=?',(d,)):
        rr=dict(x);rr['runs']={};rr['duplicate_name']=False
        byid[rr['id']]=rr;bycourse[ck(rr['course'])].append(rr)
    for x in cx.execute('select u.* from historical_runs u join historical_races r on u.race_id=r.id where r.race_date=?',(d,)):
        if status(x['finish_pos'],x['outcome'])[0]=='NR':continue
        r=byid[x['race_id']];n=name(x['horse_name'])
        if n in r['runs']:r['duplicate_name']=True
        r['runs'][n]=dict(x)
    return bycourse
fields=C.Counter(); bysource=C.defaultdict(C.Counter); compare=C.defaultdict(C.Counter); files=[]
seen=set(); covered_manual=set(); matched=set(); first=None; last=None
numeric={'official_rating':'rating','rpr':'rpr','topspeed':'ts','draw':'draw','age':'age'}
string={'trainer':'trainer','jockey':'jockey','sex':'sex','sire':'sire','dam':'dam','race_comment':'comment','beaten':'beaten','horse_country':'country','foaled':'foaled'}
def source_rows(fn,opener):
    with opener() as f:
        reader=csv.DictReader(f); m=I.mapping(reader.fieldnames or [])
        recognized=all(m.get(k) for k in ('race_date','race_id','course','horse','finish'))
        fi={'path':fn,'recognized':recognized,'columns':reader.fieldnames,'rows':0,'date_min':None,'date_max':None}
        files.append(fi)
        if not recognized:return
        for row in reader:
            def v(k):return I.value(row,m,k)
            rawdate=v('race_date'); d=rawdate[:10] if re.fullmatch(r'\d{4}-\d{2}-\d{2}',rawdate[:10]) else I.dateparse(rawdate)
            co=v('course');rid=v('race_id');h=v('horse')
            fi['rows']+=1
            if not d or not co or not rid or not h:fields['INVALID_SOURCE_IDENTITY_ROWS']+=1;continue
            if fi['date_min'] is None or d<fi['date_min']:fi['date_min']=d
            if fi['date_max'] is None or d>fi['date_max']:fi['date_max']=d
            if d>'2026-12-17':continue # no target-day leakage into prior checkpoint
            o=source_status(v('finish'))
            y={k:v(k) for k in ('horse','horse_id','sire','dam')}
            y['status']=o
            y['data']={**{k:I.number(v(a)) for k,a in numeric.items()},**{k:v(a) for k,a in string.items()},'weight_lbs':I.weight_lbs(v('weight')),'sp_decimal':I.odds(v('sp'))}
            yield (d,ck(co),rid),y
def compare_group(key,rows):
    if key in seen:fields['NONCONTIGUOUS_OR_DUPLICATED_SOURCE_FIELDS']+=1;return
    seen.add(key);fields['SOURCE_FIELDS_SEEN']+=1
    d,co,rid=key
    target={}
    for y in rows:
        if y['status'][0]=='NR':continue
        n=name(y['horse'])
        if n in target:
            fields['DUPLICATE_SOURCE_RUNNER_FIELD']+=1;return
        target[n]=y
    if not target:return
    options=day(d).get(co,[])
    exact=[r for r in options if not r['duplicate_name'] and set(r['runs'])==set(target)]
    raw=[r for r in options if str(refs.get(r['id'],{}).get('source_race_id',''))==rid]
    if len(exact)!=1 or (raw and (len(raw)!=1 or raw[0]['id']!=exact[0]['id'])):
        fields['NO_UNIQUE_EXACT_FIELD']+=1
        if any(r['id'] in manual_ids for r in options):fields['MANUAL_DATE_COURSE_REVIEW']+=1
        return
    r=exact[0];s=r['source'];bysource[s]['matched_roster']+=1;matched.add(r['id'])
    if r['id'] in manual_ids:covered_manual.add(r['id'])
    if any(not identity(x,target[n]) for n,x in r['runs'].items()):
        bysource[s]['held_identity']+=1;return
    if any(status(x['finish_pos'],x['outcome'])!=target[n]['status'] for n,x in r['runs'].items()):
        bysource[s]['held_outcome']+=1;return
    if any(present(x['sp_decimal']) and present(target[n]['data']['sp_decimal']) and not same(x['sp_decimal'],target[n]['data']['sp_decimal']) for n,x in r['runs'].items()):
        bysource[s]['held_sp']+=1;return
    bysource[s]['exact_identity_outcome_sp_field']+=1
    for n,x in r['runs'].items():
        y=target[n];bysource[s]['exact_runner']+=1
        for col,val in y['data'].items():
            stats=compare[s+'|'+col]
            if not present(val):
                if present(x[col]):stats['canonical_only']+=1
                continue
            if not present(x[col]):stats['kaggle_adds_value']+=1
            elif same(x[col],val):stats['same']+=1
            else:stats['kaggle_differs_review']+=1
for fn,opener in I.source_iter(src):
    for key,rs in itertools.groupby(source_rows(fn,opener),key=lambda a:a[0]):
        compare_group(key,[y for _,y in rs])
    print('SOURCE_FILE_SCAN',json.dumps(files[-1] if files else {'path':fn}),flush=True)
assert files and any(f['recognized'] and f['rows']>0 for f in files),'no supported Kaggle race CSV found'
assert before==(sha(db),sha(ref)), 'canonical checkpoint modified'
report={'status':'READ_ONLY_AUDIT_NOT_PROMOTED','version':143,'cutoff':'2026-12-17','source_files':files,'canonical_db_sha256':before[0],'canonical_ref_sha256':before[1],'canonical_race_sources':base,'canonical_runner_sources':rows_by_source,'manual_source_races':len(manual_ids),'manual_source_races_exact_roster_matched':len(covered_manual),'manual_source_races_without_exact_roster_match':len(manual_ids-covered_manual),'unique_canonical_races_matched':len(matched),'source_fields':dict(fields),'by_canonical_source':dict(bysource),'field_comparisons':dict(compare),'caveats':['No writes; divergent outcomes/SP/identity held. Exact match requires complete active roster and corroborated identity. Unmatched/partial/duplicate fields require separate reconciliation. Race source labels cannot prove runner-level manual provenance. Source rows after checkpoint cutoff are not compared.']}
output.parent.mkdir(parents=True,exist_ok=True)
output.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
print('V143_AUDIT_SUMMARY',json.dumps({k:v for k,v in report.items() if k not in ('source_files','field_comparisons')}),flush=True)
