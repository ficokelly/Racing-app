#!/usr/bin/env python3
"""Stage433 candidate-only semantic reconciliation and targeted remaining-hold census."""
import collections as C
import csv, hashlib, json, math, re, sqlite3, sys, unicodedata
from pathlib import Path
import stage4_match_all_recurring_races as R

root=Path(sys.argv[1]);out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=True)
db=root/'candidate.sqlite';ref=root/'candidate-reference.csv'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
prior=json.loads((root/'summary.json').read_text())
assert prior['status']=='V143_ISOLATED_CANDIDATE_NOT_PROMOTED' and prior['promotion_ready'] is False
assert sha(db)==prior['candidate_db_sha256'] and sha(ref)==prior['unchanged_reference_sha256'] and sha(root/'review.jsonl')==prior['review_sha256']
cx=sqlite3.connect(db);cx.row_factory=sqlite3.Row;cx.execute('pragma foreign_keys=ON')
def norm(v):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(v or '').lower()) if not unicodedata.combining(c))
def person(v,field):
    s=norm(v).strip()
    if field=='jockey':s=re.sub(r'\s*\((?:3|5|7|10)\)\s*$','',s)
    words=re.findall(r'[a-z0-9]+',s)
    while words and words[0] in ('mr','mrs','ms','miss','dr','sir','lady'):words.pop(0)
    return words
sex={'g':'g','gelding':'g','f':'f','filly':'f','m':'m','mare':'m','c':'c','colt':'c','h':'h','horse':'h','r':'r','rig':'r'}
def semantic(a,b,field):
    if field=='sex':
        x,y=sex.get(norm(a).strip()),sex.get(norm(b).strip())
        return 'SEX_CODE_EQUIVALENCE' if x and x==y else None
    if field=='age':
        try:
            if math.isfinite(float(a)) and float(a)==float(b):return 'AGE_NUMERIC_EQUIVALENCE'
        except (ValueError,TypeError):pass
    if field in ('trainer','jockey'):
        x,y=person(a,field),person(b,field)
        if x and y and x==y:return 'PERSON_TITLE_OR_CLAIM_EQUIVALENCE'
    return None
def initial_compatible(a,b,field):
    if field not in ('trainer','jockey'):return False
    x,y=person(a,field),person(b,field)
    if len(x)<2 or len(y)<2 or x[-1]!=y[-1]:return False
    xg,yg=x[:-1],y[:-1]
    if len(xg)!=len(yg):return False
    return all(u==v or (len(u)==1 and v.startswith(u)) or (len(v)==1 and u.startswith(v)) for u,v in zip(xg,yg))
byreason=C.Counter();protected=C.Counter();fieldpairs=C.defaultdict(C.Counter);resolved=C.Counter();remaining=C.Counter()
res_by_race=C.defaultdict(C.Counter);changed_by_race=C.defaultdict(C.Counter);sample=C.defaultdict(list);initial_candidates=C.defaultdict(C.Counter)
manual=C.Counter();sp_rounding=C.Counter();unmatched_recent=[];held_races=C.defaultdict(set)
remaining_path=root/'review-remaining.jsonl';resolved_path=root/'review-resolved.jsonl'
with (root/'review.jsonl').open() as f, remaining_path.open('w') as dst, resolved_path.open('w') as receipt:
    for line in f:
        e=json.loads(line);reason=e['reason'];byreason[reason]+=1
        manual_source=e.get('original_source') not in (None,'kaggle-deltaromeo-ukie')
        if manual_source:manual[reason]+=1
        rid=e.get('canonical_race_id');detail=e.get('detail') or {}
        if reason=='HELD_PROTECTED_FIELD_CONFLICT':
            field=detail['field'];a=detail['canonical'];b=detail['kaggle'];protected[field]+=1
            if len(sample[field])<10:sample[field].append({'canonical':a,'kaggle':b})
            fieldpairs[field][(str(a),str(b))]+=1
            why=semantic(a,b,field)
            if why:
                # Keep stable trainer/jockey names used in live feature lookup.
                # Standard sex codes can be safely enriched to exact Kaggle representation.
                if field=='sex':
                    old=cx.execute('select runner_key,sex from historical_runs where race_id=? and horse_name=?',(rid,detail['horse'])).fetchall()
                    assert len(old)==1 and str(old[0]['sex'])==str(a),(rid,field)
                    cx.execute('update historical_runs set sex=? where race_id=? and runner_key=?',(b,rid,old[0]['runner_key']))
                    changed_by_race[rid][field]+=1
                resolved[why]+=1;res_by_race[rid][field]+=1
                receipt.write(json.dumps({**e,'resolution':why,'preserved_existing_key':field in ('trainer','jockey')},default=str)+'\n')
                continue
            remaining[field]+=1
            if initial_compatible(a,b,field):initial_candidates[field][(str(a),str(b))]+=1
        if reason=='HELD_SP':
            if isinstance(detail,list) and detail:
                rounding=[abs(float(x['canonical'])-float(x['kaggle']))<0.005001 for x in detail]
                sp_rounding['all_within_half_cent']+=all(rounding)
                sp_rounding['material_difference']+=not all(rounding)
        if reason in ('SOURCE_FIELD_WITHOUT_CANONICAL_MATCH','HELD_NO_UNIQUE_EXACT_ROSTER') and e['date']>='2026-10-01':
            unmatched_recent.append({k:e[k] for k in ('date','course','source_race_id','reason','detail')})
        if rid:held_races[reason].add(rid)
        dst.write(line)
