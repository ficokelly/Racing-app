"""Stage479: narrow remaining career exceptions, independent alternate result proof,
and preservation of private history. No production writes or model changes."""
import collections as C, csv, datetime as D, json, sqlite3, time
from pathlib import Path as P
from scripts import stage248_form_hpr as R,stage248_incremental_results as J,stage249_results_fallback as Alt
T=R.T; T.VIEWS=("shared",)
IN=P("stage479-input");OUT=P("stage479-output");db=R.DB/"shared/candidate.sqlite";ref=R.DB/"shared/candidate-reference.csv"
prior=T.read(IN/"summary.json");assert prior["target"]==R.TARGET=="2026-12-29" and prior["remaining_gaps"]==17
m=T.read(R.DB/"manifest.json");assert T.sha(db)==m["views"]["shared"]["database_sha256"] and T.sha(ref)==m["views"]["shared"]["reference_sha256"]
active=T.read(R.OUT/"historical-declaration-snapshot.json")["runners"];cards={str(h["horse_id"]):h for h in active}
reviews=T.read(R.OUT/"shared-form-review.json");byid={str(x["horse_id"]):x for x in reviews}
monthly=T.read(R.OUT/"shared-monthly-source-audit.json");month={str(x["horse_id"]):x for x in monthly}
proofs=T.read(IN/"external-horse-receipts.json");proof={str(x["horse_id"]):x for x in proofs};work=T.read(IN/"gap-worklist.json")
formids={str(x["horse_id"]) for x in work["form"]};assert len(formids)==17 and set(cards)==set(byid)==set(month)==set(proof)
refs=T.refmap(ref); scope_receipts=T.read(R.OUT/"stage478-scope-evidence.json",[]);repairs=[];conflicts=[]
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
def clean_month(hid):
 return not any(month[hid][k] for k in ("missing_starts","conflicts","richer_source_fields"))
def scope(name,sire,dam,day,status,starts,urls):
 hid=card(name)
 if not hid or hid not in formids:return False
 h=cards[hid];x=byid[hid]
 if not parents(h,sire,dam) or x.get("expected")!=day or x.get("eligible_starts")!=starts or not clean_month(hid):return False
 if status=="VERIFIED_DEBUTANT" and (x["status"]!="POSSIBLE_DEBUT" or month[hid]["source_starts"]):return False
 rec=dict(horse=h["horse"],horse_id=hid,sire=sire,dam=dam,date=day,classification=status,prior_date=x.get("eligible_latest"),rules_starts=starts,earlier_rules_reviewed=True,sources=urls)
 scope_receipts.append(rec);x["scope_sources"]=urls
 close(hid,status,"EXACT_EXTERNAL_SCOPE_REVIEW",rec,day);return True
