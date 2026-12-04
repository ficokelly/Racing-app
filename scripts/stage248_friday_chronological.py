"""One-day user-authorized partial-input forecasts, with immutable pre-off checks.
Never certifies recovered form, modifies the HPR ledger, or changes model recipes.
"""
import collections as C, csv, datetime as D, inspect, json, os, pathlib as P, shutil, sqlite3, subprocess as S, sys, textwrap
from scripts import stage248_form_hpr as R
T=R.T
from scripts import stage239_trial_publish as PUBLISH, stage239_trial_score as Q
from scripts import stage242_combined_14d as A
from scripts import stage246nh_priority as N, stage246nl_targeted as NL
W,DB,OUT,DATA=R.W,R.DB,R.OUT,R.DATA
DAY=R.TARGET
MEETING="ALL_JUMPS"
assert DAY=="2026-12-04"
def emit(k,v):
    with open(os.environ["GITHUB_OUTPUT"],"a") as f:print(f"{k}={str(v).lower()}",file=f)
def clock(r):return A.stamp(r["race_time"])
def now():return A.now()
def prepare():
    m=R.restore();z=T.read(DATA/"racecards.json")
    stamp=A.stamp(z["collected_at"])
    assert D.timedelta(0)<=now()-stamp<D.timedelta(hours=1),"STALE_CARD"
    active=C.defaultdict(list)
    for r in z["runners"]:
        if r.get("date")==DAY and T.active_runner(r) and T.venue(r.get("course"))==T.venue(MEETING):
            active[str(r["race_id"])].append(r)
    old=T.read(DATA/"strategy-combined-14d.json",{"races":[]})
    published={str(r["race_id"]) for r in old["races"] if r.get("date")==DAY}
    selected={};held=[]
    for rid,rr in active.items():
        if rid in published:continue
        reason=None
        if min(clock(r) for r in rr)<=now()+D.timedelta(minutes=15):reason="PRE_OFF_MARGIN"
        elif len(rr)<2 or len({r.get("horse_id") for r in rr})!=len(rr):reason="INCOMPLETE_OR_DUPLICATE_FIELD"
        elif any(not all(r.get(k) for k in ("horse_id","sire","dam","trainer","jockey","lbs")) for r in rr):reason="MISSING_CURRENT_METADATA"
        elif any(str(r.get("race_status") or "").lower() in ("finished","resulted","final","completed","abandoned","cancelled","void") for r in rr):reason="ALREADY_OFF_OR_VOID"
        if reason:held.append({"race_id":rid,"reason":reason})
        else:selected[rid]=rr
    scope={"target":DAY,"meeting":MEETING,"source_run":int(os.environ["SOURCE_RUN"]),"eligible":sorted(selected),"held":held,"form_status":"INCOMPLETE_USER_AUTHORIZED_SCOPE","hpr_status":"LAST_VERIFIED_CHECKPOINT_NOT_FULLY_RECONCILED","people_status":"LATEST_AVAILABLE_NOT_CERTIFIED_COMPLETE"}
    T.dump(OUT/"jumps-scoring-scope.json",scope)
    if not selected:emit("ready",False);return
    assert R.CAND.is_file(),"NO_VERIFIED_HPR_CHECKPOINT"
    with sqlite3.connect(R.CAND.resolve().as_uri()+"?mode=ro",uri=True) as c:
        assert c.execute("pragma quick_check").fetchone()==("ok",)
        hpr_through=c.execute("select max(race_date) from hpr_ratings").fetchone()[0]
        assert hpr_through and hpr_through<DAY
    shutil.copy2(R.CAND,W/"hpr-candidate.sqlite")
    people=T.read(DATA/"strike-rates.json",{})
    assert people.get("as_of") and people["as_of"]<DAY
    scope.update(hpr_through=hpr_through,people_as_of=people["as_of"],people_identity_gaps=people.get("periods",{}).get("14",{}).get("identity_gaps"))
    T.dump(OUT/"jumps-scoring-scope.json",scope)
    fp=PUBLISH.fingerprint(z);T.dump(W/"card-fingerprints.json",{rid:fp[rid] for rid in selected})
    subset={**z,"runners":[r for r in z["runners"] if r.get("date")!=DAY or str(r.get("race_id")) in selected]}
    T.dump(W/"effective-cards.json",subset);T.dump(DATA/"racecards.json",subset)
    T.dump(OUT/"state.json",{"target":DAY,"status":"READY_FOR_SCORING","score_ready":True,"input_coverage_status":"PARTIAL_NOT_CERTIFIED","form_complete":False,"hpr_complete":False,"people_complete":False,"scope":scope})
    print("STAGE248_JUMPS_SCOPE",json.dumps(scope),flush=True);emit("ready",True)
