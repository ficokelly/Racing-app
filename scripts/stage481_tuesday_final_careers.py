"""Stage481: two remaining career confirmations,
and private provisional 14-day rates. No production writes or model changes."""
import collections as C, csv, datetime as D, json, sqlite3, time
from pathlib import Path as P
from scripts import stage248_form_hpr as R,stage248_incremental_results as J,stage249_results_fallback as Alt
T=R.T; T.VIEWS=("shared",)
IN=P("stage481-input");OUT=P("stage481-output");db=R.DB/"shared/candidate.sqlite";ref=R.DB/"shared/candidate-reference.csv"
prior=T.read(IN/"summary.json");assert prior["target"]==R.TARGET=="2026-12-29" and prior["remaining_gaps"]==1
m=T.read(R.DB/"manifest.json");assert T.sha(db)==m["views"]["shared"]["database_sha256"] and T.sha(ref)==m["views"]["shared"]["reference_sha256"]
active=T.read(R.OUT/"historical-declaration-snapshot.json")["runners"];cards={str(h["horse_id"]):h for h in active}
reviews=T.read(R.OUT/"shared-form-review.json");byid={str(x["horse_id"]):x for x in reviews}
monthly=T.read(R.OUT/"shared-monthly-source-audit.json");month={str(x["horse_id"]):x for x in monthly}
proofs=T.read(IN/"external-horse-receipts.json");proof={str(x["horse_id"]):x for x in proofs};work=T.read(IN/"gap-worklist.json")
formids={str(x["horse_id"]) for x in work["form"]};assert len(formids)==1 and set(cards)==set(byid)==set(month)==set(proof)
refs=T.refmap(ref); scope_receipts=T.read(R.OUT/"stage480-scope-evidence.json",[]);repairs=[];conflicts=[]
def card(name):
 hits=[hid for hid,h in cards.items() if J.horse(h["horse"])==J.horse(name)]
 return hits[0] if len(hits)==1 else None
def parents(h,sire,dam):
 return all(T.E.parent(h.get(k))==T.E.parent(v) for k,v in (("sire",sire),("dam",dam)))
def close(hid,status,method,evidence,day=None):
 x=byid[hid];x["status"]=status
 proof[hid].update(status=status,independent_verified=True,method=method,evidence=evidence)
 if day:proof[hid]["last_run_checked"]=day
 proof[hid].pop("reason",None);formids.discard(hid)
# All 27 independently published career outcomes, date and course.
expected=[
("2026-11-22","Cork",4),("2026-10-18","Limerick",6),("2026-08-22","Killarney",8),("2026-07-31","Galway",11),("2026-06-08","Roscommon",1),("2026-05-09","Killarney",6),("2026-04-06","Fairyhouse",6),("2026-02-08","Navan","PU"),("2025-11-23","Cork",6),("2025-10-25","Galway",5),("2025-05-03","Uttoxeter",6),("2025-04-01","Kempton",3),("2025-01-19","Windsor",7),("2024-12-26","Kempton",4),("2024-11-29","Newbury",1),("2024-03-22","Newbury",3),("2024-03-01","Newbury",4),("2024-02-03","Sandown",2),("2024-01-13","Kempton",15),("2023-12-15","Cheltenham",3),("2023-11-20","Plumpton","PU"),("2023-11-04","Ascot","UR"),("2023-03-22","Warwick",1),("2023-03-07","Sandown",2),("2023-01-30","Plumpton",1),("2022-12-29","Doncaster",3),("2022-11-19","Ascot",2)]
def state(p):return J.outcome({"position":p if isinstance(p,int) else None,"status":"ran" if isinstance(p,int) else p})
def sig(d,co,st):return (d,T.venue(co),*st)
def checks(h, name):
 with sqlite3.connect(db) as c:
  rows=c.execute("select r.id,r.race_date,r.course,u.runner_key,u.horse_name,u.horse_source_id,u.sire,u.dam,u.finish_pos,u.outcome from historical_runs u join historical_races r on r.id=u.race_id where u.horse_name_norm=?",(T.I.normname(name),)).fetchall()
 matches=[]
 for rid,d,co,key,n,horseid,sire,dam,p,st in rows:
  if T.eligible_ref(refs.get(rid)) and T.E.exact(h,{"horse":n,"horse_id":horseid,"sire":sire,"dam":dam}) and J.outcome(dict(position=p,status=st))[0] not in ("NR","UNKNOWN"):matches.append((rid,d,co,key,n,horseid,sire,dam,p,st))
 return matches
