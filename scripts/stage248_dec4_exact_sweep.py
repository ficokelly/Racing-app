#!/usr/bin/env python3
"""Dec 4 exact horse/date recovery sweep: one restored encrypted checkpoint.
Do not score, promote HPR, certify missing evidence, or write production feeds."""
from scripts import stage248_form_hpr as R
import collections as C
import datetime as D
import json, os, sqlite3, subprocess, time
T=R.T
W,DB,OUT,DATA=R.W,R.DB,R.OUT,R.DATA
TARGET,PREV=R.TARGET,R.PREV
assert TARGET=="2026-12-04"


def monday_public_repairs(doc,active,remaining):
    """Port Monday Stage246E: verified result + pinned pre-off identity, direct merge.
    Use no generic source repair, no full Kaggle scan, and never guess identities."""
    import hashlib
    from zoneinfo import ZoneInfo
    V,E,A,S,I=T.V,T.E,T.A,T.S,T.I
    wanted={(str(x["horse_id"]),x["expected"]) for rows in remaining.values() for x in rows}
    cards={str(x["horse_id"]):x for x in active}
    actions=[];held=[];snapshots={};commit_lists={}
    repo=os.environ["GITHUB_REPOSITORY"]
    def gh(args):
        return json.loads(subprocess.check_output(["gh","api",*args],text=True,timeout=60))
    for evidence in doc["fields"]:
        day=evidence["date"];res=T.external_field(evidence);course=res["course"]
        rr={V.n(h["horse"]):h for h in res["runners"]}
        st=T.states(res["runners"])
        focus=[cards[hid] for hid,d in wanted if d==day and hid in cards and V.n(cards[hid]["horse"]) in st]
        if not focus:continue
        detail={"date":day,"course":course,"off":res["race_time"],"horses":[{"horse_id":h["horse_id"],"horse":h["horse"]} for h in focus],"sources":evidence["sources"]}
        try:
            assert T.rank_complete(st) and T.source_urls(evidence)
            clock=T.off(res);assert clock is not None
            cutoff=D.datetime.combine(D.date.fromisoformat(day),D.time(clock//60,clock%60),ZoneInfo("Europe/Dublin"))
            archive=T.read(DATA/"racing-results"/(day+".json"),{}).get("results",[])
            matches=[x for x in archive if T.S.trusted(x) and A.keycourse(x.get("course"))==A.keycourse(course) and T.off(x)==clock and set(T.states(x["runners"]))==set(st)]
            assert len(matches)==1,"NO_UNIQUE_ARCHIVED_FINAL_FIELD"
            actual=matches[0];oldst=T.states(actual["runners"])
            assert all(v==st[k] or (v[0]=="UNKNOWN" and st[k][1] is None) for k,v in oldst.items()),"ARCHIVED_OUTCOME_CONFLICT"
            options=[]
            def consider(field,stamp,proof):
                try:
                    if D.datetime.fromisoformat(str(stamp).replace("Z","+00:00"))>=cutoff:return
                except (TypeError,ValueError):return
                by={V.n(h["horse"]):h for h in field if V.n(h["horse"]) in st}
                if len(by)!=sum(V.n(h["horse"]) in st for h in field) or set(by)!=set(st):return
                if not all(h.get("horse_id") and h.get("sire") and h.get("dam") and h.get("race_id") for h in by.values()):return
                if len({h["horse_id"] for h in by.values()})!=len(by) or len({h["race_id"] for h in by.values()})!=1:return
                if any(not E.exact(card,by[V.n(card["horse"])]) or card["horse_id"]!=by[V.n(card["horse"])]["horse_id"] or E.parent(card["sire"])!=E.parent(by[V.n(card["horse"])]["sire"]) or E.parent(card["dam"])!=E.parent(by[V.n(card["horse"])]["dam"]) for card in focus):return
                options.append((by,proof))
            def from_snapshot(doc,proof):
                by=C.defaultdict(list)
                for h in doc.get("runners",[]):
                    if h.get("date")==day and A.keycourse(h.get("course"))==A.keycourse(course) and T.off(h)==clock:by[h.get("race_id")].append(h)
                for field in by.values():consider(field,doc.get("collected_at"),{**proof,"source_sha256":V.digest(field)})
            local=T.read(DATA/"stage178-history-evidence"/(day+".json"),{})
            for e in local.get("races",[]):
                k=e.get("key",[])
                if len(k)==3 and k[0]==day and A.keycourse(k[1])==A.keycourse(course) and T.off({"race_time":k[2]})==clock and e.get("source_commit"):
                    consider(e.get("declared_field",[]),e.get("source_asof"),{"type":"pinned_stage178","commit":e["source_commit"],"source_sha256":V.digest(e)})
            if not options:
                key=cutoff.isoformat()
                if key not in commit_lists:
                    commit_lists[key]=gh(["--method","GET","repos/"+repo+"/commits","-f","path=data/racecards.json","-f","until="+cutoff.isoformat(),"-f","since="+(cutoff-D.timedelta(days=3)).isoformat(),"-F","per_page=100"])
                for c in commit_lists[key]:
                    sha=c["sha"]
                    if sha not in snapshots:
                        try:snapshots[sha]=gh(["-H","Accept: application/vnd.github.raw+json","repos/"+repo+"/contents/data/racecards.json?ref="+sha])
                        except (subprocess.SubprocessError,ValueError):continue
                    from_snapshot(snapshots[sha],{"type":"pinned_preoff_git","commit":sha})
                    if options:break
            assert options,"NO_EXACT_PREOFF_IDENTITY_FIELD"
            signatures={V.digest(sorted((k,h["horse_id"],E.parent(h["sire"]),E.parent(h["dam"])) for k,h in by.items())) for by,_ in options}
            assert len(signatures)==1,"AMBIGUOUS_IDENTITY_FIELDS"
            by,proof=options[0];raw=next(iter(by.values()))["race_id"]
            rid="stage248-dec4-public:"+day+":"+hashlib.sha256(raw.encode()).hexdigest()[:24]
            # Monday used publicly confirmed final fields, not guessed declaration values.
            runs=[]
            for name,(status,pos) in st.items():
                h=by[name];p=rr[name];hid=h["horse_id"]
                assert all(p.get(k) for k in ("trainer","jockey","lbs","sp")),"MISSING_PUBLIC_RUNNER_METADATA"
                price=S.M.sp_decimal(p["sp"]);assert price is not None
                runs.append([rid,"id:"+hid,hid,h["horse"],I.normname(h["horse"]),h.get("country"),None,pos,status,p["trainer"],p["jockey"],p.get("ofr"),p["lbs"],price,p.get("draw"),I.number(h.get("age")),h.get("sex"),h["sire"],h["dam"],None,None,None,None])
            race=[rid,day,course,res["type"],res["surface"],res["distance_f"],res["going"],res.get("class"),"STAGE248_PUBLIC_CORROBORATED"]
            data=(race,sorted(runs,key=lambda x:x[1]),res["race_name"],raw)
            assert T.valid_field(data),"INVALID_RECONSTRUCTED_FIELD"
            for v in T.VIEWS:
                db=DB/v/"candidate.sqlite";ref=DB/v/"candidate-reference.csv"
                status=T.merge_field(db,ref,data)
                actions.append({**detail,"view":v,"route":"MONDAY_STAGE246E_DIRECT_PUBLIC_FIELD","race_id":rid,"source_race_id":raw,"status":status,"archive_sha256":V.digest(actual),"identity_proof":proof,"candidate_sha256":V.digest(data)})
            print("STAGE248_MONDAY_DIRECT_FIELD",json.dumps(actions[-len(T.VIEWS):],default=str),flush=True)
        except (AssertionError,KeyError,TypeError,ValueError,OSError,RuntimeError,subprocess.SubprocessError) as e:
            held.append({**detail,"reason":str(e)[:250],"error":type(e).__name__})
            print("STAGE248_MONDAY_DIRECT_HELD",json.dumps(held[-1]),flush=True)
    return actions,held

def sweep(m,ev,active,ov):
    started=time.monotonic()
    index=T.read(DB/"stage248-monthly-source-index.json",{})
    assert index.get("version")==135 and index.get("cutoff")==PREV and index.get("key"),"MISSING_VERIFIED_V135_INDEX"
    byid={str(h["horse_id"]):h for h in active}
    audit=W/"dec4-sweep-original";audit.mkdir(exist_ok=True)
    run="47127066886";repo=os.environ["GITHUB_REPOSITORY"]
    meta=json.loads(subprocess.check_output(["gh","api","repos/"+repo+"/actions/runs/"+run],text=True,timeout=30))
    assert meta["conclusion"]=="success" and meta["head_branch"]=="main" and meta["path"]==".github/workflows/stage248-form-hpr.yml"
    subprocess.run(["gh","run","download",run,"--repo",repo,"--name","stage248-form-report-"+TARGET,"--dir",str(audit)],check=True,timeout=60)
    proof=T.read(audit/"state.json");assert proof["target"]==TARGET and proof["monthly_source_audit"]["status"]=="ALL_RUNNERS_AUDITED" and proof["monthly_source_audit"]["version"]==135
    initial={v:T.read(audit/(v+"-pre-day-form-review.json")) for v in T.VIEWS}
    initial_monthly={v:T.read(audit/(v+"-monthly-source-after.json")) for v in T.VIEWS}
    assert all(len(rr)==proof["active_runners"] for rr in initial_monthly.values())
    impact=C.defaultdict(set)
    # Match the first targeted run's cache key where declarations are unchanged.
    for v in T.VIEWS:
        for r in initial[v]:
            hid=str(r["horse_id"]);d=r.get("expected")
            if hid in byid and R.gap(r) and d and d<PREV:impact[d].add(hid)
        for r in initial_monthly[v]:
            hid=str(r["horse_id"])
            if hid in byid:
                for x in r["missing_starts"]:
                    if x["date"]<PREV:impact[x["date"]].add(hid)

    def snapshot():
        rr=R.reviews(active,ov,ev)
        mm=R.monthly_compare(active,index)
        return rr,mm
    def worklist(rr,mm):
        dated={v:[] for v in T.VIEWS};held=[];entries={}
        for v in T.VIEWS:
            def add(r,d,reason,detail=None,action="REPAIR"):
                hid=str(r["horse_id"]);k=(v,hid,d or "",reason,str((detail or {}).get("source_race_id","")))
                entries[k]={"database":v,"horse":r["horse"],"horse_id":hid,"meeting":byid[hid].get("course"),"race_time":byid[hid].get("race_time"),"missing_date":d,"reason":reason,"details":detail or {},"action":action}
            rec={str(r["horse_id"]):r for r in rr[v]}
            seen=set()
            for r in rr[v]:
                if not R.gap(r):continue
                d=r.get("expected");reason=r["status"]
                repair=reason in ("MISSING_FORM","MISSING_EARLIER_FORM","MISSING_MONDAY_START") and bool(d and d<PREV)
                add(r,d,reason,{"eligible_latest":r.get("eligible_latest"),"eligible_starts":r.get("eligible_starts"),"outside_events":r.get("outside_events",[]),"unmatched_same_name_events":r.get("unmatched_same_name_events")}, "REPAIR" if repair else "EXTERNAL_SCOPE_OR_IDENTITY_REVIEW")
                if repair:
                    k=(str(r["horse_id"]),d)
                    if k not in seen:dated[v].append({**r,"status":"MISSING_FORM"});seen.add(k)
            for x in mm[v]:
                hid=str(x["horse_id"]);r=rec[hid]
                for f in x["missing_starts"]:
                    d=f["date"];add(r,d,"MISSING_MONTHLY_START",f,"REPAIR" if d<PREV else "PENDING_RESULT")
                    k=(hid,d)
                    if d<PREV and k not in seen:dated[v].append({**r,"expected":d,"status":"MISSING_FORM","monthly_candidate":True});seen.add(k)
                for f in x["conflicts"]:add(r,f.get("date"),f["reason"],f,"EXTERNAL_CONFLICT_REVIEW")
                if x.get("unresolved_identity_or_scope_rows"):
                    add(r,None,"UNRESOLVED_SOURCE_IDENTITY_OR_SCOPE",{"source_rows":x["unresolved_identity_or_scope_rows"]},"EXTERNAL_SCOPE_OR_IDENTITY_REVIEW")
            for r in rr[v]:
                if r["status"]=="PENDING_SAME_DAY_RESULT":
                    add(r,PREV,"PENDING_SAME_DAY_RESULT",{},"PENDING_RESULT")
        return dated,list(entries.values())
    def summary(rr,mm,entries):
        gated=R.monthly_gate({v:[dict(r) for r in rows] for v,rows in rr.items()},mm)
        gs={v:{str(r["horse_id"]) for r in rows if R.gap(r)} for v,rows in gated.items()}
        return {"runners":len(active),"races":len({h["race_id"] for h in active}),"form_gaps":{v:len(ids) for v,ids in gs.items()},"unique_horses_with_form_gaps":len(set().union(*gs.values())),"monthly":{v:R.Monthly.summary(rows) for v,rows in mm.items()},"worklist_rows":len(entries)}
    before,month_before=snapshot()
    tasks,entries=worklist(before,month_before)
    T.dump(OUT/"exact-gap-worklist-before.json",entries)
    base_summary=summary(before,month_before,entries)
    print("STAGE248_DEC4_SWEEP_BEFORE",json.dumps(base_summary),flush=True)
    # Each invocation handles one bounded batch; the normal workflow uploads
    # a verified encrypted checkpoint and report before dispatching its successor.
    progress_path=DB/"stage248-dec4-sweep-progress.json"
    progress=T.read(progress_path,{})
    if progress.get("target")!=TARGET or progress.get("index_key")!=index["key"]:
        progress={"target":TARGET,"index_key":index["key"],"batches":[],"processed":[],"attempted":[],"actions":[],"requests":[],"errors":[],"baseline":base_summary}
    actions=list(progress["actions"]);requests=list(progress["requests"]);errors=list(progress["errors"])
    batches=list(progress["batches"]);attempted={tuple(x) for x in progress["attempted"]}
    processed={tuple(x) for x in progress["processed"]}
    target_ids={str(r["horse_id"]) for rows in tasks.values() for r in rows}
    # Reconstruct only explicitly reviewed cases, never run another unverified sweep.
    verified_doc=T.read(DATA/("stage248-evidence-"+TARGET+".json"),{})
    verified_pairs={tuple(x) for x in verified_doc.get("verified_pairs",[])}
    assert verified_pairs and verified_doc.get("repair_method")=="stage246e_public_full_field_preoff_identity"
    assert all(T.source_urls(e) and e.get("verified_by")=="external_review" for e in verified_doc["fields"])
    remaining={v:[x for x in rows if (str(x["horse_id"]),x["expected"]) in verified_pairs] for v,rows in tasks.items()}
    pairs={(str(x["horse_id"]),x["expected"]) for rows in remaining.values() for x in rows}
    repair_key=T.digest({"method":verified_doc["repair_method"],"fields":verified_doc["fields"],"pairs":sorted(verified_pairs)})
    if pairs and progress.get("last_public_repair_key")!=repair_key:
        changed,req=monday_public_repairs(verified_doc,active,remaining)
        actions+=changed;requests+=req;attempted|=pairs;processed|=pairs
        progress["last_public_repair_key"]=repair_key
        info={"batch":len(batches)+1,"method":"MONDAY_STAGE246E","horse_dates":sorted(pairs),"actions":len(changed),"requests":len(req),"status":"ATTEMPTED"}
        batches.append(info)
        T.dump(OUT/"monday-direct-repair.json",{"actions":changed,"held":req})
        print("STAGE248_MONDAY_DIRECT_BATCH",json.dumps(info),flush=True)
    else:
        print("STAGE248_MONDAY_DIRECT_NO_NEW_VERIFIED_EVIDENCE",json.dumps(sorted(pairs)),flush=True)
    T.dump(OUT/"sweep-batches.json",batches)
    final,monthly_final=snapshot();final_tasks,final_entries=worklist(final,monthly_final)
    for x in final_entries:
        pair=(x["horse_id"],x["missing_date"])
        x["attempt_status"]="ATTEMPTED_STILL_HELD" if pair in attempted else "FAILED_ATTEMPT" if pair in processed else "NOT_ATTEMPTED" if x["action"]=="REPAIR" else "REQUIRES_SEPARATE_VALIDATION"
    T.dump(OUT/"exact-gap-worklist-after.json",final_entries)
    end_summary=summary(final,monthly_final,final_entries)
    pending_pairs=sorted({(str(x["horse_id"]),x["expected"]) for rows in final_tasks.values() for x in rows})
    failed_pairs=sorted({(str(x["horse_id"]),x["expected"]) for rows in final_tasks.values() for x in rows}&(processed-attempted))
    # Preserve the exact progress ledger in the encrypted checkpoint. The
    # controller stops after all eligible pairs have been attempted once.
    max_batches=32
    chain_next=False # successor requires new externally validated evidence
    progress.update(batches=batches,processed=sorted(processed),attempted=sorted(attempted),actions=actions,requests=requests,errors=errors)
    T.dump(progress_path,progress)
    state={"target":TARGET,"result_day":PREV,"status":"EXACT_TARGETED_SWEEP_COMPLETE" if not pending_pairs else "EXACT_TARGETED_SWEEP_PARTIAL","scope":"EXACT_HORSE_DATE_WORKLIST","source_audit_run":int(run),
        "before":progress["baseline"],"after":end_summary,"sweep_chain":True,"chain_next":chain_next,"chain_batch_limit":max_batches,"processed_horse_dates":len(processed),"failed_horse_dates":[{"horse_id":hid,"horse":byid[hid]["horse"],"date":d} for hid,d in failed_pairs],"batch_count":len(batches),"attempted_horse_dates":len(attempted),"unattempted_horse_dates":[{"horse_id":hid,"horse":byid[hid]["horse"],"date":d} for hid,d in pending_pairs],
        "active_runners":len(active),"races":end_summary["races"],"form_gaps":end_summary["form_gaps"],"last_full_form_gaps":end_summary["form_gaps"],"form_gaps_current":True,
        "form_actions":actions,"external_requests":requests,"external_errors":errors,"stage_errors":[],"monthly_source_audit":{"status":"REUSED_V135_INDEX_RECONCILED","version":135,"after":end_summary["monthly"]},
        "hpr":{"status":"BLOCKED_PENDING_FULL_FORM_AND_INTAKE_AUDIT"},"checkpoint_status":"VERIFIED_PARTIAL","score_ready":False,"production_changed":False}
    views={}
    for v in T.VIEWS:
        db=DB/v/"candidate.sqlite";ref=DB/v/"candidate-reference.csv"
        with sqlite3.connect(db) as c:
            assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
            d,n=c.execute("select max(race_date),count(*) from historical_races").fetchone()
            nr=c.execute("select count(*) from historical_runs").fetchone()[0]
            assert d<TARGET
        views[v]={"through":d,"races":n,"runners":nr,"database_sha256":T.sha(db),"reference_sha256":T.sha(ref)}
    new={**m,"target_exclusive":TARGET,"views":views,"candidate_hpr_sha256":T.sha(R.CAND) if R.CAND.is_file() else None,"monday_census_sha256":None,"monday_final_sha256":None,"production_changed":False}
    T.dump(DB/"manifest.json",new);T.dump(OUT/"checkpoint-manifest.json",new)
    T.dump(OUT/"state.json",state);T.dump(DB/"stage248-state.json",state)
    T.dump(OUT/"form-review-requests.json",{v:[r for r in rr if R.gap(r)] for v,rr in R.monthly_gate(final,monthly_final).items()})
    print("STAGE248_DEC4_SWEEP_FINAL",json.dumps({k:v for k,v in state.items() if k not in ("form_actions","external_requests")},default=str),flush=True)

if __name__=="__main__":
    R.tomorrow_targeted_batch=sweep
    R.main()
