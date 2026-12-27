"""One-off 28 December form reconciliation; final declarations replace stale early entries only after exact full-field readback."""
import collections as C
import datetime as D
import json
import pathlib as P
import sqlite3
import sys
from urllib.parse import urlparse
from scripts import stage248_incremental_results as J

DAY="2026-12-27"
TARGET="2026-12-28"

def final_roster():
    cards=J.read(J.DATA/"racecards.json",{})
    published=J.read(J.DATA/"race-results.json",{})
    now=D.datetime.now(J.TZ)
    groups=J.census(DAY,[],[],cards.get("runners",[]))
    result=[r for r in published.get("races",[]) if r.get("date")==DAY and r.get("status")=="final"]
    matched={}
    for rid,g in groups.items():
        matches=[r for r in result if J.course(r.get("course"))==J.course(g[0].get("course")) and J.moment(r.get("off_dt")) and J.moment(r["off_dt"])==J.moment(g[0]["race_time"])]
        if len(matches)!=1:continue
        r=matches[0]
        if {J.horse(h["horse"]) for h in g}!={J.horse(h["horse"]) for h in r["runners"]}:continue
        # The public feed reports non-finishers as ran/null, not their terminal outcome.
        # Use it as a roster and known-position anchor only; the trusted intake must supply outcomes.
        if len({J.horse(h["horse"]) for h in r["runners"]})!=len(r["runners"]):continue
        fs={str(h.get("field_size")) for h in g}
        if fs!={str(sum(J.outcome(h)[0]!="NR" for h in r["runners"]))}:continue
        matched[rid]=r
    return groups,matched,cards.get("collected_at"),published.get("updated_at")

def check():
    groups,matched,stamp,results_stamp=final_roster()
    print("STAGE468_FINAL_CENSUS",json.dumps({"declared":len(groups),"matched":len(matched),"cards_at":stamp,"results_at":results_stamp}),flush=True)
    return len(groups)==41 and len(matched)>=40

def intake():
    groups,published,stamp,results_stamp=final_roster()
    assert len(groups)==41 and len(published)>=40
    earlier=J.read(J.PRIOR/"checkpoint.json",{})
    assert earlier["payload_sha256"]==J.digest(earlier["payload"])
    original=J.census
    removed=[]
    for rid,old in original(DAY,earlier["payload"]["declarations"],[],[]).items():
        if rid not in groups:raise AssertionError(("RACE_ID_DRIFT",rid))
        keep={str(h["horse_id"]):h for h in groups[rid]}
        for h in old:
            if str(h["horse_id"]) not in keep:
                removed.append({"race_id":rid,"horse_id":h["horse_id"],"horse":h["horse"],"state":"EARLY_ENTRY_NOT_IN_FINAL_ROSTER"})
    def exact_census(day,previous,archive,fresh):
        assert day==DAY
        return groups
    J.census=exact_census
    original_reconcile=J.reconcile
    def checked_reconcile(day,gs,old,candidates,now):
        # The independently published full result is a signature anchor; never
        # substitute declared jockeys for actual result people.
        return original_reconcile(day,gs,old,candidates,now)
    J.reconcile=checked_reconcile
    try:J.run(DAY)
    finally:J.census=original;J.reconcile=original_reconcile
    cp=J.read(J.OUT/"checkpoint.json",{})
    state=J.read(J.OUT/"state.json",{})
    doc=J.read(J.OUT/"verified-results.json",{})
    good=[];conflicts=[]
    def compatible(r, anchor, g):
        # Only independently complete, trusted results pass validate().
        # An absent published final is allowed only with an exact external
        # complete field and the known pre-off declared starter count.
        v=r.get("external_verification") or {}
        if r.get("status")!="final" or v.get("full_field_confirmed") is not True or not v.get("source_race_id"):return False
        actual={J.horse(h["horse"]):J.outcome(h) for h in r["runners"]}
        expected={str(h.get("field_size")) for h in g}
        if expected!={str(sum(o[0]!="NR" for o in actual.values()))}:return False
        if anchor is None:return True
        for h in anchor["runners"]:
            n=J.horse(h["horse"]); o=J.outcome(h)
            if o[0]=="NR":
                if n in actual and actual[n][0]!="NR":return False
            elif n not in actual or actual[n][0]=="NR":return False
            elif o[0]!="UNKNOWN" and o!=actual[n]:return False
        return True
    for r in doc.get("results",[]):
        ids=[rid for rid,g in groups.items() if J.validate(r,g,D.datetime.now(J.TZ)) is None]
        if len(ids)!=1 or not compatible(r,published.get(ids[0]),groups[ids[0]]):
            conflicts.append({"course":r.get("course"),"time":r.get("off_dt"),"reason":"PUBLISHED_FINAL_SIGNATURE_MISMATCH"})
        else:good.append(r)
    if conflicts:
        doc["results"]=good;state["verified"]=len(good);state["status"]="PENDING_INCREMENTAL_INTAKE";state.setdefault("metadata_reviews",[]).extend(conflicts)
        J.write(J.OUT/"verified-results.json",doc);J.write(J.OUT/"state.json",state)
    J.write(P.Path("stage468-output/final-roster-receipt.json"),{"result_day":DAY,"declared":len(groups),"external_final_matches":len(published),"cards_at":stamp,"results_at":results_stamp,"removed_early_entries":removed,"signature_conflicts":conflicts,"verified_with_people":state.get("verified")})
    print("STAGE468_INTAKE",json.dumps({"status":state["status"],"verified":state["verified"],"declared":state["declared"],"early_entries_removed":len(removed),"conflicts":len(conflicts)}),flush=True)