hid=card("Hermino");h=cards[hid];alias={**h,"horse":"Hermino Aa"}
if hid in formids and parents(h,"Sinndar","Acqua Luna"):
 rows=checks(alias,"Hermino Aa");exp={sig(d,co,state(p)) for d,co,p in expected};actual={sig(d,co,J.outcome(dict(position=p,status=st))) for rid,d,co,key,n,horseid,sire,dam,p,st in rows}
 ix=T.read(R.DB/"stage480-hermino-source-index.json");a=T.read(IN/"hermino-monthly-check.json")
 src=[f for items in ix["events"][hid].values() for f in items.values()]
 source_sigs={sig(f["date"],f["course"],f["outcome"]) for f in src}
 # Source reported one unconfirmed name/scope row, independently known
 # 27 complete actual starts including exclusion of documented non-runner.
 # No unidentified source row is imported or classified as an actual start.
 valid=len(rows)==len(exp)==len(src)==27 and actual==source_sigs==exp and a["source_starts"]==a["matched_starts"]==27 and not any(a[k] for k in ("missing_starts","conflicts","richer_source_fields")) and a["unresolved_identity_or_scope_rows"]==1
 print("STAGE481_ALIAS_CHECK",len(rows),len(src),len(exp),sorted(actual-exp),sorted(exp-actual),valid,flush=True)
 if valid:
  with sqlite3.connect(db) as c:
   collisions=[z for rid,*_ in rows for z in c.execute("select runner_key from historical_runs where race_id=? and (horse_name_norm=? or horse_source_id=?) and horse_name_norm<>?",(rid,T.I.normname(h["horse"]),hid,T.I.normname("Hermino Aa")))]
   if not collisions:
    for rid,d,co,key,n,horseid,*_ in rows:
     c.execute("update historical_runs set horse_name=?,horse_name_norm=?,horse_source_id=? where race_id=? and runner_key=? and horse_name=?",(h["horse"],T.I.normname(h["horse"]),hid,rid,key,n))
  if not collisions:
   a["horse"]=h["horse"];a["scope_review_note"]="All 27 eligible source starts exactly match all 27 independently published Rules starts; remaining uncertain source row not imported as a start."
   month[hid].update(a);byid[hid].update(eligible_starts=27,starts=27,exact_pedigree_starts=27,eligible_latest="2026-11-22",latest="2026-11-22",last_run_matched=True,known_no_history=False,monthly_missing_starts=0,monthly_conflicts=0)
   proof[hid].update(external_master_starts=27,master_starts_matched=27)
   close(hid,"VERIFIED_RULES_HISTORY","EXACT_EXTERNAL_FULL_CAREER_AND_PINNED_SOURCE",{"sources":["https://racetrends.co.uk/horses/227630","https://www.irishracing.com/royal-ascot/horse/Hermino-Aa-FR/640197","https://www.proformracing.com/horse/176098/hermino-aa"],"external_name":"Hermino Aa","starts":expected,"original_rows":rows,"documented_non_runner":"2025-03-19 Haydock","uncertain_source_rows_excluded":1},"2026-11-22")
hid=card("Vivere A Colori");h=cards[hid]
if not proof[hid]["independent_verified"] and parents(h,"Caravaggio","Perazzi"):
 rows=checks(h,h["horse"]);exp={sig("2026-09-18","Dundalk",state(5)),sig("2026-09-02","Navan",state(16))};actual={sig(d,co,J.outcome(dict(position=p,status=st))) for rid,d,co,key,n,horseid,sire,dam,p,st in rows}
 a=month[hid];print("STAGE481_VIVERE_CHECK",actual,exp,flush=True)
 if len(rows)==len(exp)==2 and exp==actual and a["source_starts"]==a["matched_starts"]==2 and not any(a[k] for k in ("missing_starts","conflicts","richer_source_fields")):
  close(hid,"VERIFIED_RULES_HISTORY","EXACT_EXTERNAL_FULL_CAREER_AND_PEDIGREE",{"source":"https://www.irishracing.com/horse//Vivere-A-Colori-USA/880757","actual_starts":[["2026-09-18","Dundalk",5],["2026-09-02","Navan",16]],"documented_non_runners":["2026-10-16","2026-12-18"]},"2026-09-18")
# Rates were rebuilt in Stage480; retain the complete 410-field census.
# Do not invent a missing Leopardstown ninth place or claim full result order.
with sqlite3.connect(db) as c:
 assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
 last,n=c.execute("select max(race_date),count(*) from historical_races").fetchone()
held=T.read(J.OUT/"state.json").get("pending",[])
unconfirmed={hid for hid,x in proof.items() if not x["independent_verified"]}
coverage=round(100*(len(cards)-len(formids))/len(cards),2)
report={**prior,"coverage":coverage,"historical_form_coverage":coverage,"final_form_coverage":coverage,"remaining_gaps":len(formids),"external_unconfirmed":len(unconfirmed),"external_verified":len(cards)-len(unconfirmed),"status_counts":dict(C.Counter(x["status"] for x in reviews)),"historical_through":last,"historical_races":n,"score_ready":False,"production_changed":False}
T.dump(OUT/"summary.json",report);T.dump(OUT/"scope-evidence.json",scope_receipts)
T.dump(OUT/"external-horse-receipts.json",proofs);T.dump(OUT/"gap-worklist.json",{"form":[byid[h] for h in sorted(formids)],"monthly":[a for a in monthly if a["missing_starts"] or a["conflicts"] or a["richer_source_fields"]],"external":[proof[h] for h in sorted(unconfirmed)],"current_day_held":held})
T.dump(R.OUT/"shared-form-review.json",reviews);T.dump(R.OUT/"shared-monthly-source-audit.json",monthly);T.dump(R.OUT/"external-horse-receipts.json",proofs)
m.update(score_ready=False,production_changed=False,views={"shared":{"through":last,"races":n,"database_sha256":T.sha(db),"reference_sha256":T.sha(ref)}});T.dump(R.DB/"manifest.json",m)
print("STAGE481_SUMMARY",json.dumps(report),flush=True)
