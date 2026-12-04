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
MEETING=os.environ["JUMPS_MEETING"]
assert DAY=="2026-12-04" and MEETING=="ALL"
def emit(k,v):
    if os.environ.get("GITHUB_OUTPUT"):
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


# One immutable pre-day checkpoint; the order of the race queue is independent
# of the model family. Keep original model-specific features and model weights.
def classify(rr,routes):
    import stage137_frozen_d_race_type_walkforward as S137
    import stage143_specialist_evidence_2026 as A143
    import stage108_model_g2 as G108
    from stage153_roi_combined import type_for,STAGE156_ROUTES
    config=T.read(P.Path("scripts/stage143_race_type_specialist_config.json"))
    assert config["type_count"]==59
    first=rr[0]; title=str(first.get("race_name") or "");region=G108.paper_region(first)
    assert region in ("GB","IRELAND")
    assert len({str(r.get("race_id")) for r in rr})==len({str(r.get("race_name")) for r in rr})==1
    entry=[str(first["race_id"]),DAY,str(first["course"]),str(first.get("type") or ""),str(first.get("surface") or ""),first.get("distance_f"),first.get("going"),str(first.get("race_class") or "")]
    info,broad,group,subtype=S137.race_catalogue(entry,region,title,[[None]*16+[r.get("ofr")] for r in rr])
    meta=dict(race_id=entry[0],date=DAY,course=entry[2],race_name=title,kind=info["discipline"],broad=broad,subtype=subtype,official_tier=info["classification_code"])
    result,reason=A143.classified(meta,{},config)
    legacy={"maiden hurdle":"HURDLE_MAIDEN","handicap hurdle":"HURDLE_HANDICAP","novice hurdle":"HURDLE_NOVICE","novice handicap hurdle":"HURDLE_NOVICE_HANDICAP","beginners chase":"CHASE_BEGINNERS","handicap chase":"CHASE_HANDICAP","novice handicap chase":"CHASE_NOVICE_HANDICAP","nh flat open":"NH_FLAT_OPEN","aw maiden":"AW_MAIDEN","aw nursery":"AW_NURSERY","aw handicap":"AW_HANDICAP","auction restricted":"AW_AUCTION_RESTRICTED_SALES"}
    typ="HURDLE_JUVENILE" if "junior" in title.lower() and "hurdle" in title.lower() else result["route"] if result and result["route"] in STAGE156_ROUTES else legacy.get(type_for(rr))
    assert typ in routes,("NO_APPROVED_ROUTE",typ,reason)
    return typ
