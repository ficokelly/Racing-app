"""Read-only preparation lanes for the Dec 3 form recovery. Never certify or merge."""
import collections
import datetime
import json
import os
import pathlib
import re
import subprocess
import unicodedata

ROOT=pathlib.Path("review-input")
OUT=pathlib.Path("review-output")
TARGET=os.environ["TARGET_DAY"]
LANE=os.environ["REVIEW_LANE"]
SOURCE=int(os.environ["REVIEW_SOURCE_RUN"])
assert TARGET=="2026-12-03"
assert LANE in {"references","scope","recent-results"}

def read(path):
    return json.loads(path.read_text())

def norm(s):
    s=re.sub(r"\s*\((?:IRE|GB|FR|USA|GER|AUS|NZ)\)\s*$","",str(s or ""),flags=re.I)
    return re.sub(r"[^a-z0-9]","",unicodedata.normalize("NFKD",s).encode("ascii","ignore").decode().lower())

def archive(day):
    try:
        # Only read repository result data. No provider credentials or private history.
        p=subprocess.run(["gh","api","-H","Accept: application/vnd.github.raw+json",
          f"repos/{os.environ['GITHUB_REPOSITORY']}/contents/data/racing-results/{day}.json?ref={os.environ['GITHUB_SHA']}"],
          capture_output=True,text=True,timeout=20)
        if p.returncode:return None
        return json.loads(p.stdout).get("results",[])
    except (OSError,ValueError,subprocess.TimeoutExpired):
        return None

gaps=read(ROOT/"form-review-requests.json")
jumps=read(ROOT/"jumps-form-audit.json")
evidence=read(pathlib.Path("data/stage248-evidence-2026-12-03.json"))
cards=read(pathlib.Path("data/racecards.json"))
byid={str(r["horse_id"]):r for r in cards["runners"] if r.get("date")==TARGET}
jump_ids={str(r["form"]["horse_id"]) for rows in jumps.values() for r in rows}
combined={}
for view,rows in gaps.items():
    for r in rows:
        hid=str(r["horse_id"]);k=(hid,r.get("expected"),r["status"])
        a=combined.setdefault(k,{"horse":r["horse"],"horse_id":hid,"meeting":r.get("course"),"time":r.get("time"),"date":r.get("expected"),"reason":r["status"],"views":[],"jumps":hid in jump_ids})
        a["views"].append(view)
pending=sorted(combined.values(),key=lambda x:(not x["jumps"],x["time"] or "99:99",x["horse"]))
rows=[]
if LANE=="references":
    # Existing rows with ineligible references and exact historical slots
    # are high-value Monday-style repairs. Report, do not approve them.
    for view,entries in jumps.items():
        for x in entries:
            f=x["form"];k=x["kaggle"]
            for ev in f.get("outside_events",[]):
                if ev.get("date")==f.get("expected"):
                    rows.append({"view":view,"horse":f["horse"],"horse_id":f["horse_id"],"date":ev.get("date"),"course":ev.get("course"),"race_id":ev.get("race_id"),"reason":"EXISTING_OUTSIDE_REFERENCE_REVIEW"})
            for ev in k.get("missing_starts",[]):
                rows.append({"view":view,"horse":f["horse"],"horse_id":f["horse_id"],"date":ev["date"],"course":ev["course"],"source_race_id":ev["source_race_id"],"reason":"MISSING_MONTHLY_START"})
    # Preserve exact rejected race identifiers and categorical reasons.
    held=read(ROOT/"jumps-kaggle-repairs.json")
    for x in held:
        if str(x.get("status","")).startswith("HELD"):
            d=x.get("diagnostics",{})
            rows.append({k:x.get(k) for k in ("view","date","course","source_race_id","horse_ids","status")} | {"reason":"HELD_FIELD_REVIEW","missing_race_metadata":d.get("missing_race_metadata",[]),"missing_runner_metadata":d.get("missing_runner_metadata",{}),"archive_reasons":d.get("archive_reasons",[])})
elif LANE=="scope":
    for x in pending:
        h=byid.get(x["horse_id"],{})
        matches=[e for e in evidence.get("scope",[]) if str(e.get("horse_id"))==x["horse_id"] and norm(e.get("horse"))==norm(x["horse"]) and all(norm(h.get(k)) and norm(h.get(k))==norm(e.get(k)) for k in ("sire","dam")) and e.get("verified_by")=="external_review" and e.get("sources") and (e.get("date")==x["date"] or e.get("classification")=="VERIFIED_DEBUTANT")]
        # Review evidence only; an exclusion is not certified by this lane.
        if matches or x["reason"] in ("MISSING_FORM","POSSIBLE_DEBUT","MISSING_EARLIER_FORM","OVERLAP_PRIOR_HISTORY_UNVERIFIED"):
            rows.append(x | {"evidence_matches":[{"date":e.get("date"),"classification":e.get("classification"),"earlier_rules_reviewed":e.get("earlier_rules_reviewed",False),"sources":e.get("sources",[])} for e in matches],"reason":"SCOPE_REVIEW_REQUIRED" if not matches else "MATCHING_SCOPE_EVIDENCE_FOR_WRITER"})
else:
    # Bound archive calls to the most urgent eight recent dates; identify
    # exact candidate fields, not independent verification or complete results.
    recent=[x for x in pending if x["date"] and x["date"]>="2026-11-20" and x["reason"]!="MISSING_MONTHLY_CAREER"]
    days=list(dict.fromkeys(x["date"] for x in recent))[:8]
    cache={d:archive(d) for d in days}
    for x in recent:
        if x["date"] not in cache:continue
        fields=cache[x["date"]]
        matches=[] if fields is None else [r for r in fields if any(norm(h.get("horse"))==norm(x["horse"]) for h in r.get("runners",[]))]
        rows.append(x | {"reason":"ARCHIVE_UNAVAILABLE" if fields is None else "ARCHIVE_CANDIDATE_REQUIRES_VERIFICATION" if matches else "NO_ARCHIVE_NAME_MATCH","archive_candidates":[{"course":r.get("course"),"race_id":r.get("race_id"),"off":r.get("off_dt") or r.get("race_time") or r.get("off"),"status":r.get("status"),"starters":len(r.get("runners",[]))} for r in matches]})
    for x in read(ROOT/"state.json").get("incremental_held",[]):
        rows.append({"reason":"PREVIOUS_DAY_INTAKE_HELD","date":x.get("date"),"course":x.get("course"),"race_id":x.get("race_id"),"held_reason":x.get("reason")})
result={"target":TARGET,"lane":LANE,"source_run":SOURCE,"read_only":True,"current_coverage_certified":False,"candidate_count":len(rows),"candidates":rows}
OUT.mkdir(exist_ok=True)
(OUT/(LANE+".json")).write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
print("STAGE248_PARALLEL_REVIEW",json.dumps({"lane":LANE,"source_run":SOURCE,"candidates":len(rows),"reasons":dict(collections.Counter(r.get("reason") for r in rows)),"read_only":True}),flush=True)