scope("Win Or Lose","Lope Y Fernandez","Silhuette",None,"VERIFIED_DEBUTANT",0,["https://www.racetrends.co.uk/racecards/wolverhampton-aw/2026-12-29/aw-trials-day-at-newcastle-13th-february-novice-stakes-730353","https://www.racingpost.com/results/1353/newcastle-aw/2026-11-19/931780/"])
scope("Max The Lad","Maxios","Emily Moon",None,"VERIFIED_DEBUTANT",0,["https://www.irishracing.com/horse//Max-The-Lad-IRE/895782","https://www.racingandsports.co.uk/thoroughbred/horse/max-the-lad/2489223","https://nedsform.com.au/form/cmFjZToyMjE5MzA3"])
scope("Montyvango","Ocovango","Become Legend",None,"VERIFIED_DEBUTANT",0,["https://www.proformracing.com/dam/become-legend","https://www.racingandsports.co.uk/thoroughbred/horse/montyvango/2489221"])
scope("Clough Clouds","Cloudings","Crystal Fire","2026-11-14","POINT_TO_POINT_EXCLUDED",0,["https://www.irishracing.com/horse//Clough-Clouds-IRE/792206","https://outbound.p2p.ie/horses.php?horse_id=68170"])
scope("Liscolman","Alkaadhem","Daisy Spring","2026-12-05","POINT_TO_POINT_EXCLUDED",0,["https://outbound.p2p.ie/entries.php?fixture_id=5418&race_id=30123","https://outbound.p2p.ie/horses.php?horse_id=71238"])
scope("Our Story","Shantaram","Forest Heiress","2026-12-05","POINT_TO_POINT_EXCLUDED",3,["https://outbound.p2p.ie/horses.php?horse_id=64909"])
scope("Seventy Eight Team","Mahler","Lady Hillingdon","2026-12-05","POINT_TO_POINT_EXCLUDED",16,["https://www.irishracing.com/horse/Seventy-Eight-Team-IRE/637803","https://www.irishracing.com/raceresults/Sat-5th-Dec-2026/Boulta-P/1430"])
scope("Bathysseur","Bathyrhon","Muhtatene","2026-06-28","FRENCH_FORM_EXCLUDED",0,["https://www.irishracing.com/horse//Bathysseur-FR/874583"])
scope("Where's Willy","Black Sam Bellamy","My Lady West","2026-02-21","POINT_TO_POINT_EXCLUDED",1,["https://nedsform.com.au/form/cmFjZToyMjE5Mjc4","https://racetrends.co.uk/horses/326374"])
# Explicit published field positions, no inference from a race title. Change
# reference classification for the exact licensed chase/hurdle only.
def states(spec):
 return T.states([dict(horse=n,position=p if isinstance(p,int) else None,status="ran" if isinstance(p,int) else p) for n,p in spec])
def fix_ref(name,rid,day,course,source,title,spec,urls,new_start):
 hid=card(name)
 if hid not in formids:return False
 h=cards[hid];x=byid[hid];a=month[hid]
 exp=states(spec)
 with sqlite3.connect(db) as c:
  f=T.get_full(c,rid)
  if not f:return False
  race,rows=f; arows=[u for u in rows if T.V.st(u)[0]!="NR"]
  if race[1]!=day or T.venue(race[2])!=T.venue(course) or len(arows)!=len(exp) or {T.V.n(u[3]):T.V.st(u) for u in arows}!=exp:return False
  if sum(T.E.exact(h,T.V.aid(u)) and not T.V.conflict(h,T.V.aid(u)) for u in arows)!=1:return False
  old=refs.get(rid,{})
  entry={**old,"stage2_race_id":rid,"date":day,"course":race[2],"race_type":race[3],"race_name":title,"region_scope":"GB" if course=="Aintree" else "IRELAND","source_race_id":source}
  if not T.eligible_ref(entry) or T.eligible_ref(old):return False
  if not T.valid_field((race,arows,title,source)):return False
  if a["conflicts"] or a["richer_source_fields"]:return False
  if a["missing_starts"] and not (len(a["missing_starts"])==1 and a["missing_starts"][0]["source_race_id"]==source):return False
  # Prove exact source-ID same field before changing the private reference.
  refs[rid]=entry;repairs.append({"horse":name,"race_id":rid,"old_reference":old,"new_reference":entry,"sources":urls})
  x["eligible_starts"]+=1;x["starts"]=x["eligible_starts"];x["exact_pedigree_starts"]+=1
  if new_start:x.update(eligible_latest=day,latest=day,last_run_matched=True)
  if a["missing_starts"]:
   a["missing_starts"]=[];a["matched_starts"]+=1;x["monthly_missing_starts"]=0
  if new_start:close(hid,"VERIFIED_RULES_HISTORY","EXACT_EXTERNAL_FULL_FIELD_OUTCOME",{"sources":urls,"source_race_id":source},day)
  return True
