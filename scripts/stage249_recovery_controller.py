"""Stage249 recovery controller: private candidate only. No live publication."""
from __future__ import annotations
import collections as C
import csv, datetime as D, hashlib, json, os, sqlite3, shutil, sys
from pathlib import Path
from scripts import stage249_source_index as StrictIndex

VIEWS=("shared","g5-stage167")
READY={"VERIFIED_RULES_HISTORY","VERIFIED_DEBUTANT","POINT_TO_POINT_EXCLUDED",
       "FRENCH_FORM_EXCLUDED","OVERSEAS_FORM_EXCLUDED","VERIFIED_VOID_EXCLUDED"}
MAX_HORSES=25
MAX_DATES=10

def key(x):
    return (str(x["horse_id"]),x.get("date") or "",x.get("course") or "",str(x.get("source_race_id") or ""),x["kind"])

def blocking(review,monthly,required_features):
    """Fail closed: unknown statuses, missing starts, uncertain identity and required features."""
    out=[]
    base={"horse":review["horse"],"horse_id":str(review["horse_id"])}
    def emit(kind,**detail):out.append({**base,"kind":kind,**detail})
    if review["status"] not in READY:
        emit("SCOPE_REVIEW" if review["status"]=="POSSIBLE_DEBUT" else "FORM_OR_IDENTITY",
             date=review.get("expected"),status=review["status"],outside_events=review.get("outside_events",[]))
    for x in monthly.get("missing_starts",[]):emit("MISSING_SOURCE_START",**x)
    for x in monthly.get("conflicts",[]):emit("SOURCE_CONFLICT",**x)
    if monthly.get("unresolved_identity_or_scope_rows",0):
        emit("UNRESOLVED_SOURCE_IDENTITY",count=monthly["unresolved_identity_or_scope_rows"])
    for x in monthly.get("richer_source_fields",[]):
        required=sorted(set(x["fields"]) & set(required_features))
        if required:emit("MISSING_REQUIRED_FEATURE",**{**x,"fields":required})
    return out

def batches(tasks,attempted=()):
    """Group shared historical fields, never drop a horse or date silently."""
    attempted=set(attempted)
    groups=C.defaultdict(list)
    for t in tasks:
        if key(t) in attempted:continue
        event=(t.get("date") or "",t.get("course") or "",str(t.get("source_race_id") or ""))
        if not event[0]:event=("scope",t["horse_id"],"")
        groups[event].append(t)
    batch=[]; horses=set(); dates=set()
    for event,rows in sorted(groups.items(),key=lambda z:(-len({r["horse_id"] for r in z[1]}),z[0])):
        for t in rows:
            h=t["horse_id"];d=t.get("date")
            if batch and (len(horses|{h})>MAX_HORSES or len(dates|({d} if d else set()))>MAX_DATES):
                yield batch;batch=[];horses=set();dates=set()
            batch.append(t);horses.add(h)
            if d:dates.add(d)
    if batch:yield batch

def load_registry(R,ev):
    """Carry only reviewed evidence forward; exact declaration matching remains mandatory."""
    T=R.T
    approved=T.read(R.DB/"stage248-sunday-approved-scope-evidence.json",{})
    registry=T.read(R.DB/"stage249-correction-registry.json",{"schema":1,"scope":[],"fields":[],"aliases":[],"rules":{}})
    if registry.get("schema")!=1:raise RuntimeError("REGISTRY_SCHEMA")
    for section in ("scope","fields","aliases"):
        candidates=registry.get(section,[])+ev.get(section,[])
        if section=="scope":candidates+=approved.get("scope",[])
        # A previous debut is valid only on its recorded date; a previous exclusion
        # must still match the latest excluded event and exact current pedigree.
        candidates=[x for x in candidates if T.source_urls(x) and x.get("verified_by") in ("external_review","provider_crosscheck")
                    and (section!="scope" or x.get("classification")!="VERIFIED_DEBUTANT" or x.get("date")==R.TARGET)]
        ev[section]=list({T.digest(x):x for x in candidates}.values())
    old=T.read(R.DB/"stage248-sunday-exact-rules-allowlist.json",{})
    rules={**old,**registry.get("rules",{})}
    for rid,value in rules.items():
        if not isinstance(value,list) or len(value)!=4:raise RuntimeError("RULES_REGISTRY_SCHEMA")
        date,course,region,kind=value
        if date>=R.TARGET or region not in ("GB","IRELAND") or kind not in ("NH Flat","Hurdle","Chase"):raise RuntimeError("RULES_REGISTRY_SCOPE")
        R.SATURDAY_RULES_REVIEW[str(rid)]=tuple(value)
    return registry

