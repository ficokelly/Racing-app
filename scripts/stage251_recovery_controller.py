"""Date-scoped, fail-closed Wednesday recovery controller.
Only small verified receipts are read here; heavy databases stay with workers.
No result, HPR, person or publication gate is inferred from a green workflow.
"""
import argparse, base64, datetime as D, hashlib, json, os, pathlib as P, re, subprocess as S, tempfile
from zoneinfo import ZoneInfo
TARGET="2026-12-09"
RESULT_DAY="2026-12-08"
START=D.datetime(2026,12,8,10,tzinfo=ZoneInfo("Europe/Dublin"))
STOP=D.datetime(2026,12,9,11,tzinfo=ZoneInfo("Europe/Dublin"))
AUDIT="stage251-wednesday-form-audit"
SESSION="stage250-recovery-session"
FINAL="stage251-wednesday-final-inputs"
PEOPLE="stage251-verified-people"
SCORE="stage251-wednesday-verified-score"
PREFLIGHT="stage251-preflight"
INTAKE="stage248-incremental-results"
CODE_PREFIXES=("scripts/stage251_","scripts/stage250_","scripts/stage249_","scripts/stage248_","scripts/stage239_","scripts/stage242_","scripts/stage246","scripts/recovery_","scripts/horse_identity_policy.py","scripts/rules_race_scope.py","scripts/stage32_form_rebuild.py","scripts/form_person_aliases.py","scripts/stage210_verified_persons.py","collect-racecards.py",".github/workflows/stage251-",".github/workflows/stage250-",".github/workflows/stage248-",".github/workflows/stage196f-route-first-combined.yml")
EVIDENCE_PATTERN=re.compile(r"data/(?:stage.*-evidence-\d{4}-\d{2}-\d{2}|stage251-people-inactivity-\d{4}-\d{2}-\d{2}|stage249-official-results-\d{4}-\d{2}-\d{2})\.json")
def stamp(v):return D.datetime.fromisoformat(str(v).replace("Z","+00:00"))
def in_window(t):return START<=t.astimezone(START.tzinfo)<STOP
def complete_intake(s,day):
    return s.get("result_day")==day and s.get("status")=="VERIFIED_DAY_INTAKE" and isinstance(s.get("declared"),int) and s["declared"]>0 and s.get("verified",-1)+len(s.get("abandoned",[]))==s["declared"] and not any(s.get(k) for k in ("pending","future","missing_metadata","source_errors"))
def form_clear(s):
    return s.get("target")==TARGET and s.get("unique_gap_horses")==0 and s.get("active_runners",0)>0 and s.get("monthly_source_audit")=="ALL_RUNNERS_AUDITED_V135" and s.get("kaggle_full_career_import")=="FULL_DECLARED_CAREER_SOURCE_IMPORTED_AND_REAUDITED" and s.get("kaggle_individual_import")=="INDIVIDUAL_RUN_RECONCILIATION_READBACK" and s.get("race_scope_policy")=="rules-scope-v1" and s.get("kaggle_bulk_feature_tasks_remaining")==0 and all(s["counts"][v]["audited"]==s["active_runners"] and s["counts"][v]["gap_horses"]==0 for v in ("shared","g5-stage167"))
def final_ready(s):
    return s.get("target")==TARGET and s.get("unique_gap_horses")==0 and s.get("tuesday_results")=="VERIFIED_AND_INTEGRATED" and s.get("score_ready") is True and s.get("held_races")==0 and s.get("final_live_census_required") is False and s.get("hpr",{}).get("status") in ("HPR_VERIFIED_SCOPE","NO_APPLICABLE_RACES") and s["hpr"].get("gaps")==0
def people_ready(s,source):
    return s.get("target")==TARGET and s.get("as_of")==RESULT_DAY and s.get("final_source_run")==source and s.get("status")=="ALL_CURRENT_DECLARED_PEOPLE_VERIFIED" and not any(s.get("known_archive_gaps",{}).values()) and not any(s.get("identity_gaps",{}).values()) and not s.get("missing") and not s.get("invalid") and all(x.get("required")==x.get("verified") and x.get("required",0)>0 for x in s.get("people",{}).values()) and set(s.get("people",{}))=={"trainer","jockey"} and bool(s.get("strike_rates_sha256"))
def publication_complete(s):
    return s.get("target")==TARGET and s.get("status")=="ALL_APPROVED_FIELDS_PUBLISHED" and s.get("expected",0)>0 and s.get("verified_published")==s["expected"] and not s.get("missing")