def recovery():
    from scripts import stage248_form_hpr as R,stage250_individual_import as IR
    T=R.T; T.VIEWS=("shared",)
    db=R.DB/"shared/candidate.sqlite";ref=R.DB/"shared/candidate-reference.csv"
    m=T.read(R.DB/"manifest.json");assert m["target"]==TARGET and m["source_version"]==143
    assert T.sha(db)==m["views"]["shared"]["database_sha256"] and T.sha(ref)==m["views"]["shared"]["reference_sha256"]
    prior=T.read("stage468-input/summary.json");work=T.read("stage468-input/gap-worklist.json")
    manual=T.read("data/stage468-monday-consolidated-reviewed-evidence.json")
    assert manual["checkpoint_run"]==52143900242 and manual["target"]==TARGET
    active=T.read(R.OUT/"historical-declaration-snapshot.json")["runners"];cards={str(h["horse_id"]):h for h in active}
    reviews=T.read(R.OUT/"shared-form-review.json");byid={str(x["horse_id"]):x for x in reviews}
    workids={str(x["horse_id"]):x for x in work["form"]}
    assert len(cards)==len(byid)==502 and len(workids)==39 and set(cards)==set(byid)
    assert set(workids)=={str(x["horse_id"]) for x in manual["remaining_worklist"]}
    subset=[cards[hid] for hid in workids]
    index=T.read(R.DB/"stage248-monthly-source-index.json")
    assert index["version"]==143 and index["cutoff"]==R.PREV
    # Merge today's independently checked results first; keep any incomplete field held.
    intake=J.OUT;state=T.read(intake/"state.json",{})
    merged,profiles,held=R.ingest(intake)
    cp=T.read(intake/"checkpoint.json")["payload"]
    groups=J.census(DAY,cp["declarations"],[],[])
    verified={}
    for r in T.read(intake/"verified-results.json")["results"]:
        ids=[rid for rid,g in groups.items() if J.validate(r,g,D.datetime.now(J.TZ)) is None]
        if len(ids)==1:verified[ids[0]]=r
    receipt=T.read("stage468-output/final-roster-receipt.json")
    fully_verified=bool(state["status"]=="VERIFIED_DAY_INTAKE" and len(verified)==len(groups)==41 and not held and not receipt["signature_conflicts"])
    # All eight earlier external fields use the pinned V143 source, not a new
    # Kaggle dataset download or a second external audit.
    fields=manual["fields"]
    for e in fields:
        assert T.source_urls(e) and e["verified_by"]=="external_review"
        T.external_field(e)
        for h in e["result"]["runners"]:
            exact=[a for a in subset if T.V.n(a["horse"])==T.V.n(h["horse"])]
            if len(exact)==1:
                a=exact[0]
                if a["horse"]==e["horse"] or T.V.n(a["horse"])==T.V.n(e["horse"]):
                    h.update({k:a[k] for k in ("horse_id","sire","dam")})
    history_actions=[];requests=[]
    fieldwork=[]
    for e in fields:
        card=next(a for a in subset if T.V.n(a["horse"])==T.V.n(e["horse"]))
        fieldwork.append({**byid[str(card["horse_id"])],"expected":e["date"],"status":"MISSING_FORM"})
    # Existing verified field repair first; use retained source for exact complete field recovery.
    for e in fields:
        result=T.external_field(e)
        history_actions.append({"horse":e["horse"],"date":e["date"],"action":T.repair_existing_verified_field(db,ref,result)})
    import kagglehub
    src=R.retained_kaggle_source()
    old_download=kagglehub.dataset_download
    try:
        kagglehub.dataset_download=lambda *a,**k:src
        a,requests=T.recover_fields(subset,{"shared":fieldwork},{},{"scope":[],"fields":fields,"aliases":[]},DAY)
        history_actions+=a
    finally:kagglehub.dataset_download=old_download
    IR.canonicalize_verified_runs(R,subset)
    fresh_monthly=R.monthly_compare(subset,index)["shared"]
    monthly_map={str(x["horse_id"]):x for x in fresh_monthly}
    monthly=T.read(R.OUT/"shared-monthly-source-audit.json")
    monthly=[monthly_map.get(str(x["horse_id"]),x) for x in monthly]
    # Source-reviewed non-domestic records require exact declared pedigree and
    # no eligible domestic history. Additional public sources are allowed only
    # in this pinned evidence document.
    scopes=[]
    domains=("irishracing.com","racingandsports.co.uk","canalturf.com","gbpointing.co.uk","racingpost.com","p2p.ie","sportinglife.com")
    for e in manual["scope_candidates"]:
        hid=str(e["horse_id"]);h=cards[hid]
        assert h["horse"]==e["horse"] and all(T.E.parent(h[k])==T.E.parent(e[k]) for k in ("sire","dam"))
        assert e["verified_by"]=="external_review" and all(urlparse(u).scheme=="https" and any((urlparse(u).hostname or "")==d or (urlparse(u).hostname or "").endswith("."+d) for d in domains) for u in e["sources"])
        scopes.append(e)
    fresh,eligible,others=T.audit(db,ref,subset,[],True,{"scope":scopes})
    fresh={str(x["horse_id"]):x for x in fresh}
    scope_by={str(e["horse_id"]):e for e in scopes}
    old_entries={str(e["horse_id"]) for e in receipt["removed_early_entries"]}
    actions=[];gaps=[]
    refs=T.refmap(ref)
    with sqlite3.connect(db) as c:
        for hid,h in cards.items():
            if hid not in workids:continue
            old=byid[hid];x=fresh[hid];e=scope_by.get(hid)
            matches=[(rid,d) for rid,g in groups.items() for d in g if T.E.exact(h,d) and not T.V.conflict(h,d)]
            named=[d for g in groups.values() for d in g if T.V.n(d["horse"])==T.V.n(h["horse"])]
            conflict=bool(named and not matches) or len(matches)>1
            if conflict:continue
            outcome=None
            if matches:
                rid,d=matches[0]
                if rid not in verified:continue
                rr=[z for z in verified[rid]["runners"] if J.horse(z["horse"])==J.horse(d["horse"])]
                if len(rr)!=1:continue
                outcome=J.outcome(rr[0])
                if outcome[0]=="UNKNOWN":continue
                if outcome[0]!="NR":
                    # Exact current start must be present in the canonical DB.
                    actual=[]
                    for rid2,co in c.execute("select id,course from historical_races where race_date=?",(DAY,)):
                        if T.venue(co)!=T.venue(d["course"]) or not T.eligible_ref(refs.get(rid2)):continue
                        _,hh=T.get_full(c,rid2)
                        actual.extend(u for u in hh if T.E.exact(h,T.V.aid(u)) and not T.V.conflict(h,T.V.aid(u)) and T.V.st(u)==outcome)
                    if len(actual)!=1:continue
                    if x.get("expected") is None or x["status"]=="VERIFIED_RULES_HISTORY":
                        old.update(x,status="VERIFIED_RULES_HISTORY",latest=DAY,eligible_latest=DAY,last_run_matched=True)
                        actions.append({"horse":h["horse"],"state":"VERIFIED_CURRENT_START","outcome":list(outcome)})
                        continue
                    # An earlier unresolved expected start may still be P2P;
                    # retain it as a gap unless reviewed separately.
            elif old["status"] in ("PENDING_SAME_DAY_RESULT","OVERLAP_PRIOR_HISTORY_UNVERIFIED","OVERLAP_IDENTITY_CONFLICT") and not fully_verified:
                continue
            if e and not eligible.get(hid) and fully_verified:
                if e["classification"]=="VERIFIED_DEBUTANT":
                    ok=x["status"]=="POSSIBLE_DEBUT" and not x.get("expected") and x.get("possible_debut")
                else:
                    ok=x["status"]==e["classification"] and x.get("expected")==e["date"]
                if ok:
                    old.update(x,status=e["classification"],scope_sources=e["sources"])
                    actions.append({"horse":h["horse"],"state":old["status"],"today":list(outcome) if outcome else "NOT_IN_FINAL_ROSTER"})
                    continue
            if x["status"]=="VERIFIED_RULES_HISTORY" and (not matches or outcome and outcome[0]=="NR"):
                old.update(x)
                actions.append({"horse":h["horse"],"state":"VERIFIED_RULES_HISTORY","today":list(outcome) if outcome else "NOT_IN_FINAL_ROSTER"})
        assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
        last,n=c.execute("select max(race_date),count(*) from historical_races").fetchone()
    R.monthly_gate({"shared":reviews},{"shared":monthly})
    for hid in workids:
        old=byid[hid]
        if R.gap(old) or old["status"]=="PENDING_SAME_DAY_RESULT":gaps.append({**workids[hid],"status":old["status"]})
    monthly_gaps=[{"horse_id":x["horse_id"],"horse":cards[str(x["horse_id"])]["horse"],"dates":sorted({e["date"] for e in x["missing_starts"]}),"conflicts":len(x["conflicts"]),"feature_gaps":len(x["richer_source_fields"])} for x in monthly if x["missing_starts"] or x["conflicts"] or x["richer_source_fields"]]
    gapids={str(x["horse_id"]) for x in gaps+monthly_gaps}
    report={**prior,"target":TARGET,"status":"CONSOLIDATED_RECONCILIATION","source_run":52143900242,"final_form_coverage":round(100*(len(active)-len(gapids))/len(active),2),"unique_gap_horses":len(gapids),"status_counts":dict(C.Counter(x["status"] for x in reviews)),"historical_through":last,"historical_races":n,"current_results":state["status"],"intake_declared":len(groups),"intake_verified":len(verified),"full_day_census_ready":fully_verified,"rate_validation":"PENDING","production_changed":False,"score_ready":False}
    for name,value in (("summary.json",report),("gap-worklist.json",{"form":gaps,"monthly":monthly_gaps}),("actions.json",actions),("historical-repairs.json",{"actions":history_actions,"requests":requests}),("intake-merge.json",{"actions":merged,"holds":held})):
        T.dump("stage468-output/"+name,value)
    T.dump(R.OUT/"shared-form-review.json",reviews);T.dump(R.OUT/"shared-monthly-source-audit.json",monthly)
    T.dump(R.OUT/"stage468-scope-evidence.json",scopes)
    m["views"]["shared"].update(through=last,races=n,database_sha256=T.sha(db),reference_sha256=T.sha(ref));T.dump(R.DB/"manifest.json",m)
    print("STAGE468_SUMMARY",json.dumps(report),flush=True)
    print("STAGE468_REMAINING",json.dumps(gaps),flush=True)

if __name__=="__main__":
    if sys.argv[1]=="check":raise SystemExit(0 if check() else 1)
    if sys.argv[1]=="intake":intake()
    elif sys.argv[1]=="recovery":recovery()
