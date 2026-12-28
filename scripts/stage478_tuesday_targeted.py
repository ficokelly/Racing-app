"""Resume exact Stage477 gaps only; never publish, alter models or assert unsupported form."""
import collections as C, datetime as D, sqlite3, json, shutil
from pathlib import Path as P
from scripts import stage248_form_hpr as R, stage248_incremental_results as J
T=R.T
T.VIEWS=("shared",)
IN=P("stage478-input"); OUT=P("stage478-output")
db=R.DB/"shared/candidate.sqlite"; ref=R.DB/"shared/candidate-reference.csv"
prior=T.read(IN/"summary.json"); assert prior["target"]==R.TARGET=="2026-12-29"
assert prior["active_horses"]==458 and prior["external_verified"]==204
m=T.read(R.DB/"manifest.json"); assert T.sha(db)==m["views"]["shared"]["database_sha256"] and T.sha(ref)==m["views"]["shared"]["reference_sha256"]
active=T.read(R.OUT/"historical-declaration-snapshot.json")["runners"]
cards={str(h["horse_id"]):h for h in active}
reviews=T.read(R.OUT/"shared-form-review.json"); byid={str(x["horse_id"]):x for x in reviews}
monthly=T.read(R.OUT/"shared-monthly-source-audit.json"); month={str(x["horse_id"]):x for x in monthly}
proofs=T.read(IN/"external-horse-receipts.json"); proof={str(x["horse_id"]):x for x in proofs}
assert set(cards)==set(byid)==set(month)==set(proof)
work=T.read(IN/"gap-worklist.json"); formids={str(x["horse_id"]) for x in work["form"]}
unconfirmed={str(x["horse_id"]) for x in work["external"]}
assert len(formids)==34 and len(unconfirmed)==254
refs=T.refmap(ref)
# Independent card says debut explicitly; the published parents must match
# the saved declaration. Cool Consul has P2P starts but explicit zero Rules.
academy="https://www.racetrends.co.uk/racecards/leopardstown/2026-12-29/irish-stallion-farms-ebf-academy-hurdle-730313"
atr="https://m.attheraces.com/racecard/Leopardstown/29-December-2026/1200"
scope=[]
for name,sire,dam in [
 ("Castlewarden West","Westerner","Newlyn"),("Ceol Agus Craic","Cracksman","Cundinamarca"),
 ("Deeextragear","Dee Ex Bee","Glorieuse D'Ainay"),("Gynto","Sholokhov","Hayabusa"),
 ("Mahon's Party","No Risk At All","Libline"),("Pardi","Pastorius","Sainte Iris"),
 ("Newbawn Lady","Harzand","Labeille"),("Westmoreland Star","Circus Maximus","Albaraaha")]:
 scope.append((name,sire,dam,None,"VERIFIED_DEBUTANT",[academy,atr],0))