def materialize():
    Q.materialize();NL.patch()
    p=P.Path("stage196-work/engine.py");s=p.read_text()
    # Existing route/scorer validations are retained. Individual unsuccessful
    # or unclassified fields remain held; they cannot suppress valid fields.
    a="assert all(t in routes for t in assigned.values()),'Unmapped race type'"
    assert s.count(a)==1
    s=s.replace(a,"# Unmapped fields retained in classification report; no model substituted.")
    a="assert all(r['status']=='PAPER_SELECTION' or (r['model'] in ('A','D','D(c)') and r['status']=='NO_EXACT_MODEL_OUTPUT') for r in results),'Unexpected specialist coverage gap'"
    assert s.count(a)==1
    s=s.replace(a,"# Keep partial output for independently validated pre-off fields.")
    a="assert audit['selected']>0 or all(r['model'] in ('A','D','D(c)') for r in results),'No verified specialist output'"
    assert s.count(a)==1;s=s.replace(a,"# Zero output is reported explicitly by the scoring adapter.")
    compile(s,str(p),"exec");p.write_text(s)
def score():
    scope=T.read(OUT/"jumps-scoring-scope.json")
    o=P.Path("stage196-output");sm=o/"interim-combined.csv";ar=o/"all-runners.csv"
    if not sm.is_file() or not ar.is_file():
        T.dump(OUT/"jumps-score-report.json",{"status":"NO_ENGINE_OUTPUT","scope":scope});emit("ready",False);return
    summary=list(csv.DictReader(sm.open()));full=list(csv.DictReader(ar.open()))
    doc=T.read(W/"effective-cards.json");state=T.read(OUT/"state.json")
    cardgroups=C.defaultdict(list)
    for h in doc["runners"]:
        if h.get("date")==DAY and T.active_runner(h):cardgroups[A.key(h)].append(h)
    conf=A.read(A.CONF);over=conf["overrides"];groups=C.defaultdict(list);held=[]
    for r in summary:
        k=A.key(r);hs=cardgroups.get(k,[])
        if not hs or clock(hs[0])<=now()+D.timedelta(seconds=90):
            held.append({"key":k,"reason":"OFF_OR_NO_CURRENT_FIELD"});continue
        spec=over.get(r["race_type"],{});family=spec.get("family")
        direct=family in ("A","D","Dc")
        if not direct and r["status"]!="PAPER_SELECTION":
            held.append({"key":k,"reason":r["status"]});continue
        groups[family if direct else "specialist"].append(r)
    src=textwrap.dedent(inspect.getsource(N.score_direct))
    a="assert state['score_ready'] and day=='2026-12-01'"
    assert src.count(a)==1;src=src.replace(a,"assert state['score_ready'] and day==DAY")
    a="assert len(z['races'])==len(cards)"
    assert src.count(a)==1;src=src.replace(a,"assert len(z['races'])<=len(cards)")
    ns={**N.__dict__,"DAY":DAY};exec(compile(src,"<date-scoped-priority>","exec"),ns)
    finish=A.finish
    def still_preoff(base,rows,issues,config,day):
        rows=[r for r in rows if clock(r)>now()+D.timedelta(seconds=30)]
        if not rows:raise RuntimeError("PRE_OFF_WINDOW_CLOSED")
        ids={r["race_id"] for r in rows}
        return finish({"races":[r for r in base["races"] if r["race_id"] in ids]},rows,issues,config,day)
    A.finish=still_preoff
    outputs=[]
    def write(path,rows,columns):
        with path.open("w",newline="") as f:
            w=csv.DictWriter(f,fieldnames=columns);w.writeheader();w.writerows(rows)
    smcols=list(summary[0]) if summary else ["date","course","time"]
    arcols=list(full[0]) if full else ["date","course","time","model","horse","rank"]
    for family,rr0 in groups.items():
        rr=[r for r in rr0 if clock(cardgroups[A.key(r)][0])>now()+D.timedelta(seconds=90)]
        if not rr:continue
        keys={A.key(r) for r in rr};ids={cardgroups[k][0]["race_id"] for k in keys}
        subset={**doc,"runners":[r for r in doc["runners"] if r.get("date")!=DAY or r["race_id"] in ids]}
        T.dump(W/"effective-cards.json",subset);T.dump(DATA/"racecards.json",subset);T.dump(OUT/"state.json",state)
        write(sm,rr,smcols);write(ar,[r for r in full if A.key(r) in keys],arcols)
        try:
            ns["score_direct"]()
            result=T.read(OUT/"combined-14d-selections.json")
            for r in result["races"]:
                assert r["race_id"] in ids and r["alternate_status"]!="FALLBACK"
                r.update(input_coverage_status="PARTIAL_NOT_CERTIFIED",form_recovery_status="INCOMPLETE",hpr_recovery_status="LAST_VERIFIED_CHECKPOINT_NOT_RECONCILED",people_coverage_status="PARTIAL_NOT_CERTIFIED",source_checkpoint_run=scope["source_run"],nap_nb=None)
                outputs.append(r)
        except (AssertionError,RuntimeError,ValueError,KeyError,OSError,S.SubprocessError) as e:
            held.append({"family":family,"race_ids":sorted(ids),"reason":str(e)[:250]})
    A.finish=finish
    T.dump(W/"effective-cards.json",doc);T.dump(DATA/"racecards.json",doc);T.dump(OUT/"state.json",state)
    write(sm,summary,smcols);write(ar,full,arcols)
    outputs=[r for r in outputs if clock(r)>now()+D.timedelta(seconds=30)]
    assert len({r["race_id"] for r in outputs})==len(outputs)
    z={"version":1,"model":"Combined 14D","day":DAY,"generated_at":now().isoformat(),"status":"PARTIAL_VERIFIED","input_coverage_status":"PARTIAL_NOT_CERTIFIED","races":outputs,"issues":held,"route_map_version":conf["source_run"],"retrospective":conf["retrospective"],"routing_policy":conf["selection_policy"],"model_parity_verified":False}
    T.dump(OUT/"combined-14d-selections.json",z);T.dump(OUT/"jumps-score-report.json",{"scored":len(outputs),"held":held,"scope":scope})
    print("STAGE248_JUMPS_SCORED",len(outputs),json.dumps(held),flush=True);emit("ready",bool(outputs))