def selftest():
    assert not in_window(START-D.timedelta(seconds=1))
    assert in_window(START) and in_window(STOP-D.timedelta(seconds=1)) and not in_window(STOP)
    s=dict(result_day=RESULT_DAY,status="VERIFIED_DAY_INTAKE",declared=30,verified=30,pending=[],future=[],missing_metadata=[],source_errors=[])
    assert complete_intake(s,RESULT_DAY) and not complete_intake({**s,"missing_metadata":[{}]},RESULT_DAY)
    f=dict(target=TARGET,unique_gap_horses=0,active_runners=332,monthly_source_audit="ALL_RUNNERS_AUDITED_V135",kaggle_full_career_import="FULL_DECLARED_CAREER_SOURCE_IMPORTED_AND_REAUDITED",kaggle_individual_import="INDIVIDUAL_RUN_RECONCILIATION_READBACK",race_scope_policy="rules-scope-v1",kaggle_bulk_feature_tasks_remaining=0,counts={v:dict(audited=332,gap_horses=0) for v in ("shared","g5-stage167")})
    assert form_clear(f) and not form_clear({**f,"unique_gap_horses":1}) and not form_clear({**f,"kaggle_bulk_feature_tasks_remaining":1})
    h=dict(target=TARGET,unique_gap_horses=0,tuesday_results="VERIFIED_AND_INTEGRATED",score_ready=True,held_races=0,final_live_census_required=False,hpr=dict(status="HPR_VERIFIED_SCOPE",gaps=0))
    assert final_ready(h) and not final_ready({**h,"held_races":1}) and not final_ready({**h,"hpr":dict(status="HPR_PARTIAL",gaps=1)})
    p=dict(target=TARGET,as_of=RESULT_DAY,final_source_run=17,status="ALL_CURRENT_DECLARED_PEOPLE_VERIFIED",known_archive_gaps={},identity_gaps={},people={v:dict(required=1,verified=1) for v in ("trainer","jockey")},strike_rates_sha256="hash")
    assert people_ready(p,17) and not people_ready(p,18) and not people_ready({**p,"missing":[{}]},17)
    assert publication_complete(dict(target=TARGET,status="ALL_APPROVED_FIELDS_PUBLISHED",expected=32,verified_published=32,missing=[]))
    assert not publication_complete(dict(target=TARGET,status="PUBLICATION_INCOMPLETE",expected=32,verified_published=31,missing=["r"]))
    print("STAGE251_CONTROLLER_GATE_TESTS_OK: date, census, complete intake, applicable HPR, person receipt and publication readback")