scope += [
 ("Cool Consul","Proconsul","One Cool Robin",None,"VERIFIED_DEBUTANT",["https://www.irishracing.com/horse//Cool-Consul-GB/811232"],0),
 ("Cadoudal Saint","Saint Des Saints","Shanon Du Berlais","2026-02-07","POINT_TO_POINT_EXCLUDED",["https://outbound.p2p.ie/horses.php?horse_id=63618"],4),
 ("Comeoutofthefog","Feel Like Dancing","Native Vicky","2026-03-22","POINT_TO_POINT_EXCLUDED",["https://p2p.ie/horses.php?horse_name=COMEOUTOFTHEFOG+%28IRE%29&race_id=29142&year_of_birth=2021"],0),
 ("Fortune Lad","Soldier Of Fortune","Glenda King","2026-12-06","POINT_TO_POINT_EXCLUDED",["https://outbound.p2p.ie/horses.php?horse_name=FORTUNE+LAD+%28IRE%29&race_id=29526&year_of_birth=2020"],1),
 ("Hunt Away","Sans Frontieres","Lohort Castle","2026-11-01","POINT_TO_POINT_EXCLUDED",["https://p2p.ie/horses.php?horse_name=HUNT+AWAY+%28IRE%29&year_of_birth=2020","https://outbound.p2p.ie/results.php?fixture_id=5414&race_id=29684"],3),
 ("Johnny K","Snow Sky","Rathbawn Rose","2026-11-28","POINT_TO_POINT_EXCLUDED",["https://p2p.ie/horses.php?horse_name=JOHNNY+K+%28IRE%29&race_id=29576&year_of_birth=2019","https://www.irishracing.com/horse//Johnny-K-IRE/757045"],0),
 ("Nibbles","Westerner","Milling Road","2026-11-22","POINT_TO_POINT_EXCLUDED",["https://p2p.ie/horses.php?horse_id=66600"],17),
 ("Thetownilovedsowel","Shirocco","Dunahall Queen","2026-12-05","POINT_TO_POINT_EXCLUDED",["https://outbound.p2p.ie/horses.php?horse_id=66166","https://www.thoroughbid.co.uk/auction/Thetownilovedsowel-IRE"],4),
 ("Afondou","Policy Maker","Queen Althea","2026-12-05","POINT_TO_POINT_EXCLUDED",["https://outbound.p2p.ie/horses.php?horse_id=72146"],0),
]
# Do not clear Yewtree Hill or Clough Clouds: published track counts/scope
# differ from the database, and the missing prior Rules start must be checked.
scope_receipts=[]
for name,sire,dam,date,status,urls,starts in scope:
 hits=[hid for hid in formids if T.V.n(cards[hid]["horse"])==T.V.n(name)]
 if len(hits)!=1:continue
 hid=hits[0]; h=cards[hid]; x=byid[hid]; mm=month[hid]
 if not all(T.E.parent(h.get(k))==T.E.parent(v) for k,v in (("sire",sire),("dam",dam))):continue
 if x.get("expected")!=date or x["eligible_starts"]!=starts or any(mm[k] for k in ("missing_starts","conflicts","richer_source_fields")):continue
 if status=="VERIFIED_DEBUTANT" and (x["status"]!="POSSIBLE_DEBUT" or mm["source_starts"]):continue
 if status=="POINT_TO_POINT_EXCLUDED" and x["status"]!="MISSING_FORM":continue
 if status=="POINT_TO_POINT_EXCLUDED" and starts and not x.get("eligible_latest"):continue
 receipt={"horse":h["horse"],"horse_id":hid,"sire":sire,"dam":dam,"date":date,"classification":status,"prior_date":x.get("eligible_latest"),"earlier_rules_reviewed":True,"sources":urls,"rules_starts":starts}
 if name=="Cool Consul":receipt["note"]="First Rules start; five point-to-point starts excluded."
 x.update(status=status,scope_sources=urls)
 proof[hid].update(status=status,independent_verified=True,method="EXACT_EXTERNAL_SCOPE_REVIEW",evidence=receipt)
 proof[hid].pop("reason",None);formids.remove(hid);scope_receipts.append(receipt)
# Repair a missing reference only if exact complete actual runners and outcome
# match the external Aintree result, exact source slot and existing pedigree.
repairs=[]
with sqlite3.connect(db) as c:
 for hid in list(formids):
  h=cards[hid]; x=byid[hid]
  if T.V.n(h["horse"])!="mangetout":continue
  expected={T.V.n(n):p for n,p in [("Alexei",1),("Mange Tout",2),("Lucky Place",3),("Melon",4)]}
  matched=[]
  for rid, in c.execute("select id from historical_races where race_date=? AND lower(course) LIKE ?",("2026-11-07","aintree%")):
   if rid!="STAGE65L|2026-11-07|aintree|1345":continue
   race,rows=T.get_full(c,rid); starters=[u for u in rows if T.V.st(u)[0]!="NR"]
   if {T.V.n(u[3]):T.V.st(u)[1] for u in starters}!=expected or len(starters)!=4:continue
   if sum(T.E.exact(h,T.V.aid(u)) and not T.V.conflict(h,T.V.aid(u)) for u in starters)!=1:continue
   if rid in refs and T.eligible_ref(refs[rid]):continue
   matched.append((rid,race))
  if len(matched)!=1:continue
  rid,race=matched[0]
  if rid in refs:continue
  entry=dict(stage2_race_id=rid,date=race[1],course=race[2],race_type=race[3],race_name="William Hill Molyneux Hurdle (Grade 2)",region_scope="GB",source_race_id="947482")
  if not T.eligible_ref(entry):continue
  if month[hid]["missing_starts"] or month[hid]["conflicts"] or month[hid]["richer_source_fields"]:continue
  fields,ids=T.V.refs(ref);T.V.write_refs(ref,fields,[entry]);refs[rid]=entry
  x.update(status="VERIFIED_RULES_HISTORY",latest=race[1],eligible_latest=race[1],last_run_matched=True,eligible_starts=x["eligible_starts"]+1)
  proof[hid].update(status=x["status"],last_run_checked=race[1],independent_verified=True,method="EXACT_EXTERNAL_FULL_FIELD_OUTCOME",evidence={"source":"https://www.racingpost.com/results/32/aintree/2026-11-07/930514/","source_race_id":"947482"})
  proof[hid].pop("reason",None);formids.remove(hid);repairs.append(entry)