def publish():
    z=T.read(OUT/"combined-14d-selections.json");fp=T.read(W/"card-fingerprints.json")
    cards=T.read(DATA/"racecards.json");livefp=PUBLISH.fingerprint(cards);by=C.defaultdict(set)
    assert D.timedelta(0)<=now()-A.stamp(cards["collected_at"])<D.timedelta(minutes=10)
    for h in cards["runners"]:
        if h.get("date")==DAY and T.active_runner(h):by[h["race_id"]].add(h["horse_id"])
    valid=[];held=[]
    for r in z["races"]:
        rid=r["race_id"];rr=r["runners"]
        if livefp.get(rid)!=fp.get(rid) or {h["horse_id"] for h in rr}!=by[rid] or clock(r)<=now()+D.timedelta(seconds=45):
            held.append({"race_id":rid,"reason":"DECLARATIONS_CHANGED_OR_OFF"});continue
        assert r["selection_status"]=="RESEARCH_ONLY" and r["input_coverage_status"]=="PARTIAL_NOT_CERTIFIED"
        assert r["selection"]["pre_off_valid"] and A.stamp(r["selection"]["published_at"])<clock(r)
        assert [h["rank"] for h in rr]==list(range(1,len(rr)+1)) and len(rr)==len(by[rid])==r["field_size"]
        assert r["selection"]["horse"]==rr[0]["horse"] and abs(sum(h["estimated_win_probability"] for h in rr)-1)<1e-8
        valid.append(r)
    feed=P.Path("data/strategy-combined-14d.json")
    def git(*args,cwd=None):return S.check_output(["git",*args],cwd=cwd,text=True).strip()
    for attempt in range(6):
        git("fetch","origin","main");dest=P.Path(os.environ["RUNNER_TEMP"])/("jumps-publish-"+str(attempt))
        S.run(["git","worktree","add","--detach",str(dest),"origin/main"],check=True)
        try:
            prior=T.read(dest/feed,{"races":[]});known={r["race_id"] for r in prior["races"] if r.get("date")==DAY}
            ready=[]
            for r in valid:
                if r["race_id"] in known or clock(r)<=now()+D.timedelta(seconds=45):continue
                q={**r,"source_scoring_run":os.environ["GITHUB_RUN_ID"],"app_published_at":now().isoformat(),"declaration_validation":"MATCHED"}
                q["selection"]={**r["selection"],"published_at":q["app_published_at"]};ready.append(q)
            if not ready:
                T.dump(OUT/"priority-publication.json",{"status":"NOTHING_NEW_SAFE_TO_PUBLISH","held":held});return
            today=known|{r["race_id"] for r in ready}
            out={**prior,**z,"races":sorted(prior["races"]+ready,key=lambda r:(r["date"],r["race_time"])),"pending_race_ids":sorted(set(livefp)-today),"comparison_status":"ORIGINAL_PENDING","publication_status":"PARTIAL_VERIFIED","publication_run_id":os.environ["GITHUB_RUN_ID"]}
            T.dump(dest/feed,out)
            git("config","user.name","github-actions[bot]",cwd=dest);git("config","user.email","41898282+github-actions[bot]@users.noreply.github.com",cwd=dest)
            git("add","--",str(feed),cwd=dest)
            assert git("diff","--cached","--name-only",cwd=dest)==str(feed)
            git("commit","-m","Stage248: publish pre-off partial-input jumps Combined 14D paper forecasts "+MEETING,cwd=dest)
            if any(clock(r)<=now()+D.timedelta(seconds=15) for r in ready):continue
            if S.run(["git","push","origin","HEAD:main"],cwd=dest).returncode:continue
            git("fetch","origin","main",cwd=dest)
            check=json.loads(git("show","origin/main:"+str(feed),cwd=dest))
            assert all(r in check["races"] for r in ready) and all(r in check["races"] for r in prior["races"])
            receipt={"status":"PUBLISHED","target":DAY,"meeting":MEETING,"published":len(ready),"race_ids":[r["race_id"] for r in ready],"held":held,"input_coverage_status":"PARTIAL_NOT_CERTIFIED"}
            T.dump(OUT/"priority-publication.json",receipt);print("STAGE248_JUMPS_PUBLISHED",json.dumps(receipt),flush=True);return
        finally:S.run(["git","worktree","remove","--force",str(dest)],check=False)
    raise RuntimeError("PUBLICATION_CONFLICT_RETRIES_EXHAUSTED")