fix_ref("Mange Tout","STAGE65L|2026-11-07|aintree|1345","2026-11-07","Aintree","947482","William Hill Molyneux Hurdle (Grade 2)",[("Alexei",1),("Mange Tout",2),("Lucky Place",3),("Melon",4)],["https://www.racingpost.com/results/32/aintree/2026-11-07/930514/","https://www.sportinglife.com/racing/results/2026-11-07/aintree/947482/william-hill-molyneux-hurdle-grade-2-formerly-registered-as-the-elite-hurdle-gbb-race"],True)
fix_ref("Bower House Boy","kaggle-deltaromeo-ukie:2026-11-10:fairyhouse_ire:947997","2026-11-10","Fairyhouse","947997","INHSC Hunters Chase",[("Hearts And Spades",1),("Everest The Brave",2),("Big Interest",3),("Bartlemy Boy",4),("My Life Be Like",5),("Bower House Boy",6),("Grageen",7),("Cold Old Fire",8),("Gale Force Jet","PU")],["https://www.racingpost.com/results/182/fairyhouse/2026-11-10/933079/","https://www.racingtv.com/results/2026-11-10/fairyhouse/1500"],True)
if fix_ref("Yewtree Hill","kaggle-deltaromeo-ukie:2025-11-21:fairyhouse:908460","2025-11-21","Fairyhouse","908460","INHSC Hunters Chase",[("Con's Roc",1),("West Of Carrig",2),("Fountain House",3),("Yewtree Hill",4),("Bold Fury",5),("Kings Jet",6),("Grange Soldier","PU"),("Big Interest","PU"),("Made U Look","PU")],["https://www.racingpost.com/results/182/fairyhouse/2025-11-21/908460/","https://p2p.ie/results.php?fixture_id=5365&race_id=29483"],False):
 scope("Yewtree Hill","Kalanisi","Yewtree Girl","2026-11-22","POINT_TO_POINT_EXCLUDED",7,["https://outbound.p2p.ie/entries.php?fixture_id=5418&race_id=30123","https://www.irishracing.com/punchestown/horse/Yewtree-Hill-IRE/623368"])
if repairs:
 with ref.open(encoding="utf-8-sig",newline="") as f:fields=csv.DictReader(f).fieldnames
 temp=ref.with_suffix(".tmp")
 with temp.open("w",encoding="utf8",newline="") as f:
  wr=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore");wr.writeheader();wr.writerows(refs.values())
 temp.replace(ref)
# Official Galway amended result. Only accept an exact full amended DB
# field and matching original pinned-source fact, not an unexplained conflict.
idx=T.read(R.DB/"stage248-monthly-source-index.json")
names=["Lanzhou","Dontcavein","Dearg Mor","Bigbraveboy","Leni's Law","Leave In Secret","Along The Way","Piccolo Player","Springboard","Mount Frisco","Clonbury Bridge"]
amended=states([(n,i+1) for i,n in enumerate(names)]+[("Prince Palace","DSQ"),("Harty Cup","PU")])
original=states([(n,i+2) for i,n in enumerate(names)]+[("Prince Palace",1),("Harty Cup","PU")])
urls=["https://www.irishracing.com/glorious-goodwood/raceresults/Sun-25th-Oct-2026/Galway/1342","https://www.racingpost.com/results/183/galway/2026-10-25/931489/","https://www.sportinglife.com/racing/results/2026-10-25/galway/945370/brasserie-on-the-corner-handicap-chase"]
with sqlite3.connect(db) as c:
 fields=[]
 for rid,co in c.execute("select id,course from historical_races where race_date='2026-10-25'"):
  if T.venue(co)!=T.venue("Galway") or not T.eligible_ref(refs.get(rid)):continue
  race,rows=T.get_full(c,rid); rows=[u for u in rows if T.V.st(u)[0]!="NR"]
  field={T.V.n(u[3]):T.V.st(u) for u in rows}
  if len(rows)==len(amended) and field==amended:fields.append((rid,rows))
 if len(fields)==1:
  rid,rows=fields[0]
  for name in ("Clonbury Bridge","Leni's Law","Springboard"):
   hid=card(name);h=cards[hid];a=month[hid];x=byid[hid];key=T.V.n(name)
   if hid not in formids or x["status"]!="MONTHLY_CAREER_CONFLICT" or len(a["conflicts"])!=1 or a["conflicts"][0]["source_race_id"]!="945370":continue
   if sum(T.E.exact(h,T.V.aid(u)) and not T.V.conflict(h,T.V.aid(u)) for u in rows)!=1:continue
   fact=[f for slot,items in idx["events"].get(hid,{}).items() for f in items.values() if f["date"]=="2026-10-25" and str(f["slot"][2])=="945370"]
   if len(fact)!=1 or tuple(fact[0]["outcome"])!=original[key]:continue
   ev={"date":"2026-10-25","course":"Galway","source_race_id":"945370","race_id":rid,"original_outcome":original[key],"official_outcome":amended[key],"sources":urls}
   a["conflicts"]=[];a["matched_starts"]+=1;a.setdefault("verified_official_amendments",[]).append(ev);x.update(status="VERIFIED_RULES_HISTORY",monthly_conflicts=0);formids.remove(hid)
   proof[hid].update(status=x["status"],master_starts_matched=a["matched_starts"])
   conflicts.append({"horse":name,**ev})
