"""Verify the complete rolling 14-day person window before releasing it.
Never fabricate activity or zero starts from an unverified missing record."""
import collections as C, datetime as D, hashlib, json, os, pathlib as P
from urllib.parse import urlparse
from scripts.form_person_aliases import person_key
from scripts.rhp_runner_eligibility import active_runner

def read(p):return json.loads(P.Path(p).read_text())
def save(p,d):
    p=P.Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+"\n")

def valid(role,v,name):
    if not v or not person_key(name) or person_key(v.get("name"))!=person_key(name):return False
    n=v.get("runs" if role=="trainer" else "rides"); w=v.get("wins"); sr=v.get("strike_rate")
    return isinstance(n,int) and not isinstance(n,bool) and isinstance(w,int) and not isinstance(w,bool) and 0<=w<=n and isinstance(sr,(int,float)) and abs(sr-(100*w/n if n else 0))<=.11 and (n>0 or v.get("activity_status")=="VERIFIED_NO_ACTIVITY")

def main():
    target=os.environ["TARGET_DAY"]; day=D.date.fromisoformat(target); prev=(day-D.timedelta(days=1)).isoformat()
    first=(day-D.timedelta(days=14)).isoformat()
    assert target in ("2026-12-08","2026-12-09")
    z=read("data/strike-rates.json");q=z["periods"]["14"];cards=read("data/racecards.json")
    root=P.Path(os.environ["RUNNER_TEMP"])/"people-report";root.mkdir(parents=True,exist_ok=True)
    assert z["as_of"]==prev and q["dates_available"]==[(day-D.timedelta(days=i)).isoformat() for i in range(14,0,-1)]
    active=[h for h in cards["runners"] if h.get("date")==target and active_runner(h)]
    assert active and len({str(h["horse_id"]) for h in active})==len(active)
    coverage=q["coverage_guard"]; effective=q.get("effective_form_coverage",{})
    report={"target":target,"as_of":prev,"active_runners":len(active),"races":len({h["race_id"] for h in active}),"known_archive_gaps":coverage,"effective_coverage":effective,"identity_gaps":q.get("identity_gaps",{}),"people":{},"missing":[],"invalid":[]}
    # Reuse only independently certified earlier inactivity on the overlapping
    # window, after the new elapsed days have been completely verified.
    prior=read("reports/stage249/people-closeout-2026-12-07.json")
    assert prior["status"]=="ALL_CURRENT_DECLARED_PEOPLE_VERIFIED" and prior["as_of"]=="2026-12-06" and not any(prior["known_archive_gaps"].values())
    old={(x["role"],x["id"]):x for x in prior["verified_inactivity"]}
    extra=P.Path("data")/("stage251-people-inactivity-"+target+".json")
    reviewed=read(extra) if extra.is_file() else {"target":target,"records":[]}
    assert reviewed["target"]==target
    verified_days=set()
    for f in root.glob("verified-day-*.json"):
        st=read(f)
        assert st["status"]=="VERIFIED_DAY_INTAKE" and st["verified"]+len(st.get("abandoned",[]))==st["declared"] and not any(st.get(k) for k in ("pending","future","missing_metadata","source_errors"))
        verified_days.add(st["result_day"])
    required_days={(D.date(2026,12,6)+D.timedelta(days=i)).isoformat() for i in range(1,(day-D.date(2026,12,6)).days)}
    assert required_days<=verified_days,"MISSING_NEW_VERIFIED_DAYS"
    complete=not any(coverage.values()) and bool(effective) and all(effective.get(k)==0 for k in ("api_missing_or_ambiguous_races","api_unresolved_declarations","api_unknown_fixture_days")) and not any(q.get("identity_gaps",{}).values())
    inactive=[]
    for role in ("trainer","jockey"):
        mapping=q[role+"s"]; declared={}
        for h in active:
            key=h.get(role+"_id") or "name:"+person_key(h.get(role))
            n=h.get(role)
            if not person_key(n):report["invalid"].append({"horse":h["horse"],"role":role,"reason":"MISSING_DECLARED_NAME"});continue
            if key in declared and person_key(declared[key])!=person_key(n):
                report["invalid"].append({"role":role,"id":key,"reason":"DECLARATION_PERSON_ID_COLLISION"})
            declared[key]=n
        verified=0
        for key,name in declared.items():
            n=person_key(name);v=mapping.get(key) or mapping.get("name:"+n)
            if not v:
                same=list({json.dumps(x,sort_keys=True):x for x in mapping.values() if person_key(x.get("name"))==n}.values())
                if len(same)==1:v=same[0]
                elif same:report["invalid"].append({"role":role,"id":key,"name":name,"reason":"AMBIGUOUS_EXISTING_NAME"});continue
            if v is not None:
                if valid(role,v,name):
                    # Make the exact declared ID resolvable by the scorer too.
                    mapping[key]=v;verified+=1
                else:report["invalid"].append({"role":role,"id":key,"name":name,"reason":"INVALID_PERSON_RECORD","record":v})
                continue
            proof=old.get((role,key))
            if proof and person_key(proof["name"])==n and proof["from"]<=first and proof["through"]=="2026-12-06" and complete:
                sources=proof["sources"]; reason="CERTIFIED_OVERLAP_PLUS_VERIFIED_NEW_DAYS"
            else:
                proofs=[]
                for x in reviewed["records"]:
                    if (x.get("role"),x.get("id"),person_key(x.get("name")))!=(role,key,n) or x.get("from")!=first or x.get("through")!=prev:continue
                    hosts={urlparse(u).hostname for u in x.get("sources",[]) if urlparse(u).scheme=="https" and urlparse(u).hostname}
                    if x.get("status")=="EXTERNALLY_CORROBORATED_NO_ACTIVITY" and len(hosts)>=2:proofs.append(x)
                    # Preserve the previously successful two-evidence route:
                    # explicitly dated external zero activity + independent
                    # fully reconciled archived fixture census. Never treat a
                    # declared name or a missing map entry alone as proof.
                    elif x.get("status")=="DATED_RACINGBRIEF_NO_ACTIVITY_PENDING_COMPLETE_ARCHIVE_CONFIRMATION" and complete:
                        dated=role=="trainer" and hosts=={"racingbrief.com"} and all(urlparse(u).path.startswith("/racecards/"+target+"/") for u in x["sources"])
                        explicit=x.get("external_finding")=="Dated target racecard explicitly reports no runners last 14d."
                        if dated and explicit and not any(person_key(v.get("name"))==n for v in mapping.values()):proofs.append(x)
                    elif x.get("status")=="DATED_RACECARD_NO_ACTIVITY_PENDING_COMPLETE_ARCHIVE_CONFIRMATION" and complete:
                        end=(day-D.timedelta(days=2)).isoformat()
                        dated=hosts=={"paddocksense.com"} and x.get("external_window_end")==end and prev in verified_days and all(urlparse(u).path.startswith("/races/"+target+"/") for u in x["sources"])
                        explicit=x.get("external_finding")==("No runners" if role=="trainer" else "No rides")+" (to "+D.date.fromisoformat(end).strftime("%-d %b")+")"
                        if dated and explicit and not any(person_key(v.get("name"))==n for v in mapping.values()):proofs.append(x)
                    elif x.get("status")=="EXTERNAL_NO_ACTIVITY_PENDING_COMPLETE_ARCHIVE_CONFIRMATION" and complete:
                        end=x.get("external_window_end")
                        if role=="trainer":
                            dated=hosts=={"racingbrief.com"} and end==prev and all(urlparse(u).path.startswith("/racecards/"+target+"/") for u in x["sources"])
                            explicit=x.get("external_finding")=="Dated 8 December card explicitly lists no runners last 14d."
                        else:
                            dated=hosts=={"paddocksense.com"} and end==(day-D.timedelta(days=2)).isoformat() and prev in verified_days and all(urlparse(u).path.startswith("/races/"+target+"/") for u in x["sources"])
                            explicit=x.get("external_finding")=="Dated 8 December card explicitly lists no rides in last 14 days to 6 December; 7 December must be corroborated by complete intake."
                        if dated and explicit and not any(person_key(v.get("name"))==n for v in mapping.values()):proofs.append(x)
                if len(proofs)!=1 or not complete:
                    report["missing"].append({"role":role,"id":key,"name":name,"from":first,"through":prev,"reason":"EXACT_INACTIVITY_EVIDENCE_REQUIRED"});continue
                sources=proofs[0]["sources"];reason="DATED_EXTERNAL_STATS_AND_COMPLETE_ARCHIVE" if proofs[0]["status"] in ("EXTERNAL_NO_ACTIVITY_PENDING_COMPLETE_ARCHIVE_CONFIRMATION","DATED_RACECARD_NO_ACTIVITY_PENDING_COMPLETE_ARCHIVE_CONFIRMATION","DATED_RACINGBRIEF_NO_ACTIVITY_PENDING_COMPLETE_ARCHIVE_CONFIRMATION") else "EXACT_EXTERNAL_REVIEW"
            v={"name":name,("runs" if role=="trainer" else "rides"):0,"wins":0,"strike_rate":0.0,"strike_rate_defined":False,"activity_status":"VERIFIED_NO_ACTIVITY","verification_sources":sources,"verified_from":first,"verified_through":prev}
            mapping[key]=v;verified+=1
            inactive.append({"role":role,"id":key,"name":name,"sources":sources,"from":first,"through":prev,"status":"EXTERNALLY_CORROBORATED_NO_ACTIVITY","route":reason})
        report["people"][role]={"required":len(declared),"verified":verified}
    # Emit exact historical identity gaps (not only the aggregate count).
    # Read the same repaired local archive and normalization as the rebuild.
    if any(q.get("identity_gaps",{}).values()):
        from scripts import stage32_form_rebuild as F
        cache=F.cache_index(F.load_json(F.CACHE_FILE)); audit=C.Counter()
        for f in (P.Path("data/racecards-archive.json"),P.Path("data/racecards.json")):
            if f.exists():F.combine_person_cache(cache,F.load_json(f),f.name,audit)
        rows,_=F.get_best_rows(D.date.fromisoformat(prev),cache,audit)
        exact=[]
        for g in rows:
            if g.get("trainer") and g.get("jockey"):continue
            for race in F.load_json(F.RESULTS_DIR/(g["date"]+".json")).get("results",[]):
                if F.course_key(race.get("course"))!=g["form_course"]:continue
                for h in race.get("runners",[]):
                    if F.horse_key(h.get("horse"))!=g["form_horse"] or not F.is_starter(h):continue
                    key=F.runner_key(g["date"],race["course"],race.get("off_dt") or race.get("race_time") or race.get("off"),h["horse"])
                    ref=cache.get(key) or {}
                    row={"key":key,"horse":h["horse"],"position":h.get("position"),"status":h.get("status"),"trainer":h.get("trainer"),"jockey":h.get("jockey"),"jockey_id":h.get("jockey_id"),"declared_jockey":ref.get("jockey"),"declared_jockey_id":ref.get("jockey_id"),"missing_trainer":not g.get("trainer"),"missing_jockey":not g.get("jockey"),"source":race.get("source"),"external_verification":race.get("external_verification"),"person_evidence":h.get("person_evidence")}
                    exact.append(row);print("EXACT_HISTORICAL_PERSON_GAP",json.dumps(row),flush=True)
        report["exact_historical_person_gaps"]=exact
    report["verified_inactivity"]=inactive
    report["status"]="ALL_CURRENT_DECLARED_PEOPLE_VERIFIED" if complete and not report["missing"] and not report["invalid"] and all(x["required"]==x["verified"] for x in report["people"].values()) else "PEOPLE_REVIEW_REQUIRED"
    report["source_run"]=int(os.environ["GITHUB_RUN_ID"]);report["final_source_run"]=int(os.environ["SOURCE_RUN"]);report["cards_collected_at"]=cards["collected_at"]
    report["scope"]="UK and Ireland verified fixture census; no fabricated zero activity"
    save(root/"summary.json",report)
    for x in report["missing"]+report["invalid"]:print("EXACT_PERSON_REVIEW_TASK",json.dumps(x),flush=True)
    print("DAILY_PEOPLE_READBACK",json.dumps(report),flush=True)
    if report["status"]!="ALL_CURRENT_DECLARED_PEOPLE_VERIFIED":return
    q["today_people_validation"]=report
    save("data/strike-rates.json",z)
    report["strike_rates_sha256"]=hashlib.sha256(P.Path("data/strike-rates.json").read_bytes()).hexdigest()
    save(root/"closeout.json",report)

if __name__=="__main__":main()