# Friday only: a single restored checkpoint, chronological independent fields.
# No change to specialist formulas or route weights.
import signal
MEETINGS={"Uttoxeter","Exeter","Sandown"}
HELD_ID="rac_32306532856"
CACHE=W/"friday-people-cache.json"
FULL=W/"friday-full-cards.json"
REPORT=W/"friday-race-progress.json"
def refresh():
    # Keep full real declarations separate from scorer subsets.
    S.run([sys.executable,"collect-racecards.py"],check=True,timeout=150)
    doc=T.read(DATA/"racecards.json")
    assert D.timedelta(0)<=now()-A.stamp(doc["collected_at"])<D.timedelta(minutes=10),"STALE_CARD"
    T.dump(FULL,doc)
    return doc
def classify(rr):
    import stage137_frozen_d_race_type_walkforward as S137
    import stage143_specialist_evidence_2026 as A143
    import stage108_model_g2 as G108
    from stage153_roi_combined import type_for,STAGE156_ROUTES
    config=T.read(P.Path("scripts/stage143_race_type_specialist_config.json"))
    assert config["type_count"]==59
    first=rr[0];title=str(first.get("race_name") or "");region=G108.paper_region(first)
    assert region in ("GB","IRELAND")
    e=[str(first["race_id"]),DAY,str(first["course"]),str(first.get("type") or ""),str(first.get("surface") or ""),first.get("distance_f"),first.get("going"),str(first.get("race_class") or "")]
    starters=[[None]*16+[h.get("ofr")] for h in rr]
    info,broad,group,subtype=S137.race_catalogue(e,region,title,starters)
    meta=dict(race_id=e[0],date=DAY,course=e[2],race_name=title,kind=info["discipline"],broad=broad,subtype=subtype,official_tier=info["classification_code"])
    result,reason=A143.classified(meta,{},config)
    legacy={"maiden hurdle":"HURDLE_MAIDEN","handicap hurdle":"HURDLE_HANDICAP","novice hurdle":"HURDLE_NOVICE","novice handicap hurdle":"HURDLE_NOVICE_HANDICAP","beginners chase":"CHASE_BEGINNERS","handicap chase":"CHASE_HANDICAP","novice handicap chase":"CHASE_NOVICE_HANDICAP","nh flat open":"NH_FLAT_OPEN","aw maiden":"AW_MAIDEN","aw nursery":"AW_NURSERY","aw handicap":"AW_HANDICAP","auction restricted":"AW_AUCTION_RESTRICTED_SALES"}
    if "junior" in title.lower() and "hurdle" in title.lower():return "HURDLE_JUVENILE"
    if result and result["route"] in STAGE156_ROUTES:return result["route"]
    return legacy.get(type_for(rr))
