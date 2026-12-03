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
    if not progress["batches"]:
        # Include no-date cases for exact identity/scope evidence, without assuming
        # a debut or excluding a start merely because history is missing.
        evidence_ids={str(r["horse_id"]) for r in entries if r["action"]!="PENDING_RESULT"}
        selected=[h for h in active if str(h["horse_id"]) in evidence_ids]
        for v in T.VIEWS:
            actions.append({"view":v,"route":"IDENTITY","repaired":T.enrich_identity(DB/v/"candidate.sqlite",selected,ev)})
        try:actions+=R.recent_archive_recovery(selected,tasks)
        except (OSError,ValueError,KeyError,RuntimeError) as e:errors.append({"stage":"LOCAL_ARCHIVE","error":type(e).__name__,"detail":str(e)[:150]})
        # One scan per source DB; retain every exact horse/date pair (the ordinary
        # mirror helper retains only one expected date per horse).
        for v,o in ((T.VIEWS[0],T.VIEWS[1]),(T.VIEWS[1],T.VIEWS[0])):
            wanted={(str(r["horse_id"]),r["expected"]) for r in tasks[v]}
            cards=[h for h in selected if str(h["horse_id"]) in {a for a,d in wanted}]
            if not cards:continue
            hits,_=T.E.scan(DB/o/"candidate.sqlite",cards,PREV)
            refs=T.refmap(DB/o/"candidate-reference.csv")
            with sqlite3.connect(DB/o/"candidate.sqlite") as c:
                rids={x["race_id"] for hid,rows in hits.items() for x in rows if (str(hid),x["date"]) in wanted}
                for rid in sorted(rids):
                    ref=refs.get(rid);f=T.get_full(c,rid)
                    if not T.eligible_ref(ref) or not f:continue
                    race,runs=f;data=(race,[x for x in runs if T.V.st(x)[0]!="NR"],ref.get("race_name"),ref.get("source_race_id"))
                    actions.append({"view":v,"route":"EXACT_EXISTING_DATABASE_TRANSFER","race_id":rid,"status":T.merge_field(DB/v/"candidate.sqlite",DB/v/"candidate-reference.csv",data)})
        after1,month1=snapshot();remaining,entries1=worklist(after1,month1)
        T.dump(OUT/"exact-gap-worklist-after-tier1.json",entries1)
        print("STAGE248_DEC4_SWEEP_TIER1",json.dumps(summary(after1,month1,entries1)),flush=True)
    else:
        after1,month1,remaining,entries1=before,month_before,tasks,entries
    verified_doc=T.read(DATA/("stage248-evidence-"+TARGET+".json"),{})
    verified_pairs={tuple(x) for x in verified_doc.get("verified_pairs",[])}
    assert verified_pairs and all(T.source_urls(e) and e.get("verified_by")=="external_review" for e in verified_doc["fields"])
    remaining={v:[r for r in rows if (str(r["horse_id"]),r["expected"]) in verified_pairs] for v,rows in remaining.items()}
    scoped_cards=[h for h in active if any(str(h["horse_id"])==hid for hid,d in verified_pairs)]
    try:actions+=R.recent_archive_recovery(scoped_cards,remaining)
    except (OSError,ValueError,KeyError,RuntimeError) as e:errors.append({"stage":"VERIFIED_RECENT_ARCHIVE","error":type(e).__name__})
    print("STAGE248_EXTERNAL_VERIFIED_REPAIR_PAIRS",json.dumps(sorted(verified_pairs)),flush=True)
    dates=sorted({r["expected"] for rows in remaining.values() for r in rows},reverse=True)
    # Cache the complete candidate fields once, then scope every batch to its
    # exact runner/date pairs and exact source race IDs when available.
    groups={};metas={}
    if dates:
        for rows in remaining.values():
            for r in rows:impact[r["expected"]].add(str(r["horse_id"]))
        try:
            cached=T.read(DB/"stage248-dec4-candidate-fields.json",{})
            if cached.get("version")==135 and cached.get("digest")==T.digest({"groups":cached.get("groups"),"meta":cached.get("meta")}):
                groups,metas=cached["groups"],cached["meta"]
                print("STAGE248_VERIFIED_REPAIR_CACHE_REUSED",len(groups),flush=True)
            else:groups,metas=R.dec4_source_field_cache(impact,byid,index)
        except (OSError,ValueError,KeyError,RuntimeError,subprocess.SubprocessError) as e:
            errors.append({"stage":"SOURCE_CACHE","error":type(e).__name__,"detail":str(e)[:180]})
    qfile=DB/"stage248-provider-queue.json";q=T.read(qfile,{})
    if q.get("target")!=TARGET:q={"target":TARGET,"attempts":{}}
    q.setdefault("attempts",{})
    import kagglehub
    orig_load=T.V.load_source;orig_archives=T.V.archives;orig_download=kagglehub.dataset_download
    for start in range(0,min(len(dates),4),4):
        # Keep a generous reserve to reconcile and seal completed work. Any
        # remaining pairs are explicitly reported rather than silently skipped.
        if time.monotonic()-started>75*60:break
        batch=set(dates[start:start+4]);limit={v:[x for x in rows if x["expected"] in batch] for v,rows in remaining.items()}
        pairs={(str(r["horse_id"]),r["expected"]) for rows in limit.values() for r in rows}
        cards=[h for h in active if any(str(h["horse_id"])==hid for hid,d in pairs)]
        names={d:{T.V.n(byid[hid]["horse"]) for hid,dd in pairs if dd==d} for d in batch}
        picked={rid:rows for rid,rows in groups.items() if metas[rid][0][1] in batch and any(T.E.exact(byid[hid],T.V.aid(x)) for hid,d in pairs if d==metas[rid][0][1] for x in T.A.source_field(groups,rid).get(T.V.n(byid[hid]["horse"]),[]))}
        picked_meta={rid:metas[rid] for rid in picked}
        info={"batch":len(batches)+1,"dates":sorted(batch),"horse_dates":[{"horse_id":hid,"horse":byid[hid]["horse"],"date":d} for hid,d in sorted(pairs)],"candidate_fields":sorted(picked),"status":"STARTED"}
        print("STAGE248_DEC4_SWEEP_BATCH",json.dumps(info),flush=True)
        try:
            ext={d:[] for d in batch}
            ext={d:[r for r in ext.get(d,[]) if any(T.V.n(h.get("horse")) in names[d] for h in r.get("runners",[]))] for d in batch}
            # Prior manually added public evidence still requires independent
            # validation. For this sweep use trusted archive and provider fields;
            # never automatically promote an unverified manual correction.
            scoped_ev={**ev,"fields":[e for e in verified_doc["fields"] if e["date"] in batch]}
            assert scoped_ev["fields"],"EXTERNAL_REVIEW_REQUIRED"
            def cached_download(handle,*args,**kwargs):
                if handle!="deltaromeo/horse-racing-results-ukireland-2015-2025/versions/134":raise RuntimeError("UNAPPROVED_KAGGLE_VERSION")
                return str(DB)
            def cached_load(src,requested):
                chosen={rid:rows for rid,rows in picked.items() if picked_meta[rid][0][1] in requested}
                return chosen,{rid:picked_meta[rid] for rid in chosen}
            def scoped_archives(root,requested):
                original=orig_archives(root,set(requested)&batch)
                return {d:[(r,af) for r,af in rr if any(T.V.n(h.get("horse")) in names[d] for h in r.get("runners",[]))] for d,rr in original.items()}
            kagglehub.dataset_download=cached_download;T.V.load_source=cached_load;T.V.archives=scoped_archives
            changed,req=T.recover_fields(cards,limit,ext,scoped_ev,PREV)
            actions+=changed;requests+=req
            attempted|=pairs
            info.update(status="ATTEMPTED",actions=len(changed),requests=len(req))
        except (OSError,ValueError,KeyError,RuntimeError,AssertionError,subprocess.SubprocessError) as e:
            info.update(status="HELD_ERROR",error=type(e).__name__,detail=str(e)[:150]);errors.append({"stage":"BATCH","batch":info["batch"],"error":type(e).__name__})
        finally:
            kagglehub.dataset_download=orig_download;T.V.load_source=orig_load;T.V.archives=orig_archives
        for d in batch:q["attempts"][d]=q["attempts"].get(d,0)+1
        T.dump(qfile,q);batches.append(info);processed|=pairs
        T.dump(OUT/"sweep-batches.json",batches)
        print("STAGE248_DEC4_SWEEP_BATCH_DONE",json.dumps(info),flush=True)
    final,monthly_final=snapshot();final_tasks,final_entries=worklist(final,monthly_final)
    for x in final_entries:
        pair=(x["horse_id"],x["missing_date"])
        x["attempt_status"]="ATTEMPTED_STILL_HELD" if pair in attempted else "FAILED_ATTEMPT" if pair in processed else "NOT_ATTEMPTED" if x["action"]=="REPAIR" else "REQUIRES_SEPARATE_VALIDATION"
    T.dump(OUT/"exact-gap-worklist-after.json",final_entries)
    end_summary=summary(final,monthly_final,final_entries)
    pending_pairs=sorted({(str(x["horse_id"]),x["expected"]) for rows in final_tasks.values() for x in rows}-processed)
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
