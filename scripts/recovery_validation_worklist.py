"""Read-only external review intake for a verified daily audit.

This stage never touches a history database. Public results are reviewed
separately, and the private reconciliation gate must still prove field identity.
"""
import argparse
from collections import defaultdict, Counter
import datetime as D
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlparse

VIEWS=("shared","g5-stage167")
ALLOWED=("racingpost.com","sportinglife.com","irishracing.com","myracing.com","racingbrief.com","paddocksense.com","attheraces.com","timeform.com","pointtopoint.co.uk","p2p.ie","racingtv.com","thoroughbid.com","tattersalls.com","api.theracingapi.com","api.puntersedge.online")
SCOPES={"VERIFIED_DEBUTANT","FRENCH_FORM_EXCLUDED","POINT_TO_POINT_EXCLUDED","VERIFIED_OVERSEAS_ONLY"}
def read(p):return json.loads(Path(p).read_text())
def norm(s):return re.sub(r"[^a-z0-9]","",re.sub(r"\s*\((GB|IRE|FR|USA|GER|AUS|NZ|BEL|ITY|JPN|SAF)\)\s*$","",str(s or ""),flags=re.I).lower())
def digest(o):return hashlib.sha256(json.dumps(o,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
def sources(e):
    urls=e.get("sources") or []
    hosts=set()
    for u in urls:
        if not isinstance(u,str):return set()
        p=urlparse(u);host=p.hostname or ""
        root=next((x for x in ALLOWED if host==x or host.endswith("."+x)),None)
        if p.scheme!="https" or not root:return set()
        hosts.add(root)
    return hosts

def complete_field(e):
    r=e.get("result") or {}
    if e.get("verified_by")!="external_review" or len(sources(e))<2:return False
    if r.get("status")!="final" or r.get("date")!=e.get("date") or not r.get("course") or not r.get("race_time") or not r.get("race_name"):return False
    rows=r.get("runners") or []
    names=[norm(h.get("horse")) for h in rows]
    if not rows or not all(names) or len(set(names))!=len(names):return False
    ranks=[]
    for h in rows:
        pos=h.get("position");st=norm(h.get("status"))
        if isinstance(pos,int) and not isinstance(pos,bool) and pos>0 and st not in {"nr","nonrunner","pu","ur","f","bd","ro","co","su","dq","rr","refused"}:ranks.append(pos)
        elif pos is None and st in {"pu","ur","f","bd","ro","co","su","dq","rr","refused","nr","nonrunner","fell","pulledup","unseatedrider","broughtdown","ranout"}:pass
        else:return False
    ranks.sort()
    return bool(ranks and all(x==ranks.index(x)+1 for x in ranks))

def exact_scope(task,e,target):
    return (e.get("verified_by")=="external_review" and len(sources(e))>=2
        and e.get("classification") in SCOPES and e.get("earlier_rules_reviewed") is True
        and e.get("date")==task["date"] and str(e.get("horse_id"))==task["horse_id"]
        and all(norm(e.get(k)) and norm(e.get(k))==norm(task.get(k)) for k in ("horse","sire","dam"))
        and (e["classification"]=="VERIFIED_DEBUTANT")== (task["kind"]=="DEBUT_REVIEW")
        and (task["kind"]!="DEBUT_REVIEW" or e["date"]==target))

def audit_tasks(folder):
    folder=Path(folder);summary=read(folder/"summary.json");target=summary["target"]
    play=read(folder/"recovery-playbook.json") if (folder/"recovery-playbook.json").is_file() else {}
    gaps=read(folder/"gap-worklist.json")
    exact=read(folder/"exact-date-tasks.json")
    profiles={str(h["horse_id"]):h for rows in play.get("exact_historical_tasks",{}).values() for h in rows}
    profiles.update({str(h["horse_id"]):h for h in play.get("potential_debutants",[])})
    snap=folder/"historical-declaration-snapshot.json"
    if snap.is_file():profiles.update({str(h["horse_id"]):h for h in read(snap)["runners"]})
    tasks={}
    def add(hid,day,kind,v,row,hint=None):
        card=profiles.get(hid,row)
        key=(hid,day,kind)
        x=tasks.setdefault(key,{"horse_id":hid,"horse":card.get("horse") or row.get("horse"),"sire":card.get("sire"),"dam":card.get("dam"),"date":day,"kind":kind,"views":[],"reasons":[],"historical_fields":[]})
        if v not in x["views"]:x["views"].append(v)
        if row.get("status") and row["status"] not in x["reasons"]:x["reasons"].append(row["status"])
        if hint and hint not in x["historical_fields"]:x["historical_fields"].append(hint)
    for v in VIEWS:
        for r in exact[v]:
            add(str(r["horse_id"]),r["expected"],"HISTORICAL_START",v,r)
        for r in read(folder/(v+"-monthly-source-audit.json")):
            hid=str(r["horse_id"])
            for m in r.get("missing_starts",[]):add(hid,m["date"],"HISTORICAL_START",v,r,m)
            for m in r.get("conflicts",[]):add(hid,m["date"],"MONTHLY_CONFLICT",v,r,m)
        for r in gaps[v]:
            hid=str(r["horse_id"]);status=r.get("status")
            if status=="POSSIBLE_DEBUT":add(hid,target,"DEBUT_REVIEW",v,r)
            elif not any(k[0]==hid and v in x["views"] for k,x in tasks.items()):
                add(hid,r.get("expected") or target,"SCOPE_OR_OTHER_REVIEW",v,r)
    expected={str(r["horse_id"]) for rows in gaps.values() for r in rows}
    assert len(expected)==summary["unique_gap_horses"],"AUDIT_GAP_COUNT_MISMATCH"
    assert expected=={k[0] for k in tasks},"TASK_CENSUS_DOES_NOT_MATCH_AUDIT"
    return summary,list(tasks.values())

def result_signature(e):
    from fractions import Fraction
    r=e["result"]
    def outcome(h):
        p=h.get("position")
        if isinstance(p,int) and p>0:return ("FINISHED",p)
        st=norm(h.get("status"))
        aliases={"pulledup":"pu","unseatedrider":"ur","fell":"f","broughtdown":"bd","ranout":"ro","nonrunner":"nr"}
        return (aliases.get(st,st),None)
    def price(s):
        s=str(s or "").strip().upper().rstrip("FJ").strip()
        if s in ("EVS","EVENS"):return "1"
        try:return str(Fraction(s))
        except (ValueError,ZeroDivisionError):return s
    return digest([norm(r["course"]),str(r["race_time"])[:5],sorted((norm(h["horse"]),outcome(h),price(h.get("sp"))) for h in r["runners"] if outcome(h)[0]!="nr")])

def classify(tasks,docs,target):
    fields=[e for d in docs for e in d.get("fields",[]) if complete_field(e)]
    scope=[e for d in docs for e in d.get("scope",[])]
    out=[]
    for t in sorted(tasks,key=lambda x:(x["date"],x["horse_id"],x["kind"])):
        matches=[e for e in fields if t["kind"] in {"HISTORICAL_START","MONTHLY_CONFLICT"} and t["date"]==e["date"] and any(norm(h["horse"])==norm(t["horse"]) for h in e["result"]["runners"])]
        scopes=[e for e in scope if exact_scope(t,e,target)]
        status="EXTERNAL_VALIDATION_REQUIRED";ev=[]
        if scopes:status="REVIEWED_SCOPE_PENDING_CAREER_READBACK";ev=scopes
        elif matches:
            # If multiple independent documents report different outcomes for
            # this runner, explicitly hold rather than accept either.
            signatures={result_signature(e) for e in matches}
            if len(signatures)==1:status="REVIEWED_RESULT_PENDING_EXACT_IDENTITY_GATE";ev=matches
            else:status="CONFLICTING_REVIEWED_FIELDS"
        query=" ".join(str(x) for x in (t["horse"],t["date"],*[h.get("course") for h in t["historical_fields"][:1]],"pedigree debut career form" if t["kind"]=="DEBUT_REVIEW" else "full race result horse pedigree") if x)
        out.append({**t,"status":status,"evidence_sha256":[digest(e) for e in ev],"sources":sorted({u for e in ev for u in e.get("sources",[])}),"lookup_query":query})
    return out

def repair_diagnostics(folder,tasks):
    """Read the preceding sealed batch's exact failures; never authorize writes."""
    path=Path(folder)/"batch-actions.json"
    previous=read(path) if path.is_file() else {}
    requests=previous.get("requests",[])
    actions=previous.get("actions",[])
    def related(t,r):
        if r.get("date")!=t["date"]:return False
        if r.get("horse_id") is not None:return str(r["horse_id"])==t["horse_id"]
        names=[r.get("horse"),*(r.get("horses") or [])]
        return any(norm(n)==norm(t["horse"]) for n in names if n)
    result=[]
    for t in tasks:
        causes=set(); details=[]; queries=set()
        for r in requests:
            if not related(t,r):continue
            details.append(r)
            why=r.get("reason")
            if why=="SOURCE_FIELD_VALIDATION_HELD":
                for issue in r.get("issues",[]):
                    missing=issue.get("missing",[])
                    if "id" in missing:
                        causes.add("FIELD_RUNNER_ID_MISSING")
                        queries.add(" ".join(str(x) for x in (issue.get("horse"),t["date"],r.get("course"),"horse sire dam official race result") if x))
                    if set(missing)-{"id"}:causes.add("FIELD_METADATA_MISSING")
                    if issue.get("variant_conflicts"):causes.add("SOURCE_VARIANT_CONFLICT")
                    if issue.get("outcome_conflict"):causes.add("PUBLISHED_OUTCOME_CONFLICT")
            elif why=="NO_UNIQUE_VALID_COMPLETE_SOURCE_MATCH":
                causes.add("SOURCE_FIELD_INVALID" if r.get("source_matches") else "SOURCE_FIELD_NOT_FOUND")
            elif why=="EXISTING_RECORD_IDENTITY_SCOPE_READBACK":
                if not r.get("identity_exact"):causes.add("EXISTING_IDENTITY_MISMATCH")
                if not r.get("reference_eligible"):causes.add("RACE_REFERENCE_SCOPE_MISSING")
            elif why=="INVALID_REVIEWED_FIELD":causes.add("INVALID_EXTERNAL_EVIDENCE")
        repaired=[a for a in actions if related(t,a) and str(a.get("status","")).startswith("REPAIRED")]
        if len(set(t.get("views",[])))==1 or (repaired and any(a.get("view") not in t.get("views",[]) for a in repaired)):
            causes.add("CROSS_DATABASE_GAP")
        if t.get("kind") in ("DEBUT_REVIEW","SCOPE_OR_OTHER_REVIEW"):causes.add("CAREER_SCOPE_REVIEW")
        if t.get("status")=="CONFLICTING_REVIEWED_FIELDS":causes.add("PUBLISHED_OUTCOME_CONFLICT")
        if t.get("status")=="EXTERNAL_VALIDATION_REQUIRED":causes.add("EXTERNAL_EVIDENCE_MISSING")
        if not causes:causes.add("EXACT_REPAIR_DIAGNOSIS_REQUIRED")
        routes={
            "FIELD_RUNNER_ID_MISSING":"ARCHIVED_RESULT_OR_PREOFF_PEDIGREE_IDENTITY",
            "FIELD_METADATA_MISSING":"VERIFY_MISSING_FIELD_COLUMNS",
            "SOURCE_VARIANT_CONFLICT":"VERIFY_CONFLICTING_COLUMNS",
            "PUBLISHED_OUTCOME_CONFLICT":"VERIFY_OFFICIAL_AMENDED_RESULT",
            "SOURCE_FIELD_INVALID":"RESOLVE_EXACT_FIELD_VALIDATION_ERRORS",
            "SOURCE_FIELD_NOT_FOUND":"LOCATE_COMPLETE_RACE_FIELD",
            "EXISTING_IDENTITY_MISMATCH":"EXACT_IDENTITY_NORMALIZATION",
            "RACE_REFERENCE_SCOPE_MISSING":"VERIFY_LICENSED_RULES_REFERENCE",
            "INVALID_EXTERNAL_EVIDENCE":"REBUILD_COMPLETE_INDEPENDENT_EVIDENCE",
            "CROSS_DATABASE_GAP":"COMPARE_BOTH_DATABASE_VIEWS",
            "CAREER_SCOPE_REVIEW":"VERIFY_RULES_CAREER_AND_EXCLUSIONS",
            "EXTERNAL_EVIDENCE_MISSING":"EXTERNAL_EXACT_LOOKUP",
            "EXACT_REPAIR_DIAGNOSIS_REQUIRED":"INSPECT_EXACT_FAILED_REPAIR"}
        result.append({**t,"root_causes":sorted(causes),"repair_routes":sorted(routes[x] for x in causes),
                       "prior_failure_details":details,"additional_lookup_queries":sorted(queries),
                       "repair_authorized":False})
    return result

def selftest():
    t={"horse_id":"x","horse":"Example","sire":"S","dam":"D","date":"2026-11-27","kind":"HISTORICAL_START","historical_fields":[]}
    e={"date":t["date"],"verified_by":"external_review","sources":["https://www.racingpost.com/results/1","https://racingbrief.com/results/1"],"result":{"date":t["date"],"status":"final","course":"Newbury","race_time":"12:00","race_name":"Hurdle","runners":[{"horse":"Example","position":1,"status":"FINISHED"},{"horse":"Other","position":None,"status":"PU"}]}}
    assert complete_field(e)
    assert not complete_field({**e,"sources":e["sources"][:1]})
    assert not complete_field({**e,"result":{**e["result"],"runners":[{"horse":"Example","position":3,"status":"FINISHED"}]}})
    assert classify([t],[{"fields":[e]}],"2026-12-08")[0]["status"]=="REVIEWED_RESULT_PENDING_EXACT_IDENTITY_GATE"
    assert classify([t],[{"fields":[e]}],"2026-12-08")[0]["evidence_sha256"]
    assert classify([{**t,"horse":"Different"}],[{"fields":[e]}],"2026-12-08")[0]["status"]=="EXTERNAL_VALIDATION_REQUIRED"
    bad={**e,"result":{**e["result"],"runners":[{"horse":"Other","position":1,"status":"FINISHED"},{"horse":"Example","position":2,"status":"FINISHED"}]}}
    assert classify([t],[{"fields":[e,bad]}],"2026-12-08")[0]["status"]=="CONFLICTING_REVIEWED_FIELDS"
    same={**e,"result":{**e["result"],"runners":[{"horse":"Example","position":1,"status":"ran"},{"horse":"Other","position":None,"status":"pulled up"}]}}
    assert classify([t],[{"fields":[e,same]}],"2026-12-08")[0]["status"]=="REVIEWED_RESULT_PENDING_EXACT_IDENTITY_GATE"
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as tmp:
        p=Path(tmp)/"batch-actions.json"
        p.write_text(json.dumps({"requests":[{"date":t["date"],"horses":["Example"],"course":"Newbury","reason":"SOURCE_FIELD_VALIDATION_HELD","issues":[{"horse":"Other","missing":["id"],"variant_conflicts":"[13]"},{"horse":"Example","outcome_conflict":[["FINISHED",2]]}]},{"date":t["date"],"horses":["Unrelated"],"reason":"SOURCE_FIELD_VALIDATION_HELD","issues":[{"horse":"X","missing":["trainer"]}]}]}))
        diagnosed=repair_diagnostics(tmp,[{**t,"views":["shared"],"status":"REVIEWED_RESULT_PENDING_EXACT_IDENTITY_GATE"}])[0]
        assert set(diagnosed["root_causes"])=={"FIELD_RUNNER_ID_MISSING","SOURCE_VARIANT_CONFLICT","PUBLISHED_OUTCOME_CONFLICT","CROSS_DATABASE_GAP"}
        assert diagnosed["additional_lookup_queries"] and not diagnosed["repair_authorized"]
    print("READ_ONLY_VALIDATION_TEST_OK: missing evidence, incomplete fields, source independence, conflicting results and task isolation")

def main():
    p=argparse.ArgumentParser();p.add_argument("--prior");p.add_argument("--out");p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:selftest();return
    summary,tasks=audit_tasks(a.prior)
    docs=[]
    for f in sorted(set(Path("data").glob("stage*-evidence-????-??-??.json"))|set(Path("data").glob("stage239-trial-evidence-????-??-??.json"))):
        d=read(f)
        if d.get("schema")=="stage239-evidence-v1":docs.append(d)
    rows=repair_diagnostics(a.prior,classify(tasks,docs,summary["target"]))
    result={"target":summary["target"],"audit_horses":summary["active_runners"],"outstanding_horses":summary["unique_gap_horses"],"exact_tasks":len(rows),"counts":dict(Counter(x["status"] for x in rows)),"root_cause_counts":dict(Counter(c for x in rows for c in x["root_causes"])),"tasks":rows,"database_writes":0,"score_ready":False}
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2)+"\n")
    print("EXTERNAL_VALIDATION_WORKLIST",json.dumps({k:v for k,v in result.items() if k!="tasks"}),flush=True)
    for row in rows:print("EXACT_REVIEW_TASK",json.dumps(row),flush=True)

if __name__=="__main__":main()
