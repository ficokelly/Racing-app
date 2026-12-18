#!/usr/bin/env python3
"""Stage434: evidence-bounded aliases and precise-SP corrections in the isolated V143 candidate."""
import collections as C
import csv, hashlib, json, math, re, sqlite3, sys, unicodedata
from pathlib import Path
root,out=map(Path,sys.argv[1:3]);out.mkdir(parents=True,exist_ok=True)
db=root/'candidate.sqlite';ref=root/'candidate-reference.csv'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
prior=json.loads((root/'semantic-summary.json').read_text())
assert prior['status']=='V143_SEMANTIC_CANDIDATE_NOT_PROMOTED' and prior['promotion_ready'] is False
assert sha(db)==prior['candidate_db_sha256'] and sha(ref)==prior['unchanged_reference_sha256'] and sha(root/'review-remaining.jsonl')==prior['remaining_review_sha256']
cx=sqlite3.connect(db);cx.row_factory=sqlite3.Row;cx.execute('pragma foreign_keys=ON')
def norm(v):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(v or '').lower()) if not unicodedata.combining(c))
def parts(v,role):
    s=norm(v).strip()
    if role=='jockey':s=re.sub(r'\s*\((?:3|5|7|10)\)\s*$','',s)
    s=s.replace("'",'').replace('\u2019','').replace('-','')
    members=[]
    for p in re.split(r'\s*(?:&|\band\b)\s*',s):
        words=re.findall(r'[a-z0-9]+',p)
        while words and words[0] in ('mr','mrs','ms','miss','dr','sir','lady'):words.pop(0)
        members.append(words)
    if len(members)==2 and len(members[0])==1 and len(members[-1])>=2:
        members[0].append(members[-1][-1])
    return tuple(tuple(m) for m in members)
def key(v,role):return ' & '.join(' '.join(t) for t in parts(v,role))
def token(a,b):return a==b or (len(a)==1 and b.startswith(a)) or (len(b)==1 and a.startswith(b))
def single(a,b):
    if len(a)<2 or len(b)<2 or a[-1]!=b[-1] or not token(a[0],b[0]):return False
    am,bm=a[1:-1],b[1:-1]
    if len(am)==len(bm):return all(token(x,y) for x,y in zip(am,bm))
    # Extra middle initials may be omitted, but not a contradictory spelled-out middle name.
    longer,shorter=(am,bm) if len(am)>len(bm) else (bm,am)
    return not shorter and all(len(x)==1 for x in longer)
def compatible(x,y,role):
    a,b=parts(x,role),parts(y,role)
    if len(a)!=len(b) or len(a)>2:return False
    return all(single(x,y) for x,y in zip(a,b))
external={
    ('jockey',frozenset(('w j lee','billy lee'))):'https://www.irishracing.com/jockey/W-J-Lee/5694',
    ('jockey',frozenset(('r p cleary','rory cleary'))):'https://www.irishracing.com/jockey/Rory-Cleary/5994',
    ('trainer',frozenset(('tony carroll','a w carroll'))):'https://sites.google.com/view/jockeypediatrial/carroll-tony',
}
entries=[json.loads(line) for line in (root/'review-remaining.jsonl').open()]
observed=C.defaultdict(list);left=C.defaultdict(set);right=C.defaultdict(set)
for e in entries:
    if e['reason']!='HELD_PROTECTED_FIELD_CONFLICT':continue
    z=e['detail'];role=z['field']
    if role not in ('trainer','jockey'):continue
    a,b=key(z['canonical'],role),key(z['kaggle'],role)
    if not a or not b:continue
    observed[role,a,b].append(e);left[role,a].add(b);right[role,b].add(a)