def audit(R,active,ov,ev,index,required):
    T=R.T
    review=R.reviews(active,ov,ev);monthly=R.monthly_compare(active,index)
    all_ids={str(x["horse_id"]) for x in active}
    tasks=[]; summaries={}
    for v in VIEWS:
        rr={str(x["horse_id"]):x for x in review[v]}
        mm={str(x["horse_id"]):x for x in monthly[v]}
        assert set(rr)==set(mm)==all_ids and len(rr)==len(review[v])==len(monthly[v]),"INCOMPLETE_CENSUS"
        rows=[]
        for hid in sorted(all_ids):
            for task in blocking(rr[hid],mm[hid],required):
                if task["kind"]=="UNRESOLVED_SOURCE_IDENTITY" and index.get("uncertain_events",{}).get(hid):
                    for event in index["uncertain_events"][hid]:rows.append({**task,**event,"kind":event["reason"],"view":v})
                else:rows.append({**task,"view":v})
        tasks+=rows
        summaries[v]={"audited":len(rr),"gap_horses":len({x["horse_id"] for x in rows}),"tasks":len(rows)}
    return tasks,summaries,review,monthly

def integrity(R,manifest):
    T=R.T;views={}
    for v in VIEWS:
        db=R.DB/v/"candidate.sqlite";ref=R.DB/v/"candidate-reference.csv"
        with sqlite3.connect(db) as c:
            assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
            d,n=c.execute("select max(race_date),count(*) from historical_races").fetchone()
            nr=c.execute("select count(*) from historical_runs").fetchone()[0]
            assert d<R.TARGET and n>=manifest["views"][v]["races"] and nr>=manifest["views"][v]["runners"],"HISTORY_REGRESSION"
        views[v]={"through":d,"races":n,"runners":nr,"database_sha256":T.sha(db),"reference_sha256":T.sha(ref)}
    return views