# Historical alias proof, without inventing or overwriting career rows. Only
# clear if all 27 exact pedigree Rules starts are already in the sealed DB and
# the pinned source comparison for the independently reported alias completes.
hid=card("Hermino")
if hid in formids and parents(cards[hid],"Sinndar","Acqua Luna"):
 h=cards[hid];alias={**h,"horse":"Hermino Aa"};matches=[]
 with sqlite3.connect(db) as c:
  for rid,n,horseid,sire,dam,p,st in c.execute("select u.race_id,u.horse_name,u.horse_source_id,u.sire,u.dam,u.finish_pos,u.outcome from historical_runs u where u.horse_name_norm=?",(T.I.normname("Hermino Aa"),)):
   if T.eligible_ref(refs.get(rid)) and T.E.exact(alias,{"horse":n,"horse_id":horseid,"sire":sire,"dam":dam}) and J.outcome({"position":p,"status":st})[0] not in ("NR","UNKNOWN"):matches.append((rid,n,horseid,sire,dam,p,st))
  latest=[a for a in matches if refs[a[0]]["date"]=="2026-11-22" and T.venue(refs[a[0]]["course"])==T.venue("Cork") and a[5]==4]
 if len(matches)==27 and len({a[0] for a in matches})==27 and len(latest)==1:
  T.dump(OUT/"hermino-alias-review.json",{"horse_id":hid,"external_name":"Hermino Aa","exact_pedigree_starts":27,"latest":"2026-11-22","source":"https://www.irishracing.com/royal-ascot/horse/Hermino-Aa-FR/640197","status":"EXACT_ALIAS_FOUND_PENDING_PINNED_SOURCE_COMPARISON"})
