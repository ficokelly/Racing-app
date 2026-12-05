import collections as C, csv, datetime as D, inspect, json, os, pathlib as P, shutil, sqlite3, subprocess as S, sys, textwrap
from scripts import stage248_form_hpr as R
T=R.T
from scripts import stage239_trial_publish as PUBLISH, stage239_trial_score as Q
from scripts import stage242_combined_14d as A
from scripts import stage246nh_priority as N, stage246nl_targeted as NL
W,DB,OUT,DATA=R.W,R.DB,R.OUT,R.DATA
DAY=R.TARGET
MEETING=os.environ["JUMPS_MEETING"]
assert DAY=="2026-12-05" and MEETING=="ALL"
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
            out={**prior,**z,"races":sorted(prior["races"]+ready,key=lambda r:(r["date"],r["race_time"])),"pending_race_ids":sorted(set(livefp)-today),"comparison_status":"ORIGINAL_PENDING","publication_status":"PARTIAL_VERIFIED","publication_run_id":os.environ["GITHUB_RUN_ID"]}
            T.dump(dest/feed,out)
            git("config","user.name","github-actions[bot]",cwd=dest);git("config","user.email","41898282+github-actions[bot]@users.noreply.github.com",cwd=dest)
            git("add","--",str(feed),cwd=dest)
            assert git("diff","--cached","--name-only",cwd=dest)==str(feed)
            git("commit","-m","Stage248 Saturday: publish verified-form non-ledger Combined 14D paper forecasts "+MEETING,cwd=dest)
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