class Controller:
    def __init__(self):
        self.repo=os.environ["GITHUB_REPOSITORY"];self.now=D.datetime.now(D.timezone.utc)
        self.tmp=tempfile.TemporaryDirectory();self.root=P.Path(self.tmp.name)
        self.memo={};self.head=None
    def gh(self,*args,timeout=60):
        return S.check_output(["gh",*args],text=True,timeout=timeout)
    def api(self,path):return json.loads(self.gh("api",f"repos/{self.repo}/{path}"))
    def report(self,state,**data):
        obj={"target":TARGET,"state":state,"checked_at":self.now.isoformat(),**data}
        print("STAGE251_DECISION",json.dumps(obj,default=str),flush=True)
        p=P.Path("stage251-controller-output");p.mkdir(exist_ok=True)
        (p/"decision.json").write_text(json.dumps(obj,indent=2,default=str)+"\n")
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as f:f.write("### Wednesday recovery controller\n\n"+json.dumps(obj,indent=2,default=str)+"\n")
    def trusted(self,r,name):
        return r.get("head_branch")=="main" and r.get("head_repository",{}).get("full_name")==self.repo and r.get("path")==f".github/workflows/{name}.yml"
    def runs(self,name,*,since=START):
        rr=self.api(f"actions/workflows/{name}.yml/runs?branch=main&per_page=50")["workflow_runs"]
        return sorted([r for r in rr if self.trusted(r,name) and stamp(r["created_at"])>=since],key=lambda r:(r["created_at"],r["id"]),reverse=True)
    def artifacts(self,r):
        return self.api(f"actions/runs/{r['id']}/artifacts?per_page=100")["artifacts"]
    def download(self,r,name):
        key=(r["id"],name)
        if key in self.memo:return self.memo[key]
        a=[a for a in self.artifacts(r) if a["name"]==name and not a["expired"] and a["size_in_bytes"]<50_000_000]
        if len(a)!=1:raise RuntimeError("MISSING_OR_AMBIGUOUS_SMALL_ARTIFACT:"+str(key))
        p=self.root/(str(r["id"])+"-"+name);p.mkdir()
        self.gh("run","download",str(r["id"]),"--repo",self.repo,"--name",name,"--dir",str(p),timeout=90)
        self.memo[key]=p
        return p
    def read(self,p,name):return json.loads((p/name).read_text())
    def checkpoint(self,r,name):
        assert self.trusted(r,name) and r["status"]=="completed" and r["conclusion"]=="success"
        p=self.download(r,name+"-"+TARGET);s=self.read(p,"summary.json");receipt=self.read(p,"checkpoint-receipt.json")
        assert s["target"]==TARGET and s["production_changed"] is False
        assert receipt["source_run"]==r["id"] and receipt["status"]=="ENCRYPTED_ACTIONS_ARTIFACT_SAVED" and receipt["artifact_id"]>0
        meta=self.api(f"actions/artifacts/{receipt['artifact_id']}")
        assert meta["workflow_run"]["id"]==r["id"] and not meta["expired"] and meta["digest"].removeprefix("sha256:")==receipt["artifact_digest"].removeprefix("sha256:")
        m=self.read(p,"checkpoint-manifest.json")
        assert m["production_changed"] is False and m["target_exclusive"]==(TARGET if name==FINAL else RESULT_DAY)
        return p,s
    def changed(self,sha):
        if not self.head:self.head=self.api("commits/main")["sha"]
        if sha==self.head:return []
        result=self.api("compare/"+sha+"..."+self.head)
        assert result["status"] in ("ahead","identical"),"NONLINEAR_OR_UNVERIFIED_MAIN_CHANGE"
        fs=result.get("files",[])
        # GitHub compare caps filenames. Refuse an incomplete change inventory.
        assert len(fs)<300,"CHANGE_INVENTORY_TRUNCATED"
        return [f["filename"] for f in fs]
    def preflight_ready(self):
        rr=self.runs(PREFLIGHT,since=START-D.timedelta(days=2))
        if not rr:return False
        for r in rr[:8]:
            if r["status"]=="completed" and r["conclusion"]=="success":
                try:
                    if not any(f.startswith(CODE_PREFIXES) for f in self.changed(r["head_sha"])):return True
                except (AssertionError,KeyError,RuntimeError,S.CalledProcessError):continue
        return False
    def dispatch(self,name,**inputs):
        assert name in (AUDIT,SESSION,FINAL,PEOPLE,SCORE)
        args=["workflow","run",name+".yml","--repo",self.repo,"--ref","main"]
        for k,v in inputs.items():args.extend(["-f",f"{k}={v}"])
        self.gh(*args)
        self.report("DISPATCHED",workflow=name,inputs=inputs)
    def active(self,r):return r and r["status"]!="completed"
    def intake(self):
        arts=self.api(f"actions/artifacts?name=stage248-intake-{RESULT_DAY}&per_page=100")["artifacts"]
        for a in sorted(arts,key=lambda x:x["created_at"],reverse=True)[:12]:
            if a["expired"]:continue
            r=self.api(f"actions/runs/{a['workflow_run']['id']}")
            if not (self.trusted(r,INTAKE) and r["status"]=="completed" and r["conclusion"]=="success"):continue
            p=self.download(r,"stage248-intake-"+RESULT_DAY);s=self.read(p,"state.json")
            if complete_intake(s,RESULT_DAY):return r
        return None
    def reviewed_retry(self,name,r,**inputs):
        # A reviewed correction is a new bounded dispatch, never a blind
        # retry. The authorization must identify this exact failure, the
        # checkpoint inputs, the diagnosis, and a real changed repair file.
        f=P.Path("data/stage251-retry-"+TARGET+".json")
        if not f.is_file():return False
        doc=json.loads(f.read_text())
        if doc.get("target")!=TARGET:return False
        rows=[x for x in doc.get("retries",[]) if x.get("workflow")==name and x.get("failed_run")==r["id"]]
        if len(rows)!=1:return False
        x=rows[0]
        if x.get("inputs")!=inputs or not x.get("diagnosis") or not x.get("correction"):return False
        changed=set(self.changed(r["head_sha"]))
        approved={v for v in x.get("changed_paths",[]) if isinstance(v,str) and (v.startswith(CODE_PREFIXES) or EVIDENCE_PATTERN.fullmatch(v))}
        if not approved or not approved<=changed:return False
        self.dispatch(name,**inputs);return True
    def retry_transient(self,stage,r):
        # A known infrastructure failure can be retried once; a data or
        # authorization failure requires a different, reviewed repair route.
        if r.get("run_attempt")!=1 or r.get("conclusion")!="failure":return False
        jobs=self.api(f"actions/runs/{r['id']}/jobs")["jobs"]
        failed=[s["name"] for j in jobs for s in j.get("steps",[]) if s.get("conclusion")=="failure"]
        if failed and all(x in ("Set up job","Run actions/checkout@v4","Run actions/setup-python@v5") for x in failed):
            self.gh("api","--method","POST",f"repos/{self.repo}/actions/runs/{r['id']}/rerun-failed-jobs")
            self.report("BOUNDED_INFRASTRUCTURE_RETRY",stage=stage,run_id=r["id"]);return True
        if stage=="FINAL_INPUTS":
            names={x["name"] for x in self.artifacts(r) if not x["expired"]}
            if FINAL+"-"+TARGET in names:
                p=self.download(r,FINAL+"-"+TARGET)
                if (p/"racecard-cooldown.json").is_file():
                    q=self.read(p,"racecard-cooldown.json")
                    assert q["status"]=="DECLARATION_REFRESH_DEFERRED_429" and q["target"]==TARGET and str(q["run_id"])==str(r["id"])
                    due=stamp(q["retry_after"])
                    if self.now>=due:
                        self.gh("api","--method","POST",f"repos/{self.repo}/actions/runs/{r['id']}/rerun-failed-jobs")
                        self.report("BOUNDED_DECLARATION_COOLDOWN_RETRY",run_id=r["id"],retry_after=due.isoformat())
                    else:self.report("DECLARATION_COOLDOWN",run_id=r["id"],retry_after=due.isoformat())
                    return True
        return False
    def review(self,stage,r,**extra):
        if self.retry_transient(stage,r):return
        self.report(stage+"_REVIEW_REQUIRED",run_id=r["id"],conclusion=r.get("conclusion"),url=r.get("html_url"),**extra)
    def execute(self):
        if not in_window(self.now):
            self.report("OUTSIDE_SCHEDULED_WINDOW",start=START.isoformat(),stop=STOP.isoformat());return
        if not self.preflight_ready():
            self.report("PREFLIGHT_REQUIRED_OR_CODE_CHANGED");return
        aa=self.runs(AUDIT)
        if not aa:self.dispatch(AUDIT);return
        a=aa[0]
        if self.active(a):self.report("FORM_CENSUS_RUNNING",run_id=a["id"]);return
        if a["conclusion"]!="success":
            if not self.reviewed_retry(AUDIT,a):self.review("FORM_CENSUS",a)
            return
        ap,astate=self.checkpoint(a,AUDIT)
        rr=self.runs(SESSION,since=stamp(a["created_at"]))
        if any(self.active(r) for r in rr):
            self.report("ROLLING_RECOVERY_RUNNING",run_id=next(r["id"] for r in rr if self.active(r)));return
        session=None
        for r in rr:
            if r["conclusion"]!="success":
                # A failed newer worker might contain unsaved changes; do not
                # dispatch from a stale predecessor without diagnosis.
                previous=a
                for older in rr:
                    if older["created_at"]>=r["created_at"] or older["conclusion"]!="success":continue
                    if SESSION+"-"+TARGET in {x["name"] for x in self.artifacts(older) if not x["expired"]}:
                        self.checkpoint(older,SESSION);previous=older;break
                if not self.reviewed_retry(SESSION,r,target_day=TARGET,source_run=previous["id"]):self.review("ROLLING_RECOVERY",r)
                return
            names={x["name"] for x in self.artifacts(r) if not x["expired"]}
            if SESSION+"-"+TARGET in names:session=r;break
        if not session and form_clear(astate):
            session=a;sp,ss=ap,astate
        elif not session:
            self.dispatch(SESSION,target_day=TARGET,source_run=a["id"]);return
        else:
            sp,ss=self.checkpoint(session,SESSION)
        if not form_clear(ss):
            batch=self.read(sp,"batch-actions.json")
            changed=[f for f in self.changed(session["head_sha"]) if EVIDENCE_PATTERN.fullmatch(f) and "people-inactivity" not in f and "official-results" not in f]
            if batch.get("remaining_eligible_dates") or changed:
                self.dispatch(SESSION,target_day=TARGET,source_run=session["id"]);return
            self.review("EXACT_EXTERNAL_EVIDENCE",session,remaining=ss["unique_gap_horses"],feature_gaps=ss.get("kaggle_bulk_feature_tasks_remaining"),diagnostics_artifact=SESSION+"-"+TARGET);return
        ir=self.intake()
        if not ir:self.report("WAITING_FOR_COMPLETE_TUESDAY_RESULTS",form_run=session["id"]);return
        ff=self.runs(FINAL,since=stamp(session["created_at"]))
        if not ff:self.dispatch(FINAL,source_run=session["id"],intake_run=ir["id"]);return
        fr=ff[0]
        if self.active(fr):self.report("FINAL_INTEGRATION_HPR_RUNNING",run_id=fr["id"]);return
        if fr["conclusion"]!="success":
            if not self.reviewed_retry(FINAL,fr,source_run=session["id"],intake_run=ir["id"]):self.review("FINAL_INPUTS",fr)
            return
        fp,fs=self.checkpoint(fr,FINAL)
        assert fs["source_run"]==session["id"] and isinstance(fs["intake_run"],int)
        if not final_ready(fs):self.review("FINAL_HPR_OR_DECLARATIONS",fr,held=self.read(fp,"held-race-inputs.json"));return
        pp=self.runs(PEOPLE,since=stamp(fr["created_at"]))
        if any(self.active(r) for r in pp):
            self.report("TRAINER_JOCKEY_RUNNING",run_id=next(r["id"] for r in pp if self.active(r)));return
        pr=None
        for r in pp:
            if PEOPLE+"-"+TARGET in {x["name"] for x in self.artifacts(r) if not x["expired"]}:
                pr=r;break
            if r["conclusion"]!="success":self.review("TRAINER_JOCKEY",r);return
        if pr is None:self.dispatch(PEOPLE,target_day=TARGET,source_run=fr["id"]);return
        if pr["conclusion"]!="success":
            if not self.reviewed_retry(PEOPLE,pr,target_day=TARGET,source_run=fr["id"]):self.review("TRAINER_JOCKEY",pr)
            return
        p=self.download(pr,PEOPLE+"-"+TARGET)
        if not (p/"closeout.json").is_file():
            ps=self.read(p,"summary.json")
            changed=[f for f in self.changed(pr["head_sha"]) if f==f"data/stage251-people-inactivity-{TARGET}.json" or f.startswith(("data/form-person-aliases","data/stage210-verified-person","data/rhp-stage72-race-exceptions"))]
            if changed:self.dispatch(PEOPLE,target_day=TARGET,source_run=fr["id"]);return
            self.review("PERSON_EVIDENCE",pr,missing=ps.get("missing",[]),invalid=ps.get("invalid",[]),coverage=ps.get("known_archive_gaps",{}));return
        ps=self.read(p,"closeout.json")
        assert ps["source_run"]==pr["id"] and people_ready(ps,fr["id"])
        # Verify the actual committed person receipt and current file hash, not
        # merely the runner's green step or local candidate.
        S.run(["git","fetch","origin","main"],check=True,timeout=90)
        committed=json.loads(S.check_output(["git","show","origin/main:reports/stage249/people-closeout-"+TARGET+".json"]))
        current=S.check_output(["git","show","origin/main:data/strike-rates.json"])
        if committed!=ps or hashlib.sha256(current).hexdigest()!=ps["strike_rates_sha256"]:
            self.report("PERSON_PUBLICATION_MISMATCH_REVIEW_REQUIRED",run_id=pr["id"]);return
        score=self.runs(SCORE,since=stamp(fr["created_at"]))
        if not score:self.dispatch(SCORE,source_run=fr["id"]);return
        sr=score[0]
        if self.active(sr):self.report("STAGE241_242_SCORING_PUBLICATION_RUNNING",run_id=sr["id"]);return
        name=SCORE+"-"+str(sr["id"])
        if sr["conclusion"]!="success":
            if not self.reviewed_retry(SCORE,sr,source_run=fr["id"]):self.review("SCORING_PUBLICATION",sr,rank_artifact=name)
            return
        rp=self.download(sr,name);s=self.read(rp,"wednesday-publication-verification.json")
        if not publication_complete(s):self.review("PUBLICATION_READBACK",sr,report=s);return
        self.report("ALL_APPROVED_FIELDS_PUBLISHED",run_id=sr["id"],report=s)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:selftest()
    else:Controller().execute()