cx.executescript('''
create table kaggle_v143_person_alias_registry(role text not null,canonical_key text not null,kaggle_key text not null,observations int not null,distinct_races int not null,first_verified_date text not null,last_verified_date text not null,evidence text not null,primary key(role,canonical_key,kaggle_key));
create table kaggle_v143_person_alias_observations(race_id text not null references historical_races(id),runner_key text not null,role text not null,canonical_name text not null,kaggle_name text not null,source_race_id text not null,evidence text not null,primary key(race_id,runner_key,role));
create table kaggle_v143_sp_precision(race_id text not null references historical_races(id),runner_key text not null,old_sp real not null,kaggle_sp real not null,source_race_id text not null,primary key(race_id,runner_key));
''')
approved={};conditional=[]
for (role,a,b),rows in observed.items():
    pairs={(e['canonical_race_id'],e['date']) for e in rows};races={x[0] for x in pairs};dates={x[1] for x in pairs}
    names=rows[0]['detail'];url=external.get((role,frozenset((a,b))))
    singleton=len(left[role,a])==len(right[role,b])==1
    # Match evidence is established by exact roster, horse pedigree, result and SP gates.
    # Require unique alias direction plus repeated exact-race observations, not a fuzzy
    # name-only join. Registry is date-bounded; do not assume initials identify someone
    # in an unrelated historical era or silently rewrite all historic names.
    lexical=compatible(names['canonical'],names['kaggle'],role)
    if singleton and (url or (lexical and len(races)>=3 and len(dates)>=2)):
        ev=('EXTERNAL_PROFILE:'+url) if url else 'REPEATED_EXACT_RACE_HORSE_RESULT_SP_AND_UNIQUE_COMPATIBLE_NAME'
        approved[role,a,b]=ev
        cx.execute('insert into kaggle_v143_person_alias_registry values(?,?,?,?,?,?,?,?)',(role,a,b,len(rows),len(races),min(dates),max(dates),ev))
    else:
        conditional.append({'role':role,'canonical':names['canonical'],'kaggle':names['kaggle'],'observations':len(rows),'distinct_races':len(races),'distinct_dates':len(dates),'lexically_compatible':lexical,'other_source_variants':sorted(left[role,a]),'other_canonical_variants':sorted(right[role,b])})
resolved=C.Counter();remaining=C.Counter();race_resolved=C.defaultdict(C.Counter);sp_fields=[];sp_cells=0
rp=root/'review-v143-remaining.jsonl';ap=root/'review-alias-and-sp-resolved.jsonl'
with rp.open('w') as dst,ap.open('w') as receipt:
    for e in entries:
        reason=e['reason'];rid=e.get('canonical_race_id');z=e.get('detail') or {}
        if reason=='HELD_PROTECTED_FIELD_CONFLICT' and z['field'] in ('trainer','jockey'):
            role=z['field'];a,b=key(z['canonical'],role),key(z['kaggle'],role)
            ev=approved.get((role,a,b))
            if ev:
                row=cx.execute('select runner_key,"'+role+'" person from historical_runs where race_id=? and horse_name=?',(rid,z['horse'])).fetchall()
                assert len(row)==1 and row[0]['person']==z['canonical']
                cx.execute('insert into kaggle_v143_person_alias_observations values(?,?,?,?,?,?,?)',(rid,row[0]['runner_key'],role,z['canonical'],z['kaggle'],e['source_race_id'],ev))
                resolved[role]+=1;race_resolved[rid][role]+=1
                receipt.write(json.dumps({**e,'resolution':'CORROBORATED_DATE_BOUNDED_PERSON_ALIAS','evidence':ev,'preserved_canonical_name':True})+'\n')
                continue
        if reason=='HELD_SP' and isinstance(z,list) and z:
            def precision(d):
                a,b=float(d['canonical']),float(d['kaggle'])
                return math.isfinite(a) and math.isfinite(b) and a>=1 and b>=1 and abs(a-round(a,2))<1e-8 and abs(a-b)<0.005001 and abs(a-round(b,2))<1e-8
            if all(precision(d) for d in z):
                for d in z:
                    rows=cx.execute('select runner_key,sp_decimal from historical_runs where race_id=? and horse_name=?',(rid,d['horse'])).fetchall()
                    assert len(rows)==1 and abs(rows[0]['sp_decimal']-float(d['canonical']))<1e-8
                    k=rows[0]['runner_key']
                    cx.execute('insert into kaggle_v143_sp_precision values(?,?,?,?,?)',(rid,k,d['canonical'],d['kaggle'],e['source_race_id']))
                    cx.execute('update historical_runs set sp_decimal=? where race_id=? and runner_key=?',(d['kaggle'],rid,k))
                    sp_cells+=1
                sp_fields.append({'date':e['date'],'course':e['course'],'source_race_id':e['source_race_id'],'canonical_race_id':rid})
                receipt.write(json.dumps({**e,'resolution':'EXACT_KAGGLE_SP_PRECISION_EQUIVALENCE','full_field_enrichment_pending':True})+'\n')
                # Keep the field on the targeted source-enrichment queue until full Kaggle data is applied.
                e={**e,'reason':'SP_PRECISION_RESOLVED_FULL_FIELD_ENRICHMENT_PENDING'}
                reason=e['reason']
        remaining[reason]+=1;dst.write(json.dumps(e)+'\n')