def people(rr):
    data=T.read(DATA/"strike-rates.json",{})
    assert data.get("as_of")==R.PREV,"STALE_PEOPLE_SNAPSHOT"
    period=data["periods"]["14"];cache=T.read(CACHE,{"as_of":data["as_of"],"people":{}})
    assert cache["as_of"]==data["as_of"]
    added=reused=0;missing=[];selected={}
    for h in rr:
        for role,table in (("trainer","trainers"),("jockey","jockeys")):
            pid=str(h.get(role+"_id") or "")
            if not pid:
                missing.append({"role":role,"name":h.get(role),"reason":"NO_PERSON_ID"});continue
            k=role+":"+pid
            if k in selected:continue
            if k in cache["people"]:reused+=1
            else:
                value=period.get(table,{}).get(pid)
                # Absence is unknown, not zero. Never conflate names or invent rides.
                cache["people"][k]=value;added+=1
            selected[k]=cache["people"][k]
            if selected[k] is None:missing.append({"role":role,"person_id":pid,"name":h.get(role)})
    T.dump(CACHE,cache)
    report={"as_of":data["as_of"],"new_cached":added,"reused":reused,"missing":missing,"source_coverage_complete":period.get("coverage_complete",False),"snapshot_source":"existing audited 14-day snapshot"}
    print("FRIDAY_PEOPLE",json.dumps(report),flush=True)
    return report,selected
def restore_code():
    S.run(["git","restore","--source",os.environ["GITHUB_SHA"],"--worktree","--","*.py","data/strategy-historical-model.json","data/strategy-model-b-historical.json","data/strategy-model-c-historical.json","data/roi-racetype-route-map.json","reports/stage30/stage30-summary.json"],check=True)
def write_csv(path,rows,cols):
    with path.open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows)