for rid,stats in res_by_race.items():
    row=cx.execute('select * from kaggle_v143_reconciliation where race_id=?',(rid,)).fetchone()
    assert row and row['status']=='EXACT_SOURCE_FIELD_PROTECTED_CONFLICTS_HELD'
    h=C.Counter(json.loads(row['held_columns']));c=C.Counter(json.loads(row['changed_columns']))
    for k,v in stats.items():
        assert h[k]>=v
        h[k]-=v
    h=+h;c.update(changed_by_race[rid])
    cx.execute('update kaggle_v143_reconciliation set status=?,changed_cells=?,changed_columns=?,held_columns=? where race_id=?',('EXACT_SOURCE_FIELD_PROTECTED_CONFLICTS_HELD' if h else 'EXACT_SOURCE_FIELD_RECONCILED',sum(c.values()),json.dumps(c,sort_keys=True),json.dumps(h,sort_keys=True),rid))
cx.commit()
assert cx.execute('pragma quick_check').fetchone()[0]=='ok' and not cx.execute('pragma foreign_key_check').fetchone()
assert {t:cx.execute('select count(*) from '+t).fetchone()[0] for t in ('historical_races','historical_runs')}==prior['canonical_counts_unchanged']
scope=C.Counter();unknown=C.Counter()
for row in cx.execute('select course,count(*) n from historical_races group by course'):
    reg=R.region(row['course']);scope[reg]+=row['n']
    if reg not in ('GB','IRELAND'):unknown[row['course']]+=row['n']
reconciled=[dict(x) for x in cx.execute('select r.source,k.status,count(*) races,sum(k.changed_cells) cells from historical_races r join kaggle_v143_reconciliation k on r.id=k.race_id group by r.source,k.status')]
manual_exact=sum(x['races'] for x in reconciled if x['source']!='kaggle-deltaromeo-ukie' and x['status']=='EXACT_SOURCE_FIELD_RECONCILED')
manual_part=sum(x['races'] for x in reconciled if x['source']!='kaggle-deltaromeo-ukie' and x['status']=='EXACT_SOURCE_FIELD_PROTECTED_CONFLICTS_HELD')
cx.close()
assert sha(ref)==prior['unchanged_reference_sha256']
summary={'status':'V143_SEMANTIC_CANDIDATE_NOT_PROMOTED','promotion_ready':False,'version':143,'through':prior['through'],'previous_candidate_sha256':prior['candidate_db_sha256'],'candidate_db_sha256':sha(db),'unchanged_reference_sha256':sha(ref),'canonical_counts_unchanged':prior['canonical_counts_unchanged'],'source_review_reasons_before':dict(byreason),'manual_source_review_reasons':dict(manual),'protected_fields_before':dict(protected),'safe_equivalences_resolved':dict(resolved),'remaining_protected_fields':dict(remaining),'remaining_hold_race_counts':{k:len(v) for k,v in held_races.items()},'supplemental_fully_reconciled':manual_exact,'supplemental_enriched_with_remaining_protected_holds':manual_part,'supplemental_total':prior['supplemental_source_races'],'sp_difference_classification':dict(sp_rounding),'canonical_races_by_course_scope':dict(scope),'most_common_outside_or_unresolved_courses':unknown.most_common(25),'example_protected_differences':dict(sample),'common_protected_pairs':{k:[{'canonical':a,'kaggle':b,'count':v} for (a,b),v in c.most_common(15)] for k,c in fieldpairs.items()},'initial_compatible_name_pairs':{k:[{'canonical':a,'kaggle':b,'count':v} for (a,b),v in c.most_common(30)] for k,c in initial_candidates.items()},'initial_compatible_name_counts':{k:sum(v.values()) for k,v in initial_candidates.items()},'recent_unmatched_source_candidates':len(unmatched_recent),'recent_unmatched_samples':unmatched_recent[:30],'reconciled_state_by_source':reconciled,'remaining_review_sha256':sha(remaining_path),'resolved_review_sha256':sha(resolved_path),'notes':['No outcome, SP or identity conflicts overwritten. Only unequivocal sex-code, numeric-age, and literal title/claim equivalences resolved; person names retained as stable keys. Initial-compatible name differences and unmatched fields remain review candidates, not verified aliases. Course scope counts are an audit, not removal. No production cutover.']}
(root/'semantic-summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
(out/'summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
print('V143_SEMANTIC_SUMMARY',json.dumps({k:v for k,v in summary.items() if k not in ('reconciled_state_by_source','recent_unmatched_samples')}),flush=True)
