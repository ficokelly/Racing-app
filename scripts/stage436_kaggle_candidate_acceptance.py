#!/usr/bin/env python3
"""Stage436 isolated candidate acceptance: preserve prior facts and audit rate invariance."""
import collections as C
import csv, hashlib, json, sqlite3, sys
from pathlib import Path
import stage4_match_all_recurring_races as R
from scripts import rules_race_scope as Scope
base,root,out=map(Path,sys.argv[1:4]);out.mkdir(parents=True,exist_ok=True)
db=root/'candidate.sqlite';ref=root/'candidate-reference.csv'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
prior=json.loads((root/'sp-correction-summary.json').read_text())
assert prior['status']=='V143_SP_CANDIDATE_NOT_PROMOTED' and prior['promotion_ready'] is False
assert sha(db)==prior['candidate_db_sha256'] and sha(ref)==prior['reference_sha256']
assert sha(base)=='c7a2f3d6b5e636e9cf4cf4a36cb8f9714ed2dcd59d51898847eef52cc3969fd6'
c=sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True);c.execute('attach database ? as baseline',(base.resolve().as_uri()+'?mode=ro',));c.execute('pragma query_only=ON')
def query(q):return c.execute(q).fetchone()[0]
checks={
 'lost_existing_races':query('select count(*) from baseline.historical_races b left join main.historical_races n on b.id=n.id where n.id is null'),
 'changed_race_metadata':query('select count(*) from baseline.historical_races b join main.historical_races n on b.id=n.id where '+' or '.join('b.'+k+' is not n.'+k for k in ('race_date','course','race_type','surface','distance_f','going','race_class','source'))),
 'lost_existing_runners':query('select count(*) from baseline.historical_runs b left join main.historical_runs n on b.race_id=n.race_id and b.runner_key=n.runner_key where n.runner_key is null'),
 'changed_identity_or_outcome':query('select count(*) from baseline.historical_runs b join main.historical_runs n on b.race_id=n.race_id and b.runner_key=n.runner_key where '+' or '.join('b.'+k+' is not n.'+k for k in ('horse_source_id','horse_name','horse_name_norm','finish_pos','outcome'))),
 'changed_existing_nonblank_person_names':query("""select count(*) from baseline.historical_runs b join main.historical_runs n on b.race_id=n.race_id and b.runner_key=n.runner_key where (b.trainer is not null and b.trainer<>'' and b.trainer is not n.trainer) or (b.jockey is not null and b.jockey<>'' and b.jockey is not n.jockey)"""),
 'future_races':query("select count(*) from main.historical_races where race_date>'2026-12-17'"),
}
assert not any(checks.values()),checks
new=list(c.execute('select n.id,n.race_date,n.course,n.race_type from main.historical_races n left join baseline.historical_races b on n.id=b.id where b.id is null'))
newids={x[0] for x in new}
assert len(newids)==40
newrefs={}
with ref.open(encoding='utf-8-sig',newline='') as f:
    for x in csv.DictReader(f):
        if x['stage2_race_id'] in newids:
            assert x['stage2_race_id'] not in newrefs
            newrefs[x['stage2_race_id']]=x
assert newrefs.keys()==newids and all(Scope.classify(rt,newrefs[rid]['race_name'],R.region(co))==Scope.RULES for rid,_,co,rt in new)
def rate_inputs(schema):
    sql=f"""select r.id,r.race_date,r.course,r.race_type,u.runner_key,u.trainer,u.jockey,u.finish_pos,u.outcome
      from {schema}.historical_races r join {schema}.historical_runs u on r.id=u.race_id
      where r.race_date between '2026-12-04' and '2026-12-17'
      order by r.id,u.runner_key"""
    h=hashlib.sha256();n=0
    for row in c.execute(sql):h.update((json.dumps(row,ensure_ascii=False,separators=(',',':'))+'\n').encode());n+=1
    return {'rows':n,'sha256':h.hexdigest()}
rates={'baseline':rate_inputs('baseline'),'candidate':rate_inputs('main')}
invariant=rates['baseline']==rates['candidate']
new_count={d:n for d,n in C.Counter(x[1] for x in new).items()}
remaining=C.Counter()
for line in (root/'review-post-sp-correction.jsonl').open():remaining[json.loads(line)['reason']]+=1
new_runners=query("select count(*) from main.historical_runs n left join baseline.historical_runs b on n.race_id=b.race_id and n.runner_key=b.runner_key where b.runner_key is null")
assert new_runners==331
assert query('pragma main.quick_check')=='ok'
assert not c.execute('pragma main.foreign_key_check').fetchone()
c.close()
wiring={}
for fn in ['.github/workflows/daily-balanced-scoring-v2.yml','scripts/stage248_form_hpr.py','scripts/stage250_career_import.py','scripts/stage250_individual_import.py']:
    p=Path(fn)
    if p.is_file():
        s=p.read_text();wiring[fn]={'candidate_sqlite_mentions':s.count('candidate.sqlite'),'v135_literal_mentions':s.count('135'),'manifest_mentions':s.count('manifest')}
summary={'status':'V143_INTEGRITY_PASSED_SHADOW_SCORING_REQUIRED','promotion_ready':False,'version':143,'through':'2026-12-17','candidate_db_sha256':sha(db),'reference_sha256':sha(ref),'baseline_db_sha256':sha(base),'invariants':checks,'new_races':len(new),'new_runs':new_runners,'new_races_by_date':dict(sorted(new_count.items())),'rate_input_comparison':rates,'rate_inputs_unchanged':invariant,'shadow_frozen_rates_reuse_allowed':invariant,'remaining_review_reasons':dict(remaining),'static_consumer_wiring_audit':wiring,'notes':['No production promotion. New source rows are verified UK/IE Rules source candidates. Historic foreign rows from baseline are untouched; scoring scope and replay require verification. Integrity compares stable existing race/horse identities and result facts; no original race/runner deleted. If recent rate inputs differ, rebuild trainer/jockey features from candidate before any shadow scoring. Alias registry is not yet wired to every adapter.']}
(root/'acceptance-summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
(out/'acceptance-summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
print('V143_ACCEPTANCE_SUMMARY',json.dumps(summary),flush=True)