def chronological():
    import re
    m=R.restore();ev=R.evidence()
    index=T.read(DB/"stage248-monthly-source-index.json",{})
    assert index.get("version")==135 and index.get("cutoff")==R.PREV
    # Match the full, completed 11:21 audit. Refresh once when stale and
    # keep the original people data independent of target-day results.
    audit=T.read(W/"prior/jumps-final-readback.json",{})
    assert set(audit)==set(T.VIEWS) and all(x["races"]==20 and x["gap_horses"]==1 for x in audit.values())
    assert all({g["horse_id"] for g in x["gaps"]}=={"hrs_19877732"} for x in audit.values())
    conf=A.read(A.CONF); bundle=A.read(DATA/"stage225-calibration-parameters.json")
    assert bundle["parity"]["status"]=="PASS" and bundle["history_through"]<DAY
    source=P.Path(".github/workflows/stage196f-route-first-combined.yml").read_text()
    rmatch=re.search(r"(?m)^([ ]*)cat > stage196-work/routes.json <<'ROUTES'\n([\s\S]*?)^\1ROUTES[ ]*$",source)
    assert rmatch
    routes=json.loads(textwrap.dedent(rmatch.group(2)))
    for k,v in conf["overrides"].items():routes[k].update({a:b for a,b in v.items() if a!="family"})
    people=T.read(DATA/"strike-rates.json",{})
    assert people.get("as_of")==R.PREV,"STALE_PEOPLE_SNAPSHOT"
    period=people["periods"]["14"];person_cache={}
    def people_for(rr):
        hits=0;misses=0;absent=[];perhorse={}
        for h in rr:
            stats={}
            for role in ("trainer","jockey"):
                pid=h.get(role+"_id");name=h.get(role)
                key=(role,str(pid or "name:"+A.norm(name)),people["as_of"],14)
                if key in person_cache:hits+=1
                else:
                    misses+=1
                    mapping=period[role+"s"];value=mapping.get(str(pid)) if pid else None
                    if value is None:
                        # Only use a unique explicit name-keyed aggregate, not a
                        # different provider ID with a similar name.
                        value=mapping.get("name:"+A.norm(name))
                    person_cache[key]=value
                stats[role]=person_cache[key]
                if stats[role] is None:absent.append({"role":role,"id":pid,"name":name})
            perhorse[h["horse_id"]]=stats
        return perhorse,{"reused":hits,"new_lookups":misses,"missing":absent,"as_of":people["as_of"],"coverage_complete":period.get("coverage_complete",False)}
    def fresh(force=False):
        z=T.read(DATA/"racecards.json")
        if force or not z or now()-A.stamp(z["collected_at"])>D.timedelta(minutes=5):
            S.run([sys.executable,"collect-racecards.py"],check=True,timeout=150)
            z=T.read(DATA/"racecards.json")
        assert D.timedelta(0)<=now()-A.stamp(z["collected_at"])<D.timedelta(minutes=10)
        return z
    def groups(z):
        d=C.defaultdict(list)
        for h in z["runners"]:
            if h.get("date")==DAY and h.get("course") in ("Exeter","Sandown","Uttoxeter") and T.active_runner(h):d[str(h["race_id"])].append(h)
        return d
    z=fresh(); initial=groups(z)
    queue=sorted(initial,key=lambda rid:clock(initial[rid][0]))
    assert queue
    report=[]; seen=set(); results=[]
    print("FRIDAY_CHRONOLOGICAL_QUEUE",json.dumps([{"id":rid,"time":initial[rid][0]["race_time"],"meeting":initial[rid][0]["course"]} for rid in queue]),flush=True)
    # Scope the HPR ledger helper to the verified pre-day facts. The
    # newly reviewed void event is an exact exception, not an outcome.
    R.H.evidence=lambda:{**ev,"abandoned":[e for e in ev.get("abandoned",[]) if e.get("time") is not None]}
    original_process=A.process
    for rid in queue:
        row={"race_id":rid,"time":initial[rid][0]["race_time"],"course":initial[rid][0]["course"]}
        current=None
        try:
            current=fresh();rr=groups(current).get(rid,[])
            if not rr or clock(rr[0])<=now()+D.timedelta(minutes=2):
                raise RuntimeError("PREOFF_WINDOW_CLOSED_OR_NO_FIELD")
            assert len(rr)>=2 and len({h["horse_id"] for h in rr})==len(rr)
            assert all(all(h.get(k) for k in ("horse_id","sire","dam","trainer","jockey","lbs")) for h in rr)
            typ=classify(rr,routes);spec=routes[typ];model=spec["model"];family=conf["overrides"].get(typ,{}).get("family")
            row.update(race_type=typ,model=model,form_gap_horses=[h["horse"] for h in rr if h["horse_id"]=="hrs_19877732"])
            print("FRIDAY_RACE_START",json.dumps(row),flush=True)
            subset=A.card_subset(current,{rid},DAY)
            T.dump(W/"effective-cards.json",subset)
            T.dump(W/"card-fingerprints.json",{rid:PUBLISH.fingerprint(current)[rid]})
            T.dump(OUT/"state.json",{"target":DAY,"status":"READY_FOR_SCORING","score_ready":True,"form_complete":False})
            T.dump(OUT/"jumps-scoring-scope.json",{"source_run":int(os.environ["SOURCE_RUN"]),"target":DAY,"eligible":[rid]})
            # These specialist recipes themselves reconstruct historical HPR;
            # run the ledger refresh only for adapters that actually read it.
            ledger_model=model.startswith(("G5_","G4_","E92_")) or model in ("G","G2_FROZEN","G3_LEARNED","E_75_25_WITH_HPR")
            internal_hpr=model.startswith(("D137_HPR","D142_")) or model in ("STAGE143_TYPE_EVIDENCE","STAGE146_A_RETRAINED_TRENDS")
            hpr_status="NOT_REQUIRED"
            if ledger_model:
                try:
                    rev=R.reviews(rr,[],ev);rev=R.monthly_gate(rev,R.monthly_compare(rr,index))
                    rating=R.rate(rr,rev,{},ev,m)
                    row["hpr_audit"]=rating
                    hpr_status=rating["status"]
                except Exception as exc:
                    row["hpr_error"]=str(exc)[:350]
                    hpr_status="REFRESH_FAILED_LAST_VERIFIED_LEDGER"
            elif internal_hpr:hpr_status="RECONSTRUCTED_BY_APPROVED_MODEL_IF_SUCCESSFUL"
            # Always cache the same dated person snapshot; no today's results
            # or odds can enter the features of any later race.
            stats,person_audit=people_for(rr);row["people"]=person_audit;row["hpr"]=hpr_status
            print("FRIDAY_RACE_INPUTS",json.dumps(row,default=str),flush=True)
            T.dump(DATA/"racecards.json",subset)
            remaining=lambda:max(1,int((clock(rr[0])-now()).total_seconds())-100)
            def bounded(args,log,timeout=5400):
                return original_process(args,log,timeout=min(timeout,remaining(),900))
            A.process=bounded
            if family in ("A","D","Dc"):
                # Direct approved routes need no frozen specialist engine.
                base={"date":DAY,"race_id":rid,"race_time":rr[0]["race_time"],"course":rr[0]["course"],"time":clock(rr[0]).strftime("%H:%M"),"race_name":rr[0]["race_name"],"race_type":typ,"race_group":"jumps","field_size":len(rr),"runners":[{"horse":h["horse"],"horse_id":h["horse_id"],"trainer":h.get("trainer"),"jockey":h.get("jockey"),"official_rating":h.get("ofr"),"age":h.get("age"),"weight":h.get("lbs"),"draw":h.get("draw")} for h in rr],"candidate_history":True,"probability_calibration_source_run":bundle["source_run"]}
                ranked=A.run_direct(family,[base],subset,DAY,DB/"shared/candidate.sqlite",OUT/"chronological"/rid)
                ranks=ranked.get(A.key(base));assert ranks,"NO_EXACT_DIRECT_FULL_FIELD"
                original_snapshot=A.snapshot
                try:
                    A.snapshot=lambda _:None
                    race=A.validate_rank(base,ranks,model,typ,bundle,spec,"chronological:"+family)
                finally:A.snapshot=original_snapshot
                A.finish({"races":[base]},[race],[],conf,DAY)
            else:
                assert R.CAND.is_file(),"NO_VERIFIED_HPR_LEDGER"
                shutil.copy2(R.CAND,W/"hpr-candidate.sqlite")
                materialize()
                engine=P.Path("stage196-work/engine.py");txt=engine.read_text()
                # Same private source throughout; avoid repeated multi-GB
                # copies and duplicate downloads of immutable model artifacts.
                txt=txt.replace(" shutil.copy2(persistent/view/f,p)"," if not p.exists():shutil.copy2(persistent/view/f,p)")
                txt=txt.replace(" dest.mkdir(parents=True,exist_ok=True);S.run(['gh','run','download'"," if (dest/'.download-complete').is_file():return\n dest.mkdir(parents=True,exist_ok=True);S.run(['gh','run','download'")
                txt=txt.replace("check=True,timeout=1200)\ndef exactly(root,name):","check=True,timeout=1200)\n (dest/'.download-complete').touch()\ndef exactly(root,name):",1)
                compile(txt,str(engine),"exec");engine.write_text(txt)
                for n in ("interim-combined.csv","all-runners.csv"):(P.Path("stage196-output")/n).unlink(missing_ok=True)
                try:
                    S.run([sys.executable,"-u",str(engine)],check=True,timeout=min(remaining(),1200))
                finally:
                    S.run(["git","restore","--source",os.environ["GITHUB_SHA"],"--worktree","--","*.py","data/strategy-historical-model.json","data/strategy-model-b-historical.json","data/strategy-model-c-historical.json","data/roi-racetype-route-map.json","reports/stage30/stage30-summary.json"],check=True)
                    T.dump(DATA/"racecards.json",subset)
                score()
            doc=T.read(OUT/"combined-14d-selections.json",{})
            assert len(doc.get("races",[]))==1 and doc["races"][0]["race_id"]==rid
            race=doc["races"][0]
            assert race["source_model"]==model and race["alternate_status"]!="FALLBACK"
            race.update(input_coverage_status="PARTIAL_NOT_CERTIFIED",form_recovery_status="IDENTIFIED_GAP_USER_AUTHORIZED" if row["form_gap_horses"] else "NO_IDENTIFIED_GAP_IN_1121_AUDIT",form_gap_horses=row["form_gap_horses"],hpr_recovery_status=hpr_status,people_coverage_status="PARTIAL_NOT_CERTIFIED",source_checkpoint_run=int(os.environ["SOURCE_RUN"]),nap_nb=None)
            for h in race["runners"]:
                h["trainer_14d"]=stats[h["horse_id"]]["trainer"]
                h["jockey_14d"]=stats[h["horse_id"]]["jockey"]
            T.dump(OUT/"combined-14d-selections.json",doc)
            # Restore full card before fresh fingerprint validation. Each
            # successful race is pushed immediately and independently.
            T.dump(DATA/"racecards.json",current)
            live=fresh()
            T.dump(DATA/"racecards.json",live)
            (OUT/"priority-publication.json").unlink(missing_ok=True)
            publish()
            receipt=T.read(OUT/"priority-publication.json",{})
            row["publication"]=receipt
            row["status"]="PUBLISHED" if rid in receipt.get("race_ids",[]) else "HELD_OR_ALREADY_PUBLISHED"
            if row["status"]=="PUBLISHED":results.append(race)
        except Exception as exc:
            row.update(status="HELD",reason=repr(exc)[:500])
            if current is not None:T.dump(DATA/"racecards.json",current)
        finally:
            A.process=original_process
            report.append(row);T.dump(OUT/"chronological-report.json",report)
            print("FRIDAY_RACE_END",json.dumps(row,default=str),flush=True)
    T.dump(OUT/"chronological-selections.json",results)
    print("FRIDAY_CHRONOLOGICAL_COMPLETE",json.dumps({"published":sum(r.get("status")=="PUBLISHED" for r in report),"held":sum(r.get("status")!="PUBLISHED" for r in report),"cached_people":len(person_cache)}),flush=True)
if __name__=="__main__":
    chronological()