# Only recheck the previously unresolved provider dates, not the full original
# set. Preserve every existing receipt. No blocked endpoint is retried.
dates=sorted({proof[hid]["last_run_checked"] for hid in unconfirmed if not proof[hid]["independent_verified"] and proof[hid].get("last_run_checked") and proof[hid]["last_run_checked"]<R.PREV},reverse=True)
ext=C.defaultdict(list); cache={}; errs=[]; checked=[]
for i in range(0,len(dates),7):
 batch=dates[i:i+7]; results,e=T.fetch_external(set(batch),cache)
 for day,rows in results.items():ext[day].extend(rows)
 checked.extend(batch);errs.extend(e)
 if any(z.get("error") in ("HTTP_401","HTTP_402","HTTP_403","HTTP_406","HTTP_429","NO_CREDENTIAL") for z in e):break
# Previous day's unresolved field gets one normal provider refresh. Retain the
# 43 verified results and never force the inconsistent published 9th position.
state=T.read(J.OUT/"state.json"); old=T.read(J.OUT/"verified-results.json"); oldcp=T.read(J.OUT/"checkpoint.json")
if state.get("pending"):
 try:
  J.run(R.PREV)
  now=T.read(J.OUT/"verified-results.json"); newest=T.read(J.OUT/"state.json")
  orig={(T.venue(r["course"]),r["off_dt"]):J.signature(r) for r in old["results"]}
  seen={(T.venue(r["course"]),r["off_dt"]):J.signature(r) for r in now["results"]}
  if not all(seen.get(k)==v for k,v in orig.items()):raise ValueError("PREVIOUS_VERIFIED_RESULT_CHANGED")
  if len(now["results"])>len(old["results"]):
   pending_dir=P("stage478-intake");pending_dir.mkdir(exist_ok=True)
   shutil.copy2(J.OUT/"checkpoint.json",pending_dir/"checkpoint.json")
   T.dump(pending_dir/"verified-results.json",{**now,"results":[r for r in now["results"] if (T.venue(r["course"]),r["off_dt"]) not in orig]})
   action,profiles,held=R.ingest(pending_dir)
   T.dump(R.DATA/"racing-results"/(R.PREV+".json"),now)
  else:held=[]
  state=newest
 except (ValueError,KeyError,OSError,AssertionError) as e:
  errs.append({"intake":type(e).__name__});held=[{"reason":"INTAKE_REFRESH_HELD"}];T.dump(J.OUT/"checkpoint.json",oldcp);T.dump(J.OUT/"verified-results.json",old);T.dump(J.OUT/"state.json",state)
else:held=[]
current=T.read(J.OUT/"verified-results.json")["results"];ext[R.PREV].extend(current)
for day in dates:
 for r in T.read(R.DATA/"racing-results"/(day+".json"),{}).get("results",[]):
  if J.trusted(r):ext[day].append(r)