for rid,stats in race_resolved.items():
    row=cx.execute('select held_columns from kaggle_v143_reconciliation where race_id=?',(rid,)).fetchone()
    assert row
    h=C.Counter(json.loads(row['held_columns']))
    for k,v in stats.items():
        assert h[k]>=v
        h[k]-=v
    h=+h
    cx.execute('update kaggle_v143_reconciliation set status=?,held_columns=? where race_id=?',('EXACT_SOURCE_FIELD_PROTECTED_CONFLICTS_HELD' if h else 'EXACT_SOURCE_FIELD_RECONCILED',json.dumps(h,sort_keys=True),rid))
cx.commit()
assert cx.execute('pragma quick_check').fetchone()[0]=='ok' and not cx.execute('pragma foreign_key_check').fetchone()
assert {t:cx.execute('select count(*) from '+t).fetchone()[0] for t in ('historical_races','historical_runs')}==prior['canonical_counts_unchanged']
stats=[dict(x) for x in cx.execute('select r.source,k.status,count(*) races,sum(k.changed_cells) cells from historical_races r join kaggle_v143_reconciliation k on r.id=k.race_id group by r.source,k.status')]
manual_exact=sum(x['races'] for x in stats if x['source']!='kaggle-deltaromeo-ukie' and x['status']=='EXACT_SOURCE_FIELD_RECONCILED')
manual_part=sum(x['races'] for x in stats if x['source']!='kaggle-deltaromeo-ukie' and x['status']=='EXACT_SOURCE_FIELD_PROTECTED_CONFLICTS_HELD')
cx.close()
assert sha(ref)==prior['unchanged_reference_sha256']
# Export exact recent source-field keys for targeted subsequent reconciliation, no guessed new races.
recent=[e for e in entries if e['reason'] in ('SOURCE_FIELD_WITHOUT_CANONICAL_MATCH','HELD_NO_UNIQUE_EXACT_ROSTER') and e['date']>='2026-10-01']
recent.sort(key=lambda e:(e['date'],e['course'],e['source_race_id']))
(root/'targeted-source-field-review.json').write_text(json.dumps({'sp_precision_fields':sp_fields,'recent_unmatched':recent},indent=2,sort_keys=True)+'\n')
summary={'status':'V143_ALIAS_CANDIDATE_NOT_PROMOTED','promotion_ready':False,'version':143,'through':prior['through'],'previous_candidate_sha256':prior['candidate_db_sha256'],'candidate_db_sha256':sha(db),'unchanged_reference_sha256':sha(ref),'canonical_counts_unchanged':prior['canonical_counts_unchanged'],'source_alias_pairs_approved':len(approved),'external_profile_pairs_approved':sum(x.startswith('EXTERNAL_PROFILE:') for x in approved.values()),'protected_person_observations_resolved':dict(resolved),'remaining_review_reasons':dict(remaining),'supplemental_fully_reconciled':manual_exact,'supplemental_enriched_with_remaining_protected_holds':manual_part,'supplemental_total':prior['supplemental_total'],'sp_precision_fields_resolved':len(sp_fields),'sp_precision_cells_corrected':sp_cells,'unmatched_recent_source_fields':len(recent),'remaining_alias_candidates':sorted(conditional,key=lambda x:-x['observations'])[:60],'recent_unmatched_sample':[{'date':e['date'],'course':e['course'],'source_race_id':e['source_race_id'],'reason':e['reason'],'detail':e['detail']} for e in recent[:15]],'remaining_review_sha256':sha(rp),'resolved_review_sha256':sha(ap),'targeted_review_sha256':sha(root/'targeted-source-field-review.json'),'notes':['Source aliases are based on corroborated exact race and runner matches; approved aliases are bounded to observed dates, with no global historical rename. Stable canonical labels remain intact pending adapter wiring. SP precision-only fields still need full enrichment. No production changes.']}
(root/'alias-summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
(out/'summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
print('V143_ALIAS_SUMMARY',json.dumps(summary),flush=True)