def run():
    import re
    m=R.restore();ev=R.evidence()
    assert m["target_exclusive"]==DAY
    prior=T.read(W/"prior/summary.json")
    assert prior["target"]==DAY and prior["unique_gap_horses"]==0 and prior["friday_results"]=="VERIFIED_AND_INTEGRATED" and not prior["final_live_census_required"]
    friday=T.read(DB/"stage248-friday-merge-readback.json")
    assert friday["integration_complete"] and friday["verified_result_fields"]==37 and not friday["unresolved_overlap_count"]
    index=T.read(DB/"stage248-monthly-source-index.json")
    assert index["version"]==135 and index["cutoff"]==R.PREV
    identities=index["saturday_identities"]
    audits={v:{str(x["horse_id"]):x for x in T.read(W/"prior"/(v+"-monthly-source-audit.json"))} for v in T.VIEWS}
    assert all(len(a)==prior["active_runners"]==448 for a in audits.values())
    assert all(not x.get("unresolved_identity_or_scope_rows") for a in audits.values() for x in a.values())
    conf=A.read(A.CONF);bundle=A.read(DATA/"stage225-calibration-parameters.json")
    assert conf["source_run"]==46307954679 and bundle["parity"]["status"]=="PASS" and bundle["history_through"]<DAY
    source=P.Path(".github/workflows/stage196f-route-first-combined.yml").read_text()
    match=re.search(r"(?m)^([ ]*)cat > stage196-work/routes.json <<'ROUTES'\n([\s\S]*?)^\1ROUTES[ ]*$",source)
    assert match
    routes=json.loads(textwrap.dedent(match.group(2)))
    for k,v in conf["overrides"].items():routes[k].update({a:b for a,b in v.items() if a!="family"})
    people=T.read(DATA/"strike-rates.json",{})
    assert people.get("as_of")==R.PREV
    period=people["periods"]["14"]
    assert period["dates_available"]==[(D.date.fromisoformat(DAY)-D.timedelta(days=i)).isoformat() for i in range(14,0,-1)]
    def stats(h,role):
        pid=h.get(role+"_id");mp=period[role+"s"];p=mp.get(str(pid)) if pid else None
        if p is None:p=mp.get("name:"+A.norm(h.get(role)))
        if not p:return None
        if A.norm(p.get("name"))!=A.norm(h.get(role)):return None
        n=p.get("runs" if role=="trainer" else "rides");w=p.get("wins");sr=p.get("strike_rate")
        if not isinstance(n,int) or not isinstance(w,int) or not 0<=w<=n or sr is None:return None
        if abs(sr-(100*w/n if n else 0))>0.11:return None
        return p
    def fresh():
        # Never retry a failed collection. A later family may use a freshly
        # published card, or make one new collection only if necessary.
        z=T.read(DATA/"racecards.json")
        if not z or now()-A.stamp(z["collected_at"])>D.timedelta(minutes=5):
            S.run([sys.executable,"collect-racecards.py"],check=True,timeout=150);z=T.read(DATA/"racecards.json")
        assert D.timedelta(0)<=now()-A.stamp(z["collected_at"])<D.timedelta(minutes=10),"STALE_CARD"
        return z
    def fields(z):
        d=C.defaultdict(list)
        for h in z["runners"]:
            if h.get("date")==DAY and T.active_runner(h):d[str(h["race_id"])].append(h)
        return d
    def verified_field(rr):
        for h in rr:
            hid=str(h["horse_id"])
            assert hid in identities and identities[hid]==[str(h.get(k)) for k in ("horse","sire","dam")],"DECLARATION_DELTA_NEEDS_FORM_AUDIT"
            assert all(hid in a and T.V.n(a[hid]["horse"])==T.V.n(h["horse"]) for a in audits.values()),"MISSING_PRIOR_RUNNER_AUDIT"
        assert all(str(h["horse_id"]) in approved and audited_current[str(h["horse_id"])]==[str(h.get(k)) for k in ("horse","sire","dam","last_run")] for h in rr),"CURRENT_FORM_GATE_FAILED_OR_CHANGED"
        assert not any(str(h.get("race_status") or "").lower() in ("finished","resulted","final","completed","abandoned","cancelled","void") for h in rr),"OFF_OR_VOID"
    z=fresh(); initial=fields(z)
    current_active=[h for rr in initial.values() for h in rr]
    matched=[h for h in current_active if str(h["horse_id"]) in identities and identities[str(h["horse_id"])]==[str(h.get(k)) for k in ("horse","sire","dam")]]
    assert len({str(h["horse_id"]) for h in matched})==len(matched)
    review=R.monthly_gate(R.reviews(matched,[],ev),R.monthly_compare(matched,index))
    assert all(len(a)==len(matched) for a in review.values())
    approved=set.intersection(*({str(x["horse_id"]) for x in rows if not R.gap(x)} for rows in review.values()))
    audited_current={str(h["horse_id"]):[str(h.get(k)) for k in ("horse","sire","dam","last_run")] for h in matched}
    print("SATURDAY_CURRENT_FORM",json.dumps({"active":len(current_active),"verified":len(approved),"new_or_changed":len(current_active)-len(matched),"gaps":len(matched)-len(approved)}),flush=True)
    existing={r["race_id"] for r in T.read(DATA/"strategy-combined-14d.json",{}).get("races",[]) if r.get("date")==DAY}
    queue=sorted(initial,key=lambda rid:clock(initial[rid][0]))
    plan={};report=[];results=[];cache={};fps={};done=set()
    for rid in queue:
        rr=initial[rid];row={"race_id":rid,"time":rr[0]["race_time"],"course":rr[0]["course"]}
        try:
            if rid in existing:row["status"]="ALREADY_PUBLISHED"
            elif clock(rr[0])<=now()+D.timedelta(minutes=2):row["status"]="OFF_OR_TOO_CLOSE"
            else:
                typ=classify(rr,routes);spec=conf["overrides"].get(typ,{})
                model=routes[typ]["model"];fam=spec.get("family")
                row.update(race_type=typ,model=model,family=fam)
                if fam not in ("A","D","Dc") or spec.get("model")!=model:
                    row["status"]="HELD_OTHER_APPROVED_ADAPTER_REQUIRES_DEPENDENCY_REVIEW"
                else:
                    verified_field(rr);plan[rid]=(typ,model,fam);row["status"]="READY_DIRECT"
        except Exception as e:row.update(status="HELD",reason=repr(e)[:350])
        report.append(row)
    T.dump(OUT/"saturday-race-plan.json",report)
    print("SATURDAY_PLAN",json.dumps(report),flush=True)
    byrow={r["race_id"]:r for r in report}
    def base(rr,typ):
        h=rr[0]
        return {"date":DAY,"race_id":h["race_id"],"race_time":h["race_time"],"course":h["course"],"time":clock(h).strftime("%H:%M"),"race_name":h["race_name"],"race_type":typ,"race_group":"aw" if "AW" in h["course"] else "jumps","field_size":len(rr),"runners":[{"horse":x["horse"],"horse_id":x["horse_id"],"trainer":x.get("trainer"),"jockey":x.get("jockey"),"official_rating":x.get("ofr"),"age":x.get("age"),"weight":x.get("lbs"),"draw":x.get("draw")} for x in rr],"candidate_history":True,"probability_calibration_source_run":bundle["source_run"]}
    def prepare_family(fam,current):
        live=fields(current);ids=[]
        for rid in queue:
            if rid not in plan or plan[rid][2]!=fam or rid not in live:continue
            rr=live[rid]
            if clock(rr[0])<=now()+D.timedelta(minutes=2):continue
            try:
                assert classify(rr,routes)==plan[rid][0];verified_field(rr)
                assert len(rr)>=2 and len({h["horse_id"] for h in rr})==len(rr)
                ids.append(rid)
            except Exception as e:byrow[rid].update(status="HELD",reason=repr(e)[:350])
        if not ids:return
        finger=PUBLISH.fingerprint(current);fps.update({rid:finger[rid] for rid in ids})
        bases=[base(live[rid],plan[rid][0]) for rid in ids]
        original=A.process
        def bounded(args,log,timeout=5400):return original(args,log,timeout=min(timeout,720))
        A.process=bounded
        try:
            # The direct adapters read only the verified pre-target shared
            # history; no HPR candidate is copied into their inputs.
            raw=A.run_direct(fam,bases,current,DAY,DB/"shared/candidate.sqlite",W/"direct"/fam)
            snapshot=A.snapshot;A.snapshot=lambda _:None
            try:
                for b in bases:
                    rid=b["race_id"];typ,model,_=plan[rid]
                    try:
                        assert clock(b)>now()+D.timedelta(seconds=45)
                        ranks=raw.get(A.key(b));assert ranks,"NO_EXACT_DIRECT_FULL_FIELD"
                        cache[rid]=A.validate_rank(b,ranks,model,typ,bundle,conf["overrides"][typ],"saturday-verified-form:"+fam)
                    except Exception as e:byrow[rid].update(status="HELD",reason=repr(e)[:350])
            finally:A.snapshot=snapshot
        finally:A.process=original;T.dump(DATA/"racecards.json",current)
        print("SATURDAY_DIRECT_FAMILY",fam,"cached",len(cache),flush=True)
    for rid in queue:
        if rid not in plan:continue
        row=byrow[rid];typ,model,fam=plan[rid]
        try:
            current=fresh()
            if fam not in done:
                done.add(fam)
                try:prepare_family(fam,current)
                except S.SubprocessError as e:
                    # No retry of an adapter or its upstream access in this run.
                    for k,v in plan.items():
                        if v[2]==fam:byrow[k].update(status="HELD",reason=repr(e)[:300])
                except Exception as e:
                    for k,v in plan.items():
                        if v[2]==fam:byrow[k].update(status="HELD",reason=repr(e)[:300])
            assert rid in cache,"NO_VERIFIED_CACHED_RANKS"
            current=fresh();rr=fields(current).get(rid,[])
            assert rr and clock(rr[0])>now()+D.timedelta(seconds=45)
            assert PUBLISH.fingerprint(current).get(rid)==fps[rid],"DECLARATIONS_CHANGED"
            race=cache[rid]
            assert race["source_model"]==model and race["alternate_status"]=="APPLIED"
            byid={h["horse_id"]:h for h in rr}
            missing=0
            for h in race["runners"]:
                x=byid[h["horse_id"]]
                for role in ("trainer","jockey"):
                    h[role+"_14d"]=stats(x,role);missing+=h[role+"_14d"] is None
            race.update(input_coverage_status="PARTIAL_NOT_CERTIFIED",form_recovery_status="VERIFIED_COMPLETE_FOR_FIELD",hpr_recovery_status="NOT_REQUIRED_BY_DIRECT_ADAPTER",people_coverage_status="VERIFIED_ARITHMETIC_PARTIAL_SOURCE_COVERAGE",people_missing_runner_roles=missing,source_checkpoint_run=int(os.environ["SOURCE_RUN"]),nap_nb=None)
            doc={"version":1,"model":"Combined 14D","day":DAY,"generated_at":now().isoformat(),"status":"PARTIAL_VERIFIED","races":[race],"issues":[],"route_map_version":conf["source_run"],"retrospective":conf["retrospective"],"routing_policy":conf["selection_policy"],"model_parity_verified":False,"commentary_audit":{"status":"DEFERRED_RANKINGS_FIRST"}}
            T.dump(OUT/"combined-14d-selections.json",doc)
            T.dump(W/"card-fingerprints.json",{rid:fps[rid]})
            T.dump(DATA/"racecards.json",current)
            (OUT/"priority-publication.json").unlink(missing_ok=True)
            publish();receipt=T.read(OUT/"priority-publication.json",{})
            row["status"]="PUBLISHED" if rid in receipt.get("race_ids",[]) else "HELD_OR_ALREADY_PUBLISHED"
            row["publication"]=receipt
            if row["status"]=="PUBLISHED":results.append(race)
        except Exception as e:
            row.update(status="HELD",reason=repr(e)[:350])
            # Stop after a failed declaration provider attempt; don't repeat
            # an authorization or rate-limit failure for each subsequent race.
            if isinstance(e,S.SubprocessError):
                for k in queue:
                    if byrow[k]["status"]=="READY_DIRECT":byrow[k].update(status="HELD",reason="DECLARATION_REFRESH_FAILED")
                break
        finally:
            T.dump(OUT/"saturday-race-plan.json",report)
            print("SATURDAY_RACE_END",json.dumps(row,default=str),flush=True)
    T.dump(OUT/"saturday-direct-selections.json",results)
    print("SATURDAY_DIRECT_COMPLETE",json.dumps({"published":len(results),"coverage":C.Counter(r["status"] for r in report),"people_source_coverage":period.get("coverage_guard")},default=str),flush=True)
if __name__=="__main__":
    run()