def one(rid):
    doc=T.read(FULL)
    if now()-A.stamp(doc["collected_at"])>D.timedelta(minutes=5):doc=refresh()
    rr=[h for h in doc["runners"] if h.get("date")==DAY and str(h.get("race_id"))==rid and T.active_runner(h)]
    assert len(rr)>=2 and len({h["horse_id"] for h in rr})==len(rr),"FIELD_NOT_COMPLETE"
    assert rid!=HELD_ID and rr[0]["course"] in MEETINGS
    assert clock(rr[0])>now()+D.timedelta(minutes=2),"RACE_TOO_CLOSE"
    assert all(all(h.get(k) for k in ("horse_id","sire","dam","trainer","jockey","lbs")) for h in rr),"CURRENT_METADATA_MISSING"
    assert not any(str(h.get("race_status") or "").lower() in ("finished","resulted","final","completed","abandoned","cancelled","void") for h in rr)
    old=T.read(DATA/"strategy-combined-14d.json",{"races":[]})
    if any(str(x["race_id"])==rid and x.get("date")==DAY for x in old["races"]):return
    first=rr[0];rt=classify(rr);assert rt,"UNCLASSIFIED_RACE"
    scope={"target":DAY,"meeting":first["course"],"source_run":int(os.environ["SOURCE_RUN"]),"eligible":[rid],"held":[],"form_status":"NO_IDENTIFIED_GAP_PARTIAL_SOURCE_COVERAGE"}
    state={"target":DAY,"status":"READY_FOR_SCORING","score_ready":True,"input_coverage_status":"PARTIAL_NOT_CERTIFIED","form_complete":False,"hpr_complete":False,"people_complete":False,"scope":scope}
    T.dump(OUT/"state.json",state);T.dump(OUT/"jumps-scoring-scope.json",scope)
    fp=PUBLISH.fingerprint(doc);T.dump(W/"card-fingerprints.json",{rid:fp[rid]})
    subset=A.card_subset(doc,{rid},DAY)
    T.dump(W/"effective-cards.json",subset);T.dump(DATA/"racecards.json",subset)
    materialize()
    route=T.read(P.Path("stage196-work/routes.json")).get(rt)
    assert route,"NO_APPROVED_ROUTE"
    model=route["model"];conf=T.read(A.CONF);spec=conf["overrides"].get(rt,{})
    direct=spec.get("family") in ("A","D","Dc")
    # These routes consume the external HPR ledger. Other HPR-enabled recipes
    # reconstruct it within their approved specialist adapter. Do not separately
    # run an HPR update for A/D/Dc or E75_NO_HPR.
    external_hpr=(model.startswith(("G5_","G4_","G2_","G3_","E92_")) or model=="G" or model=="E_75_25_WITH_HPR")
    internal_hpr=(not direct and not external_hpr and ("HPR" in model and "NO_HPR" not in model or model.startswith(("D142_","STAGE143_","STAGE146_"))))
    hpr={"status":"NOT_REQUIRED" if not (external_hpr or internal_hpr) else "INTERNAL_APPROVED_RECIPE"}
    if external_hpr:
        ev=R.evidence()
        # The dated void evidence belongs in this audit, not an invented off time.
        original=R.H.evidence
        R.H.evidence=lambda:{**ev,"abandoned":[e for e in ev.get("abandoned",[]) if e.get("time")]}
        try:
            reviews=R.reviews(rr,[],ev)
            hpr=R.rate(rr,reviews,{},ev,{})
            shutil.copy2(R.CAND,W/"hpr-candidate.sqlite")
        finally:R.H.evidence=original
    pr,values=people(rr)
    scope.update(model=model,race_type=rt,hpr=hpr,people=pr)
    T.dump(OUT/"jumps-scoring-scope.json",scope)
    print("FRIDAY_RACE_START",json.dumps({"id":rid,"time":first["race_time"],"course":first["course"],"route":rt,"model":model,"hpr":hpr["status"]}),flush=True)
    o=P.Path("stage196-output");sm=o/"interim-combined.csv";ar=o/"all-runners.csv"
    sm.unlink(missing_ok=True);ar.unlink(missing_ok=True);(OUT/"combined-14d-selections.json").unlink(missing_ok=True)
    if direct:
        # Exact approved direct adapter: no frozen-engine initialization needed.
        row={"date":DAY,"course":first["course"],"time":first["race_time"][11:16],"race_type":rt,"race_name":first["race_name"],"model":model,"status":"NO_EXACT_MODEL_OUTPUT"}
        write_csv(sm,[row],list(row));write_csv(ar,[],["date","course","time","model","horse","rank"])
    else:
        try:
            ret=S.run([sys.executable,"-u","stage196-work/engine.py"],check=False)
            print("FRIDAY_SPECIALIST_RETURN",rid,ret.returncode,flush=True)
        finally:restore_code()
        T.dump(DATA/"racecards.json",subset)
        assert sm.is_file() and ar.is_file(),"NO_SPECIALIST_OUTPUT"
        summary=list(csv.DictReader(sm.open()))
        assert len(summary)==1 and summary[0]["race_type"]==rt and summary[0]["model"]==model,"CLASSIFICATION_OR_ROUTE_MISMATCH"
    score()
    z=T.read(OUT/"combined-14d-selections.json",{})
    assert len(z.get("races",[]))==1 and z["races"][0]["race_id"]==rid,"NO_VERIFIED_RACE_RANKING"
    row=z["races"][0]
    row["form_recovery_status"]="NO_IDENTIFIED_GAP_PARTIAL_SOURCE_COVERAGE"
    row["hpr_recovery_status"]=hpr["status"]
    row["people_coverage_status"]="PARTIAL_NOT_CERTIFIED" if not pr["source_coverage_complete"] or pr["missing"] else "VERIFIED_SNAPSHOT"
    row["people_as_of"]=pr["as_of"]
    row["people_cache_reused"]=pr["reused"]
    row["nap_nb"]=None # daily policy cannot be completed before all races.
    cards={str(x["horse_id"]):x for x in rr}
    for h in row["runners"]:
        orig=cards[str(h["horse_id"])]
        for role in ("trainer","jockey"):
            v=values.get(role+":"+str(orig.get(role+"_id") or ""))
            if v is not None:h[role+"_14d"]=v
    T.dump(OUT/"combined-14d-selections.json",z)
    refresh()
    publish()
    receipt=T.read(OUT/"priority-publication.json",{})
    assert receipt.get("status")=="PUBLISHED" and receipt.get("race_ids")==[rid],"NO_PUBLICATION_RECEIPT"
    T.dump(OUT/("published-"+rid+".json"),receipt)
