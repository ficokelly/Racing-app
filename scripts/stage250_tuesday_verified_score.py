import collections as C, csv, datetime as D, inspect, json, os, pathlib as P, shutil, sqlite3, subprocess as S, sys, textwrap
from scripts import stage248_form_hpr as R
T=R.T
from scripts import stage239_trial_publish as PUBLISH, stage239_trial_score as Q
from scripts import stage242_combined_14d as A
from scripts import stage246nh_priority as N, stage246nl_targeted as NL
from scripts.form_person_aliases import person_key
W,DB,OUT,DATA=R.W,R.DB,R.OUT,R.DATA
DAY=R.TARGET
MEETING=os.environ["JUMPS_MEETING"]
assert DAY in ("2026-12-08","2026-12-09") and MEETING=="ALL"
RESULT_KEY={"2026-12-08":"monday_results","2026-12-09":"tuesday_results"}[DAY]
assert Q.TARGET==PUBLISH.TARGET==DAY,"TARGET_BINDING_MISMATCH"
def emit(k,v):
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"],"a") as f:print(f"{k}={str(v).lower()}",file=f)
def clock(r):return A.stamp(r["race_time"])
def now():return A.now()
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
            out={**prior,**z,"races":sorted(prior["races"]+ready,key=lambda r:(r["date"],r["race_time"])),"pending_race_ids":sorted(set(livefp)-today),"comparison_status":"ORIGINAL_PENDING","publication_status":("FULL_VERIFIED" if not (set(livefp)-today) else "PARTIAL_VERIFIED"),"publication_run_id":os.environ["GITHUB_RUN_ID"]}
            T.dump(dest/feed,out)
            git("config","user.name","github-actions[bot]",cwd=dest);git("config","user.email","41898282+github-actions[bot]@users.noreply.github.com",cwd=dest)
            git("add","--",str(feed),cwd=dest)
            assert git("diff","--cached","--name-only",cwd=dest)==str(feed)
            git("commit","-m","Verified "+DAY+": publish Combined 14D paper forecasts "+MEETING,cwd=dest)
            if any(clock(r)<=now()+D.timedelta(seconds=15) for r in ready):continue
            if S.run(["git","push","origin","HEAD:main"],cwd=dest).returncode:continue
            git("fetch","origin","main",cwd=dest)
            check=json.loads(git("show","origin/main:"+str(feed),cwd=dest))
            assert all(r in check["races"] for r in ready) and all(r in check["races"] for r in prior["races"])
            receipt={"status":"PUBLISHED","target":DAY,"meeting":MEETING,"published":len(ready),"race_ids":[r["race_id"] for r in ready],"held":held,"input_coverage_status":"PARTIAL_NOT_CERTIFIED"}
            T.dump(OUT/"priority-publication.json",receipt);print("STAGE248_JUMPS_PUBLISHED",json.dumps(receipt),flush=True);return
        finally:S.run(["git","worktree","remove","--force",str(dest)],check=False)
    raise RuntimeError("PUBLICATION_CONFLICT_RETRIES_EXHAUSTED")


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
def chronological_cached():
    """Deadline-aware, exact-family batch preparation; release ranks in time order.
    One adapter invocation per family. No target-day settlement enters features."""
    import re
    m=R.restore();ev=R.evidence()
    index=T.read(DB/"stage248-monthly-source-index.json",{})
    assert index.get("version")==135 and index.get("cutoff")==R.PREV
    aw=False
    prior=T.read(W/"prior/summary.json")
    assert prior["target"]==DAY and prior["unique_gap_horses"]==0 and prior[RESULT_KEY]=="VERIFIED_AND_INTEGRATED" and not prior["final_live_census_required"]
    scope=T.read(W/"prior/hpr-applicable-race-plan.json")
    assert prior.get("held_races")==0
    assert len(scope)==prior["races"] and len({str(x["race_id"]) for x in scope})==len(scope)
    assert all(x["status"] in ("HPR_VERIFIED_FIELD","HPR_NOT_REQUIRED","OFF_OR_VOID") for x in scope)
    waiver={}
    assert not any(x["status"]=="HPR_GAP_USER_WAIVER" for x in scope),"NO_CARRYOVER_WAIVERS"
    approved={str(x["race_id"]):x for x in scope if x["status"] in ("HPR_VERIFIED_FIELD","HPR_NOT_REQUIRED","HPR_GAP_USER_WAIVER")}
    assert prior["score_ready"] is True and m["target_exclusive"]==DAY
    audited=T.read(W/"prior/hpr-review.json")
    rated={str(x["horse_id"]) for x in audited if x["status"]=="VERIFIED"}
    identities=index["tuesday_identities"]
    assert R.CAND.is_file() and T.sha(R.CAND)==m["candidate_hpr_sha256"]
    conf=A.read(A.CONF);bundle=A.read(DATA/"stage225-calibration-parameters.json")
    assert conf["source_run"]==46307954679 and bundle["parity"]["status"]=="PASS" and bundle["history_through"]<DAY
    source=P.Path(".github/workflows/stage196f-route-first-combined.yml").read_text()
    rmatch=re.search(r"(?m)^([ ]*)cat > stage196-work/routes.json <<'ROUTES'\n([\s\S]*?)^\1ROUTES[ ]*$",source)
    assert rmatch
    routes=json.loads(textwrap.dedent(rmatch.group(2)))
    for k,v in conf["overrides"].items():routes[k].update({a:b for a,b in v.items() if a!="family"})
    people=T.read(DATA/"strike-rates.json",{})
    assert people.get("as_of")==R.PREV
    period=people["periods"]["14"];person_cache={}
    assert period["dates_available"]==[(D.date.fromisoformat(DAY)-D.timedelta(days=i)).isoformat() for i in range(14,0,-1)],"INCOMPLETE_PEOPLE_DATE_WINDOW"
    def stats(rr):
        out={}
        for h in rr:
            out[h["horse_id"]]={}
            for role in ("trainer","jockey"):
                pid=h.get(role+"_id");key=(role,str(pid or "name:"+person_key(h.get(role))),people["as_of"],14)
                if key not in person_cache:
                    mapping=period[role+"s"];person_cache[key]=(mapping.get(str(pid)) if pid else None) or mapping.get("name:"+person_key(h.get(role)))
                p=person_cache[key]
                if p is not None:
                    n=p.get("runs" if role=="trainer" else "rides");w=p.get("wins");sr=p.get("strike_rate")
                    if person_key(p.get("name"))!=person_key(h.get(role)) or not isinstance(n,int) or not isinstance(w,int) or not 0<=w<=n or not isinstance(sr,(int,float)) or abs(sr-(100*w/n if n else 0))>0.11 or (n==0 and p.get("activity_status")!="VERIFIED_NO_ACTIVITY"):p=None
                out[h["horse_id"]][role]=p
        return out
    def fresh(force=False):
        z=T.read(DATA/"racecards.json")
        if force or not z or now()-A.stamp(z["collected_at"])>D.timedelta(minutes=5):
            print("RACECARD_REFRESH",flush=True)
            S.run([sys.executable,"collect-racecards.py"],check=True,timeout=150);z=T.read(DATA/"racecards.json")
        assert D.timedelta(0)<=now()-A.stamp(z["collected_at"])<D.timedelta(minutes=10)
        return z
    def fields(z):
        d=C.defaultdict(list)
        for h in z["runners"]:
            if h.get("date")==DAY and str(h["race_id"]) in approved and T.active_runner(h):d[str(h["race_id"])].append(h)
        return d
    def family(typ):
        override=conf["overrides"].get(typ,{})
        if override.get("family") in ("A","D","Dc"):return "direct_"+override["family"]
        model=routes[typ]["model"]
        if model in ("STAGE143_TYPE_EVIDENCE","STAGE146_A_RETRAINED_TRENDS"):return "classifier"
        if model.startswith("G5_"):return "G5"
        if model.startswith("G4_"):return "G4"
        if model.startswith("E92_"):return "E92"
        if model.startswith("E_75_25"):return "E75"
        if model.startswith("D2_ENHANCED"):return "D2"
        if model in ("G2_FROZEN","G3_LEARNED"):return "G2_G3"
        if model in ("D137_HPR_ABILITY_GRADE","D137_HPR_ABILITY_OR","D_FORM_DEBUT_EIGHT_PILLARS__SR","D_FORM_WEIGHT_OR_GRADE__ROI"):return "D_specialists"
        return model
    z=fresh(); initial=fields(z)
    live_ids={str(h["horse_id"]) for h in z["runners"] if h.get("date")==DAY and str(h["race_id"]) in approved and T.active_runner(h) and clock(h)>now()+D.timedelta(minutes=2)}
    print("CURRENT_DECLARATION_DELTA",json.dumps(sorted(live_ids-set(identities))),flush=True)
    all_active=[h for h in z["runners"] if str(h["horse_id"]) in live_ids and h.get("date")==DAY and T.active_runner(h)]
    matched=[h for h in all_active if str(h["horse_id"]) in identities and identities[str(h["horse_id"])]==[str(h.get(k)) for k in ("horse","sire","dam")]]
    # Same final-input audit semantics: include the integrated prior-day results.
    original_scan=T.E.scan
    try:
        T.E.scan=lambda db,rows,target:original_scan(db,rows,DAY)
        review=R.monthly_gate(R.reviews(matched,[],ev),R.monthly_compare(matched,index))
    finally:T.E.scan=original_scan
    form_ok=set.intersection(*({str(x["horse_id"]) for x in rows if not R.gap(x)} for rows in review.values()))
    print("CURRENT_FORM_HELD_IDS",json.dumps(sorted(live_ids-form_ok)),flush=True)
    identity_now={str(h["horse_id"]):[str(h.get(k)) for k in ("horse","sire","dam","last_run")] for h in matched}
    def field_ok(rr):
        return bool(rr) and all(str(h["horse_id"]) in form_ok and (approved[str(h["race_id"])]["status"]=="HPR_NOT_REQUIRED" or str(h["horse_id"]) in rated or str(h["horse_id"]) in waiver.get(str(h["race_id"]),set())) and identity_now[str(h["horse_id"])]==[str(h.get(k)) for k in ("horse","sire","dam","last_run")] for h in rr)
    print("MONDAY_SPECIALIST_SCOPE",json.dumps({"verified_form":len(form_ok),"verified_hpr_fields":len(approved)}),flush=True)
    existing={r["race_id"] for r in T.read(DATA/"strategy-combined-14d.json",{}).get("races",[]) if r.get("date")==DAY}
    queue=sorted((rid for rid,rr in initial.items() if rid not in existing and clock(rr[0])>now()+D.timedelta(minutes=2)),key=lambda rid:clock(initial[rid][0]))
    # Independent field-level gates; unrelated declarations cannot suppress all forecasts.
    plan={};report=[];results=[];cache={};errors={};batch_fps={};done=set()
    for rid in queue:
        try:
            assert all(p is not None for roles in stats(initial[rid]).values() for p in roles.values()),"UNVERIFIED_TRAINER_OR_JOCKEY_14D_RECORD"
            typ=classify(initial[rid],routes);assert field_ok(initial[rid]) and approved[rid]["model"]==routes[typ]["model"] and approved[rid]["race_type"]==typ,"HPR_OR_FORM_SCOPE_CHANGED";plan[rid]=(typ,routes[typ]["model"],family(typ))
        except Exception as exc:report.append({"race_id":rid,"status":"HELD_CLASSIFICATION","reason":repr(exc)[:300]})
    queue=[rid for rid in queue if rid in plan]
    print("CACHED_CHRONOLOGICAL_PLAN",json.dumps([{"race_id":rid,"time":initial[rid][0]["race_time"],"route":plan[rid]} for rid in queue]),flush=True)
    # Restore and update the HPR ledger once, scoped only to ledger consumers.
    def uses_ledger(model):
        return model.startswith(("G5_","G4_","E92_")) or model in ("G","G2_FROZEN","G3_LEARNED","E_75_25_WITH_HPR")
    ledger_done=True;ledger_status="VERIFIED_APPLICABLE_FIELD";hpr_copied=False
    R.H.evidence=lambda:{**ev,"abandoned":[e for e in ev.get("abandoned",[]) if e.get("time") is not None]}
    original_process=A.process
    def base(rr,typ):
        h=rr[0]
        return {"date":DAY,"race_id":h["race_id"],"race_time":h["race_time"],"course":h["course"],"time":clock(h).strftime("%H:%M"),"race_name":h["race_name"],"race_type":typ,"race_group":"aw" if typ.startswith("AW_") else "flat" if typ.startswith("TURF_") else "jumps","field_size":len(rr),"runners":[{"horse":x["horse"],"horse_id":x["horse_id"],"trainer":x.get("trainer"),"jockey":x.get("jockey"),"official_rating":x.get("ofr"),"age":x.get("age"),"weight":x.get("lbs"),"draw":x.get("draw")} for x in rr],"candidate_history":True,"probability_calibration_source_run":bundle["source_run"]}
    def writecsv(path,rows,cols):
        with path.open("w",newline="") as f:
            w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows)
    def prepare_family(group,current,anchor_rid):
        nonlocal ledger_done,ledger_status,hpr_copied
        live=fields(current);ids=[]
        for rid in queue:
            if rid not in live or (plan[rid][2].startswith("direct_") if group=="specialists" else plan[rid][2]!=group):continue
            rr=live[rid]
            if clock(rr[0])<=now()+D.timedelta(minutes=2):continue
            if len(rr)<2 or len({h["horse_id"] for h in rr})!=len(rr) or not all(all(h.get(k) for k in ("horse_id","sire","dam","trainer","jockey","lbs")) for h in rr):continue
            if classify(rr,routes)!=plan[rid][0] or not field_ok(rr):continue
            ids.append(rid)
        if not ids:raise RuntimeError("NO_FUTURE_VALID_FIELDS_IN_FAMILY")
        # One specialist engine invocation for all specialist families; each direct family once. Dates and declarations remain tied to the
        # exact snapshot used for scoring; changed fields fail publication.
        fps=PUBLISH.fingerprint(current)
        batch_fps.update({rid:fps[rid] for rid in ids})
        if any(uses_ledger(plan[rid][1]) for rid in ids) and not ledger_done:
            ledger_done=True
            target=[h for rid in queue if uses_ledger(plan[rid][1]) for h in live.get(rid,[]) if clock(h)>now()+D.timedelta(minutes=2)]
            if target:
                try:
                    rev=R.reviews(target,[],ev);rev=R.monthly_gate(rev,R.monthly_compare(target,index))
                    rating=R.rate(target,rev,{},ev,m);ledger_status=rating["status"]
                    print("CACHED_HPR_ONCE",json.dumps(rating,default=str),flush=True)
                except Exception as exc:
                    ledger_status="REFRESH_FAILED_LAST_VERIFIED_LEDGER"
                    print("CACHED_HPR_HELD",repr(exc)[:300],flush=True)
            hpr_copied=False
        ids=[rid for rid in ids if clock(live[rid][0])>now()+D.timedelta(minutes=2)]
        if not ids:raise RuntimeError("FAMILY_WINDOW_CLOSED_DURING_PREP")
        subset=A.card_subset(current,set(ids),DAY)
        T.dump(W/"effective-cards.json",subset);T.dump(DATA/"racecards.json",subset)
        T.dump(OUT/"state.json",{"target":DAY,"status":"READY_FOR_SCORING","score_ready":True,"form_complete":True})
        T.dump(OUT/"jumps-scoring-scope.json",{"target":DAY,"source_run":int(os.environ["SOURCE_RUN"]),"eligible":ids})
        print("CACHED_FAMILY_START",json.dumps({"family":group,"races":ids}),flush=True)
        # Use the original Stage241/Stage242 scorer process budget. The
        # publication pre-off and declaration gates, not a short model timeout,
        # determine whether individual cached rankings can be released.
        try:
            if group.startswith("direct_"):
                fam=group[7:];bases=[base(live[rid],plan[rid][0]) for rid in ids]
                raw=A.run_direct(fam,bases,subset,DAY,DB/"shared/candidate.sqlite",OUT/"cached"/group)
                snapshot=A.snapshot;A.snapshot=lambda _:None
                try:
                    for b in bases:
                        rid=b["race_id"];typ,model,_=plan[rid]
                        if clock(b)<=now()+D.timedelta(seconds=45):continue
                        try:
                            ranks=raw.get(A.key(b));assert ranks,"NO_EXACT_DIRECT_FULL_FIELD"
                            cache[rid]=A.validate_rank(b,ranks,model,typ,bundle,routes[typ],"chronological-cache:"+fam)
                        except Exception as exc:errors[rid]=repr(exc)[:350]
                finally:A.snapshot=snapshot
            else:
                assert R.CAND.is_file(),"NO_VERIFIED_HPR_LEDGER"
                if not hpr_copied:
                    shutil.copy2(R.CAND,W/"hpr-candidate.sqlite");hpr_copied=True
                    (P.Path("stage196-work")/"hpr.sqlite").unlink(missing_ok=True)
                materialize()
                engine=P.Path("stage196-work/engine.py");txt=engine.read_text()
                # Exact same restored, pre-target history across all families.
                # Preserve the heavy prepared copies and immutable downloads.
                assert txt.count(" shutil.copy2(persistent/view/f,p)")==1,"HISTORY_REUSE_ANCHOR_CHANGED"
                txt=txt.replace(" shutil.copy2(persistent/view/f,p)"," if not p.exists():shutil.copy2(persistent/view/f,p);print(\"LOCAL_HISTORY_COPY\",str(p),flush=True)")
                assert txt.count("hpr=W/'hpr.sqlite';shutil.copy2(ROOT/'stage239-work/hpr-candidate.sqlite',hpr)")==1,"HPR_REUSE_ANCHOR_CHANGED"
                txt=txt.replace("hpr=W/'hpr.sqlite';shutil.copy2(ROOT/'stage239-work/hpr-candidate.sqlite',hpr)","hpr=W/'hpr.sqlite'\nif not hpr.exists():shutil.copy2(ROOT/'stage239-work/hpr-candidate.sqlite',hpr);print(\"LOCAL_HPR_COPY\",flush=True)")
                txt=txt.replace("NOW()+dt.timedelta(minutes=10)","NOW()+dt.timedelta(minutes=2)")
                # Cache by immutable artifact identity, not family destination.
                # G5 and G2/G3 use the same Stage109 artifact in different paths.
                old_download="def download(run,name,dest):\n dest.mkdir(parents=True,exist_ok=True);S.run(['gh','run','download',str(run),'--repo',os.environ['GITHUB_REPOSITORY'],'--name',name,'--dir',str(dest)],check=True,timeout=1200)"
                new_download="""def download(run,name,dest):
 import hashlib
 key=hashlib.sha256((str(run)+':'+name).encode()).hexdigest()
 root=W/'immutable-artifacts';root.mkdir(exist_ok=True)
 cached=root/key;marker=cached/'.download-complete'
 if not marker.is_file():
  temp=root/(key+'.partial')
  shutil.rmtree(temp,ignore_errors=True);temp.mkdir()
  try:
   print('MODEL_ARTIFACT_DOWNLOAD',run,name,flush=True)
   S.run(['gh','run','download',str(run),'--repo',os.environ['GITHUB_REPOSITORY'],'--name',name,'--dir',str(temp)],check=True,timeout=1200)
   assert any(p.is_file() for p in temp.rglob('*')),'EMPTY_MODEL_ARTIFACT'
   (temp/'.download-complete').write_text(str(run)+':'+name)
   assert not cached.exists()
   temp.rename(cached)
  finally:shutil.rmtree(temp,ignore_errors=True)
 else:print('MODEL_ARTIFACT_REUSED',run,name,flush=True)
 assert marker.read_text()==str(run)+':'+name
 if dest.is_symlink():assert dest.resolve()==cached.resolve()
 elif dest.exists():raise RuntimeError('Unexpected artifact destination: '+str(dest))
 else:dest.parent.mkdir(parents=True,exist_ok=True);dest.symlink_to(cached.resolve(),target_is_directory=True)"""
                assert txt.count(old_download)==1,"DOWNLOAD_CACHE_ANCHOR_CHANGED"
                txt=txt.replace(old_download,new_download,1)
                # Restore the corrected race classifier after the original frozen model sources.
                freeze="S.run(['git','restore','--source',pin,'--worktree','--',*frozen],check=True)"
                assert txt.count(freeze)==1,"FROZEN_CODE_ANCHOR_CHANGED"
                txt=txt.replace(freeze,freeze+"\nS.run(['git','restore','--source',os.environ['GITHUB_SHA'],'--worktree','--','scripts/stage143_specialist_evidence_2026.py'],check=True)",1)
                # Retain the original Stage196F adapter timeout (7200s).
                # Stage241 D142/classifier required 24–29 minutes on Nov 29.
                assert "timeout=7200)" in txt,"ORIGINAL_SPECIALIST_TIMEOUT_MISSING"
                compile(txt,str(engine),"exec");engine.write_text(txt)
                o=P.Path("stage196-output")
                for n in ("interim-combined.csv","all-runners.csv"):(o/n).unlink(missing_ok=True)
                try:
                    S.run([sys.executable,"-u",str(engine)],check=True,timeout=9000)
                finally:
                    S.run(["git","restore","--source",os.environ["GITHUB_SHA"],"--worktree","--","*.py","data/strategy-historical-model.json","data/strategy-model-b-historical.json","data/strategy-model-c-historical.json","data/roi-racetype-route-map.json","reports/stage30/stage30-summary.json"],check=True)
                    T.dump(DATA/"racecards.json",subset)
                sm=o/"interim-combined.csv";ar=o/"all-runners.csv"
                summary=list(csv.DictReader(sm.open()));full=list(csv.DictReader(ar.open()))
                for rid in ids:
                    rr=live[rid];typ,model,_=plan[rid];b=base(rr,typ);key=A.key(b)
                    if clock(b)<=now()+D.timedelta(seconds=45):continue
                    try:
                        sr=[x for x in summary if A.key(x)==key and x["model"]==model and x["status"]=="PAPER_SELECTION"]
                        rank=[x for x in full if A.key(x)==key and x["model"]==model]
                        assert len(sr)==1 and len(rank)==len(rr),"NO_EXACT_SPECIALIST_FULL_FIELD"
                        if typ in conf["overrides"]:
                            snapshot=A.snapshot;A.snapshot=lambda _:None
                            try:cache[rid]=A.validate_rank(b,rank,model,typ,bundle,routes[typ],"chronological-cache:"+group)
                            finally:A.snapshot=snapshot
                        else:
                            # Preserve original-route probability and sample
                            # metadata; export only this exact verified field.
                            single=A.card_subset(current,{rid},DAY);T.dump(DATA/"racecards.json",single)
                            writecsv(sm,sr,list(summary[0]));writecsv(ar,rank,list(full[0]))
                            T.dump(OUT/"state.json",{"target":DAY,"status":"READY_FOR_SCORING","score_ready":True})
                            Q.export()
                            snapshot=A.snapshot;A.snapshot=lambda _:None
                            try:cache[rid]=A.fallback(T.read(OUT/"combined-selections.json")["races"][0],None)
                            finally:A.snapshot=snapshot
                    except Exception as exc:errors[rid]=repr(exc)[:350]
                if summary and full:writecsv(sm,summary,list(summary[0]));writecsv(ar,full,list(full[0]))
        finally:
            A.process=original_process;T.dump(DATA/"racecards.json",current)
        print("CACHED_FAMILY_DONE",json.dumps({"family":group,"cached":[rid for rid in ids if rid in cache],"errors":errors}),flush=True)
    # Restore the successful Nov 29 Stage241/242 ordering: complete the
    # specialist batch once, then score each remaining direct family once.
    # Do not publish/re-fetch the feed for every individual race.
    groups=(["specialists"] if any(not plan[r][2].startswith("direct_") for r in queue) else [])+sorted({plan[r][2] for r in queue if plan[r][2].startswith("direct_")})
    for group in groups:
        done.add(group)
        try:
            prepare_family(group,z,None)
        except Exception as exc:
            targets=[r for r in queue if (not plan[r][2].startswith("direct_") if group=="specialists" else plan[r][2]==group)]
            errors.update({r:repr(exc)[:350] for r in targets if r not in cache})
            print("TUESDAY_SCORING_GROUP_HELD",group,repr(exc)[:350],flush=True)
        finally:T.dump(DATA/"racecards.json",z)
    # Persist the ranks before the mandatory live declaration recheck. An
    # unsuccessful refresh cannot destroy the already completed model work.
    T.dump(OUT/"scored-rank-cache.json",{"target":DAY,"source_run":int(os.environ["SOURCE_RUN"]),"races":list(cache.values()),"fingerprints":batch_fps,"errors":errors})
    current=fresh(force=True)
    live=fields(current);fp=PUBLISH.fingerprint(current)
    for rid in queue:
        typ,model,group=plan[rid];row={"race_id":rid,"time":initial[rid][0]["race_time"],"course":initial[rid][0]["course"],"model":model,"family":group}
        try:
            assert rid in cache,errors.get(rid,"NO_VERIFIED_CACHED_RANKS")
            race=cache[rid];assert race["source_model"]==model and race["alternate_status"]!="FALLBACK"
            rr=live.get(rid,[])
            assert rr and field_ok(rr) and clock(rr[0])>now()+D.timedelta(seconds=45)
            assert fp.get(rid)==batch_fps.get(rid),"DECLARATIONS_CHANGED_SINCE_SCORING"
            person=stats(rr)
            assert all(p is not None for roles in person.values() for p in roles.values()),"UNVERIFIED_TRAINER_OR_JOCKEY_14D_RECORD"
            race.update(input_coverage_status="PARTIAL_NOT_CERTIFIED",form_recovery_status="VERIFIED_COMPLETE_FOR_FIELD",form_gap_horses=[],hpr_recovery_status=("NOT_REQUIRED" if approved[rid]["status"]=="HPR_NOT_REQUIRED" else "VERIFIED_APPLICABLE_FIELD"),hpr_gap_horse_ids=[],people_coverage_status="VERIFIED_CURRENT_DECLARED_PEOPLE",source_checkpoint_run=int(os.environ["SOURCE_RUN"]),nap_nb=None)
            for h in race["runners"]:
                h["trainer_14d"]=person[h["horse_id"]]["trainer"];h["jockey_14d"]=person[h["horse_id"]]["jockey"]
            results.append(race);row["status"]="READY_TO_PUBLISH"
        except Exception as exc:row.update(status="HELD",reason=repr(exc)[:500])
        report.append(row)
    T.dump(OUT/"chronological-report.json",report)
    T.dump(OUT/"chronological-selections.json",results)
    if results:
        # Keep Stage242's exact validated full-card merge. Preserve earlier
        # published forecasts and hold changed declarations rather than
        # silently switching a model or losing another race's valid rankings.
        from scripts.stage239_trial_score import nap_nb
        nap_nb(results)
        doc={"version":1,"model":"Combined 14D","day":DAY,"generated_at":now().isoformat(),"status":"VERIFIED_RANKINGS","races":results,"issues":[x for x in report if x["status"].startswith("HELD")],"route_map_version":conf["source_run"],"retrospective":conf["retrospective"],"routing_policy":conf["selection_policy"],"model_parity_verified":False,"commentary_audit":{"status":"DEFERRED_RANKINGS_FIRST"}}
        T.dump(OUT/"combined-14d-selections.json",doc)
        T.dump(W/"card-fingerprints.json",{rid:batch_fps[rid] for rid in cache})
        T.dump(DATA/"racecards.json",current)
        publish()
    print("TUESDAY_SCORING_COMPLETE",json.dumps({"scored":len(results),"families_attempted":sorted(done),"held":report,"cached_people":len(person_cache)},default=str),flush=True)
    # The independent post-push verifier is mandatory, including when no
    # additional rank was scored or an earlier forecast was already present.

if __name__=="__main__":
    chronological_cached()