def repair_batch(R,active,ov,ev,index,source,batch):
    """Existing records/identity -> local archive -> cross-view -> exact v135 field.
    No generic provider retries, no invented source fields, no name-only matches."""
    T=R.T; ids={x["horse_id"] for x in batch}
    cards={str(x["horse_id"]):x for x in active if str(x["horse_id"]) in ids}
    selected=list(cards.values()); actions=[]
    scoped={v:[] for v in VIEWS}
    for x in batch:
        if x.get("date") and x["date"]<R.PREV and x["kind"] in ("FORM_OR_IDENTITY","MISSING_SOURCE_START"):
            scoped[x["view"]].append({"horse_id":x["horse_id"],"horse":x["horse"],"expected":x["date"],"status":"MISSING_FORM"})
    for v in VIEWS:
        actions.append({"view":v,"route":"IDENTITY","repaired":T.enrich_identity(R.DB/v/"candidate.sqlite",selected,ev)})
    actions+=R.recent_archive_recovery(selected,scoped)
    for v,other in ((VIEWS[0],VIEWS[1]),(VIEWS[1],VIEWS[0])):
        # mirror's mapping accepts one date per horse: call date by date.
        for date in sorted({x["expected"] for x in scoped[v]}):
            wanted=[x for x in scoped[v] if x["expected"]==date]
            actions.extend({"view":v,"route":"EXACT_CROSS_VIEW","date":date,**x} for x in T.mirror(R.DB/other/"candidate.sqlite",R.DB/other/"candidate-reference.csv",R.DB/v/"candidate.sqlite",R.DB/v/"candidate-reference.csv",wanted,selected))
    wanted=C.defaultdict(set)
    for x in batch:
        if x["kind"] in ("MISSING_SOURCE_START","MISSING_REQUIRED_FEATURE") and x.get("date") and x.get("course") and x.get("source_race_id"):
            wanted[(x["date"],T.venue(x["course"]),str(x["source_race_id"]))].add(x["horse_id"])
    # The source is already retained and checksum verified; retrieve only the exact IDs.
    if wanted:
        groups,meta=R.jumps_source_fields(source,set(wanted))
        groups,filled=R.jumps_fill_source_ids(groups,R.jumps_identity_index(active,groups))
        archives=T.V.archives(R.DATA,{k[0] for k in wanted})
        for slot,hids in sorted(wanted.items()):
            matches=[rid for rid,rr in meta.items() if (rr[0][1],T.venue(rr[0][2]),str(rr[0][10]))==slot]
            if len(matches)!=1:
                actions.append({"route":"V135","slot":slot,"status":"HELD_NONUNIQUE_SOURCE_RACE"});continue
            rid=matches[0];race,md=T.V.merge_values(meta[rid]);rows=[];conflict=False
            for variants in groups[rid].values():
                row,diffs=T.V.merge_values(variants)
                if diffs:conflict=True;break
                if T.V.st(row)[0]!="NR":rows.append(row)
            data=(race[:9],sorted(rows,key=lambda x:x[1]),race[9],race[10])
            if md or conflict or not T.valid_field(data):
                data,reasons=R.jumps_archive_exact(rid,groups,meta,archives)
            if not data or not T.valid_field(data) or not all(sum(T.E.exact(cards[h],T.V.aid(row)) for row in data[1])==1 for h in hids):
                actions.append({"route":"V135","slot":slot,"status":"HELD_FIELD_OR_IDENTITY"});continue
            for v in VIEWS:
                status=T.merge_field(R.DB/v/"candidate.sqlite",R.DB/v/"candidate-reference.csv",data)
                actions.append({"route":"EXACT_V135","view":v,"slot":slot,"status":status})
    # A richer source field may be available even when a peer's missing ID
    # prevents complete-field insertion. Only fill a blank feature after a
    # unique exact target identity, source slot and outcome match.
    for x in batch:
        if x["kind"]!="MISSING_REQUIRED_FEATURE" or not wanted:continue
        slot=(x["date"],T.venue(x["course"]),str(x["source_race_id"]))
        matches=[rid for rid,rr in meta.items() if (rr[0][1],T.venue(rr[0][2]),str(rr[0][10]))==slot]
        if len(matches)!=1:continue
        card=cards[x["horse_id"]];rid=matches[0]
        variants=T.A.source_field(groups,rid).get(T.V.n(card["horse"]),[])
        if not variants:continue
        row,diffs=T.V.merge_values(variants)
        if diffs or not T.E.exact(card,T.V.aid(row)) or T.V.st(row)[0] in ("UNKNOWN","NR"):continue
        v=x["view"];db=R.DB/v/"candidate.sqlite";refs=T.refmap(R.DB/v/"candidate-reference.csv")
        with sqlite3.connect(db) as c:
            found=[]
            for old in c.execute("select u.*,r.course from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and u.horse_name_norm=?",(x["date"],T.I.normname(card["horse"]))):
                oldrow=list(old[:23])
                if T.venue(old[23])==slot[1] and T.eligible_ref(refs.get(oldrow[0])) and T.E.exact(card,T.V.aid(oldrow)) and T.E.exact(T.V.aid(row),T.V.aid(oldrow)) and T.V.st(row)==T.V.st(oldrow):found.append(oldrow)
            if len(found)!=1:continue
            old=found[0];changed=[]
            for idx,col,feature in ((19,"rpr","rpr"),(20,"topspeed","ts"),(21,"race_comment","comment"),(22,"beaten","beaten")):
                if feature in x["fields"] and T.blank(old[idx]) and not T.blank(row[idx]):
                    c.execute("update historical_runs set "+col+"=? where race_id=? and runner_key=?",(row[idx],old[0],old[1]));changed.append(col)
            if changed:actions.append({"route":"EXACT_V135_FEATURE","view":v,"horse_id":x["horse_id"],"slot":slot,"fields":changed})
            assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
            c.commit()
    # Explicit reviewed result payloads, not arbitrary scraping or provider 401 loops.
    reviewed=[]
    for e in ev.get("fields",[]):
        if not any(t.get("date")==e.get("date") for t in batch):continue
        reviewed.append(T.external_field(e))
    # The documented licensed provider is tried once per exact date. Auth or rate-limit
    # failure disables that provider for this run; no repeated 401/403 loops.
    dates={t["date"] for t in batch if t.get("date") and t["date"]<R.PREV and t["kind"] in ("FORM_OR_IDENTITY","MISSING_SOURCE_START")}
    provider_state=T.read(R.W/"stage249-provider-state.json",{"attempted":[],"disabled":False})
    fresh=dates-set(provider_state["attempted"])
    if fresh and not provider_state["disabled"]:
        external,errors=T.fetch_external(fresh,{})
        provider_state["attempted"]=sorted(set(provider_state["attempted"])|fresh)
        provider_state["disabled"]=any(str(x.get("error")) in ("HTTP_401","HTTP_402","HTTP_403","HTTP_429","NO_CREDENTIAL") for x in errors)
        T.dump(R.W/"stage249-provider-state.json",provider_state)
        actions.extend({"route":"EXTERNAL_PROVIDER","status":"HELD_PROVIDER_ERROR",**x} for x in errors)
        reviewed.extend(r for day,rows in external.items() if day in fresh for r in rows)
    for result in reviewed:
        if not any(T.E.exact(c,h) for c in selected for h in result["runners"]):continue
        for v in VIEWS:
            actions.append({"view":v,"route":"REVIEWED_EXISTING_FIELD","date":result["date"],"status":T.repair_existing_verified_field(R.DB/v/"candidate.sqlite",R.DB/v/"candidate-reference.csv",result)})
    # Reviewed complete external field may identify a missing/incorrect
    # reference on a unique existing field. Keep substantive conflicts held.
    for result in reviewed:
        date=result.get("date");course=result.get("course")
        exp=T.states(result.get("runners",[]))
        if not exp or not T.rank_complete(exp):continue
        kind=T.V.n(result.get("type") or result.get("race_type")).lower()
        region=T.R.region(course)
        if region not in ("GB","IRELAND") or kind not in ("hurdle","chase","nhflat","flat","nationalhuntflat"):continue
        focus=[c for c in selected if T.V.n(c["horse"]) in exp]
        if not focus:continue
        for v in VIEWS:
            db=R.DB/v/"candidate.sqlite";ref=R.DB/v/"candidate-reference.csv"
            refs=T.refmap(ref);matches=[]
            with sqlite3.connect(db) as conn:
                for rid,co in conn.execute("select id,course from historical_races where race_date=?",(date,)):
                    if T.venue(co)!=T.venue(course):continue
                    full=T.get_full(conn,rid)
                    if not full:continue
                    race,rows=full;by={T.V.n(x[3]):x for x in rows if T.V.st(x)[0]!="NR"}
                    if len(by)!=len([x for x in rows if T.V.st(x)[0]!="NR"]) or {n:T.V.st(x) for n,x in by.items()}!=exp:continue
                    if T.V.n(race[3]).lower()!=kind:continue
                    if not all(T.E.exact(c,T.V.aid(by[T.V.n(c["horse"])])) and not T.V.conflict(c,T.V.aid(by[T.V.n(c["horse"])])) for c in focus):continue
                    matches.append((rid,race))
            if len(matches)!=1:continue
            rid,race=matches[0];old=refs.get(rid)
            if T.eligible_ref(old):continue
            if old and (old.get("date") not in ("",None,date) or (old.get("course") and T.venue(old["course"])!=T.venue(course)) or str(old.get("region_scope") or "").upper() not in ("",region,"UNKNOWN","UNCLASSIFIED")):continue
            title=(old or {}).get("race_name") or result.get("race_name")
            source_id=(old or {}).get("source_race_id") or result.get("external_verification",{}).get("source_race_id")
            if not title or not source_id:continue
            entry={**(old or {}),"stage2_race_id":rid,"date":date,"course":race[2],"race_type":race[3],"race_name":title,"region_scope":region,"source_race_id":source_id}
            if not T.eligible_ref(entry):continue
            if not old:
                cols,_=T.V.refs(ref);T.V.write_refs(ref,cols,[entry])
            else:
                tmp=ref.with_suffix(".stage249-tmp")
                with ref.open(encoding="utf-8-sig",newline="") as f,tmp.open("w",encoding="utf8",newline="") as o:
                    rd=csv.DictReader(f);wr=csv.DictWriter(o,fieldnames=rd.fieldnames);wr.writeheader()
                    for row in rd:wr.writerow({k:entry.get(k,"") for k in rd.fieldnames} if row["stage2_race_id"]==rid else row)
                tmp.replace(ref)
            assert T.eligible_ref(T.refmap(ref)[rid])
            actions.append({"route":"EXACT_REVIEWED_REFERENCE","view":v,"race_id":rid,"status":"REPAIRED"})
    return actions