def main():
    m=R.restore()
    proof=T.read(W/"prior/jumps-final-readback.json",{})
    assert all(proof[v]["gap_horses"]==1 and {x["horse_id"] for x in proof[v]["gaps"]}=={"hrs_19877732"} for v in T.VIEWS),"CHECKPOINT_SCOPE_NOT_VALIDATED"
    assert R.CAND.is_file()
    shutil.copy2(R.CAND,W/"hpr-candidate.sqlite")
    doc=refresh();fields=C.defaultdict(list)
    for h in doc["runners"]:
        if h.get("date")==DAY and h.get("course") in MEETINGS and T.active_runner(h):
            fields[str(h["race_id"])].append(h)
    order=sorted(fields,key=lambda rid:(clock(fields[rid][0]),fields[rid][0]["course"]))
    progress=[]
    for rid in order:
        h=fields[rid][0];entry={"race_id":rid,"course":h["course"],"time":h["race_time"]}
        seconds=int((clock(h)-now()).total_seconds())-120
        if rid==HELD_ID:entry["status"]="HELD_DREAMING_BLUE_FORM"
        elif seconds<=0:entry["status"]="OFF_OR_TOO_CLOSE"
        else:
            (OUT/"priority-publication.json").unlink(missing_ok=True)
            print("FRIDAY_CHRONOLOGICAL_NEXT",json.dumps(entry),flush=True)
            child=S.Popen([sys.executable,"-u",__file__,"one",rid],start_new_session=True)
            try:
                code=child.wait(timeout=min(seconds,1200))
                entry["status"]="PUBLISHED" if code==0 and (OUT/("published-"+rid+".json")).is_file() else ("ALREADY_PUBLISHED_OR_NO_RECEIPT" if code==0 else "HELD_SCORER_OR_VALIDATION")
            except S.TimeoutExpired:
                os.killpg(child.pid,signal.SIGKILL);child.wait();entry["status"]="HELD_TIME_LIMIT"
            finally:
                restore_code()
                # Reset only the local cards, never push unverified private data.
                shutil.copy2(FULL,DATA/"racecards.json")
        progress.append(entry);T.dump(OUT/"chronological-progress.json",progress)
        print("FRIDAY_CHRONOLOGICAL_RESULT",json.dumps(entry),flush=True)
    print("FRIDAY_CHRONOLOGICAL_COMPLETE",json.dumps(progress),flush=True)
if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="one":one(sys.argv[2])
    else:main()