# Alternate public source, one request per unresolved date. Full unique daily
# field signature establishes independent result; no repeated PuntersEdge calls.
unconfirmed={h for h,p in proof.items() if not p["independent_verified"]}
requests=C.defaultdict(list);errors=[];checked=[]
with sqlite3.connect(db) as c:
 for hid in sorted(unconfirmed):
  item=proof[hid];h=cards[hid];x=byid[hid];day=x.get("eligible_latest") or item.get("last_run_checked")
  if x["status"]!="VERIFIED_RULES_HISTORY" or not day:continue
  for rid,n,horseid,sire,dam in c.execute("select r.id,u.horse_name,u.horse_source_id,u.sire,u.dam from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and (u.horse_source_id=? or u.horse_name_norm=?)",(day,h["horse_id"],T.I.normname(h["horse"]))):
   identity=dict(horse=n,horse_id=horseid,sire=sire,dam=dam)
   if not T.eligible_ref(refs.get(rid)) or not T.E.exact(h,identity) or T.V.conflict(h,identity):continue
   race,rows=T.get_full(c,rid);field=tuple(sorted((J.horse(u[3]),*T.V.st(u)) for u in rows if T.V.st(u)[0]!="NR"))
   # T.V.st and J.outcome share canonical state semantics.
   if len({a[0] for a in field})!=len(field) or not T.rank_complete({n:(s,p) for n,s,p in field}):continue
   requests[day].append((hid,rid,field))
 for day,items in sorted(requests.items(),reverse=True):
  errs=[];tables=Alt.day_tables(J,day,errs);checked.append(day);errors.extend({"date":day,"error":e} for e in errs)
  if any(e.endswith(("_401","_403","_406","_429")) for e in errs):break
  index=C.Counter(tuple(J.signature({"runners":r})) for r in tables)
  matches=C.defaultdict(list)
  for hid,rid,field in items:
   if index[field]==1:matches[hid].append(rid)
  for hid,rids in matches.items():
   if len(set(rids))!=1:continue
   item=proof[hid];item.update(independent_verified=True,method="EXACT_EXTERNAL_DATED_FULL_FIELD_OUTCOME",evidence={"source":"https://racingbrief.com/results/"+day,"historical_race_id":rids[0],"full_field_confirmed":True});item.pop("reason",None)
  time.sleep(1.0)
 assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
 last,n=c.execute("select max(race_date),count(*) from historical_races").fetchone()
# Published 14:00 Leopardstown sources agree on the skipped ninth rank.
# Keep the original 43 accepted fields unchanged; no fictitious ninth.
held=T.read(J.OUT/"state.json").get("pending",[])
T.dump(OUT/"current-result-exception.json",{"held":held,"independent_sources":["https://www.irishracing.com/raceresults/Mon-28th-Dec-2026/Leopardstown/1400","https://www.racingpost.com/results/187/leopardstown/2026-12-28/936174/","https://racingbrief.com/results/2026-12-28/leopardstown/2-00"],"reason":"23 starters; published positions skip ninth. Do not invent missing position."})
unconfirmed={hid for hid,x in proof.items() if not x["independent_verified"]}
coverage=round(100*(len(cards)-len(formids))/len(cards),2)
report={**prior,"coverage":coverage,"historical_form_coverage":coverage,"final_form_coverage":coverage,"remaining_gaps":len(formids),"external_unconfirmed":len(unconfirmed),"external_verified":len(cards)-len(unconfirmed),"alternate_provider_dates":len(checked),"alternate_provider_errors":errors,"status_counts":dict(C.Counter(x["status"] for x in reviews)),"historical_through":last,"historical_races":n,"score_ready":False,"production_changed":False}
T.dump(OUT/"summary.json",report);T.dump(OUT/"scope-evidence.json",scope_receipts);T.dump(OUT/"reference-repairs.json",repairs);T.dump(OUT/"amendment-evidence.json",conflicts)
T.dump(OUT/"external-horse-receipts.json",proofs);T.dump(OUT/"gap-worklist.json",{"form":[byid[h] for h in sorted(formids)],"monthly":[a for a in monthly if a["missing_starts"] or a["conflicts"] or a["richer_source_fields"]],"external":[proof[h] for h in sorted(unconfirmed)],"current_day_held":held})
T.dump(R.OUT/"shared-form-review.json",reviews);T.dump(R.OUT/"shared-monthly-source-audit.json",monthly);T.dump(R.OUT/"external-horse-receipts.json",proofs);T.dump(R.OUT/"stage479-scope-evidence.json",scope_receipts)
m.update(score_ready=False,production_changed=False,views={"shared":{"through":last,"races":n,"database_sha256":T.sha(db),"reference_sha256":T.sha(ref)}});T.dump(R.DB/"manifest.json",m)
print("STAGE479_SUMMARY",json.dumps(report),flush=True)