def main():
    from scripts import stage248_form_hpr as R
    T=R.T
    manifest=R.restore();ev=R.evidence();registry=load_registry(R,ev)
    card=T.read(R.DATA/"racecards.json")
    stamp=D.datetime.fromisoformat(card["collected_at"].replace("Z","+00:00"))
    assert 0<=(T.now()-stamp).total_seconds()<3600,"STALE_CARD"
    active=[r for r in card["runners"] if r.get("date")==R.TARGET and T.active_runner(r)]
    assert active and len({str(x["horse_id"]) for x in active})==len(active),"DECLARATION_CENSUS"
    previous=T.grouped(T.read(R.DATA/"racecards-archive.json",{}).get("runners",[]),R.PREV)
    if not previous:previous=T.grouped(card["runners"],R.PREV)
    ov=T.overlap(active,previous)
    source=R.retained_kaggle_source()
    assert (R.W/"retained-kaggle"/"verified").read_text().endswith("/135"),"PINNED_V135_REQUIRED"
    # Audit through yesterday's complete cutoff. Same-day intake is a separate blocking dependency.
    reviewed_rules={str(k):list(v) for k,v in R.SATURDAY_RULES_REVIEW.items()}
    index=StrictIndex.source_index(T,source,active,R.PREV,135,R.DB/"stage249-monthly-source-index.json",reviewed_rules)
    required={"comment","rpr","ts","beaten"} # conservative until per-model feature policy is certified
    tasks,before,_,_=audit(R,active,ov,ev,index,required)
    T.dump(R.OUT/"initial-worklist.json",tasks)
    attempted=set();journal=[];current=tasks
    for _ in range(12):
        batch=next(batches(current,attempted),None)
        if not batch:break
        # Snapshot mutable history/ref files; a failed/negative batch is rolled back.
        save=R.W/"batch-rollback";save.mkdir(exist_ok=True)
        for v in VIEWS:
            (save/v).mkdir(exist_ok=True)
            for name in ("candidate.sqlite","candidate-reference.csv"):shutil.copy2(R.DB/v/name,save/v/name)
        try:
            actions=repair_batch(R,active,ov,ev,index,batch)
            integrity(R,manifest)
            after,counts,_,_=audit(R,active,ov,ev,index,required)
            oldkeys={(x["view"],key(x)) for x in current};newkeys={(x["view"],key(x)) for x in after}
            if newkeys-oldkeys:raise RuntimeError("NEW_GAPS_AFTER_BATCH")
            journal.append({"targets":batch,"actions":actions,"resolved":len(oldkeys-newkeys),"remaining":counts})
            current=after
        except (RuntimeError,AssertionError,ValueError,KeyError,OSError,sqlite3.Error) as exc:
            for v in VIEWS:
                for name in ("candidate.sqlite","candidate-reference.csv"):shutil.copy2(save/v/name,R.DB/v/name)
            journal.append({"targets":batch,"status":"ROLLED_BACK","reason":type(exc).__name__,"detail":str(exc)[:200]})
        finally:shutil.rmtree(save)
        attempted.update(key(x) for x in batch)
        T.dump(R.OUT/"batch-journal.json",journal)
    current,counts,reviews,monthly=audit(R,active,ov,ev,index,required)
    views=integrity(R,manifest)
    # Scope evidence is durable, but not a certificate for a different declaration or date.
    registry.update(scope=ev["scope"],fields=ev["fields"],aliases=ev["aliases"],rules={str(k):list(v) for k,v in R.SATURDAY_RULES_REVIEW.items() if v[0]<R.TARGET})
    T.dump(R.DB/"stage249-correction-registry.json",registry)
    for v in VIEWS:
        T.dump(R.OUT/(v+"-form-review.json"),reviews[v]);T.dump(R.OUT/(v+"-monthly-source-audit.json"),monthly[v])
    T.dump(R.OUT/"gap-worklist.json",current)
    status={"target":R.TARGET,"before":before,"after":counts,"remaining_tasks":len(current),
            "status":"EXTERNAL_REVIEW_REQUIRED" if current else "PRE_DAY_FORM_COMPLETE_INTAKE_REQUIRED",
            "monthly_source_audit":"ALL_RUNNERS_AUDITED_V135","active_runners":len(active),
            "previous_day_results_integrated":False,"score_ready":False,"production_changed":False,
            "hpr":"BLOCKED_PENDING_INTAKE_AND_FEATURE_POLICY","source_run":int(os.environ["CHAIN_SOURCE_RUN"])}
    T.dump(R.OUT/"summary.json",status)
    new={**manifest,"views":views,"candidate_hpr_sha256":T.sha(R.CAND) if R.CAND.is_file() else None,"production_changed":False}
    T.dump(R.DB/"manifest.json",new);T.dump(R.OUT/"checkpoint-manifest.json",new)
    print("STAGE249_READBACK",json.dumps(status),flush=True)

if __name__=="__main__":main()
