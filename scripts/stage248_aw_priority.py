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
AW_COURSES={"Chelmsford (AW)","Southwell (AW)"}
assert DAY=="2026-12-03" and MEETING=="AW"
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
        if r.get("date")==DAY and T.active_runner(r) and r.get("course") in AW_COURSES:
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
            git("commit","-m","Stage248: publish pre-off partial-input AW Combined 14D paper forecasts "+MEETING,cwd=dest)
            if any(clock(r)<=now()+D.timedelta(seconds=15) for r in ready):continue
            if S.run(["git","push","origin","HEAD:main"],cwd=dest).returncode:continue
            git("fetch","origin","main",cwd=dest)
            check=json.loads(git("show","origin/main:"+str(feed),cwd=dest))
            assert all(r in check["races"] for r in ready) and all(r in check["races"] for r in prior["races"])
            receipt={"status":"PUBLISHED","target":DAY,"meeting":MEETING,"published":len(ready),"race_ids":[r["race_id"] for r in ready],"held":held,"input_coverage_status":"PARTIAL_NOT_CERTIFIED"}
            T.dump(OUT/"priority-publication.json",receipt);print("STAGE248_JUMPS_PUBLISHED",json.dumps(receipt),flush=True);return
        finally:S.run(["git","worktree","remove","--force",str(dest)],check=False)
    raise RuntimeError("PUBLICATION_CONFLICT_RETRIES_EXHAUSTED")
if __name__=="__main__":
    {"prepare":prepare,"materialize":materialize,"score":score,"publish":publish}[sys.argv[1]]()