# Race identity: exact declaration pedigree/ID in DB, same date and venue,
# unique external exact runner outcome, at least three matching field members,
# no contradictory shared outcomes, and >=80% of smaller field overlaps.
# Full exact field remains preferred. Partial matches are separately labelled.
with sqlite3.connect(db) as c:
 field_cache={}
 for hid in sorted(unconfirmed):
  item=proof[hid]; h=cards[hid]; x=byid[hid]; day=item.get("last_run_checked")
  if item["independent_verified"] or x["status"]!="VERIFIED_RULES_HISTORY" or not day:continue
  candidates=[]
  for rid,n,horseid,sire,dam in c.execute("select r.id,u.horse_name,u.horse_source_id,u.sire,u.dam from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and (u.horse_source_id=? or u.horse_name_norm=?)",(day,h["horse_id"],T.I.normname(h["horse"]))):
   identity={"horse":n,"horse_id":horseid,"sire":sire,"dam":dam}
   if not T.eligible_ref(refs.get(rid)) or not T.E.exact(h,identity) or T.V.conflict(h,identity):continue
   if rid not in field_cache:
    race,rows=T.get_full(c,rid);field_cache[rid]=(T.venue(race[2]),{T.V.n(p[3]):T.V.st(p) for p in rows if T.V.st(p)[0]!="NR"})
   venue,states=field_cache[rid];name=T.V.n(h["horse"])
   if name not in states:continue
   for r in ext.get(day,[]):
    if T.venue(r["course"])!=venue:continue
    actual=T.states(r["runners"]);common=set(states)&set(actual)
    if name not in common or states[name]!=actual[name] or any(states[k]!=actual[k] for k in common):continue
    full=states==actual
    if not full and (len(common)<3 or len(common)/min(len(states),len(actual))<.8):continue
    candidates.append((rid,r,full,len(common)))
  if len({k[0] for k in candidates})==1:
   rid,r,full,agreements=max(candidates,key=lambda k:(k[2],k[3]))
   item.update(independent_verified=True,method="EXACT_EXTERNAL_FULL_FIELD_OUTCOME" if full else "EXACT_EXTERNAL_RUNNER_OUTCOME_CORROBORATED_FIELD",evidence={"source":r.get("external_verification") or r.get("source"),"matched_runners":agreements,"full_field_confirmed":full})
   item.pop("reason",None)
 assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
 last,n=c.execute("select max(race_date),count(*) from historical_races").fetchone()
# Keep all monthly conflicts until full official amendment proof is assembled.
unconfirmed={hid for hid,x in proof.items() if not x["independent_verified"]}
coverage=round(100*(len(cards)-len(formids))/len(cards),2)
complete=state.get("status")=="VERIFIED_DAY_INTAKE" and state.get("verified",0)+len(state.get("abandoned",[]))==state.get("declared") and not held
report={**prior,"coverage":coverage,"historical_form_coverage":coverage,"final_form_coverage":coverage,"remaining_gaps":len(formids),"external_unconfirmed":len(unconfirmed),"external_verified":len(cards)-len(unconfirmed),"targeted_provider_dates":len(checked),"targeted_provider_errors":errs,"scope_repairs":len(scope_receipts),"reference_repairs":len(repairs),"status_counts":dict(C.Counter(x["status"] for x in reviews)),"intake_verified":state.get("verified"),"current_results":state.get("status"),"full_day_census_ready":complete,"historical_through":last,"historical_races":n,"rate_rebuild_complete":False,"score_ready":False,"production_changed":False}
T.dump(OUT/"summary.json",report);T.dump(OUT/"scope-evidence.json",scope_receipts);T.dump(OUT/"reference-repairs.json",repairs)
T.dump(OUT/"external-horse-receipts.json",proofs);T.dump(OUT/"gap-worklist.json",{"form":[byid[h] for h in sorted(formids)],"monthly":work["monthly"],"external":[proof[h] for h in sorted(unconfirmed)],"current_day_held":held})
T.dump(R.OUT/"shared-form-review.json",reviews);T.dump(R.OUT/"external-horse-receipts.json",proofs);T.dump(R.OUT/"stage478-scope-evidence.json",scope_receipts)
m.update(score_ready=False,production_changed=False,views={"shared":{"through":last,"races":n,"database_sha256":T.sha(db),"reference_sha256":T.sha(ref)}});T.dump(R.DB/"manifest.json",m)
print("STAGE478_SUMMARY",json.dumps(report),flush=True)
