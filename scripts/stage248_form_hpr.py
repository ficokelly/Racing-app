#!/usr/bin/env python3
"""Stage248 private rolling form/HPR recovery. Never publishes selections or live HPR."""
import collections as C
import datetime as D
import csv, hashlib, json, os, re, shutil, sqlite3, subprocess, tempfile
from pathlib import Path
from zoneinfo import ZoneInfo
from scripts import stage239_trial_recovery as T
from scripts import stage248_incremental_results as Intake
from scripts import stage248_monthly_source_audit as Monthly

TARGET=os.environ["TARGET_DAY"]
PREV=(D.date.fromisoformat(TARGET)-D.timedelta(days=1)).isoformat()
BASE=(D.date.fromisoformat(TARGET)-D.timedelta(days=2)).isoformat()
T.TARGET,T.PREV,T.BASE=TARGET,PREV,BASE
# These exact GB Rules races are hurdles/NH Flat, not actual point-to-point
# events; do not broaden the exception to other P2P-labelled fields.
RULES_RACE_IDS={"903379","880285","941144","887171","892995"}
# Exact externally reviewed licensed Rules events; no general P2P relaxation.
FRIDAY_RULES_REVIEW={
    "862277": ("2024-04-07", "Exeter", "GB", "NH Flat"),
    "881647": ("2024-11-12", "Fairyhouse (IRE)", "IRELAND", "NH Flat"),
    "780055": ("2021-03-15", "Punchestown (IRE)", "IRELAND", "NH Flat"),
    "894699": ("2025-05-08", "Tipperary (IRE)", "IRELAND", "NH Flat"),
    "940562": ("2026-09-28", "Newton Abbot", "GB", "Hurdle"),
    # Independently reviewed licensed Rules events (not actual off-course points).
    "946215": ("2026-10-27", "Bangor-on-Dee", "GB", "Hurdle"),
    "947999": ("2026-11-10", "Fairyhouse (IRE)", "IRELAND", "NH Flat"),
}
# Exact licensed races independently corroborated on 4 December 2026.
SATURDAY_RULES_REVIEW={
    "810247": ("2022-04-18", "Cork", "IRELAND", "NH Flat"),
    "894158": ("2025-05-30", "Stratford", "GB", "Chase"),
    "891766": ("2025-05-02", "Cheltenham", "GB", "Chase"),
    "833662": ("2023-03-26", "Exeter", "GB", "NH Flat"),
    "880285": ("2024-12-01", "Leicester", "GB", "Hurdle"),
    "809799": ("2022-05-13", "Aintree", "GB", "NH Flat"),
    "917123": ("2026-05-15", "Aintree", "GB", "NH Flat"),
    "906422": ("2025-11-18", "Lingfield", "GB", "Chase"),
    "779949": ("2021-03-12", "Gowran Park", "IRELAND", "NH Flat"),
    "892995": ("2025-05-16", "Aintree", "GB", "NH Flat"),
    "780819": ("2021-03-24", "Tipperary", "IRELAND", "NH Flat"),
    "947999": ("2026-11-10", "Fairyhouse", "IRELAND", "NH Flat"),
    # Cork licensed NH flat races, independently corroborated by Irish Racing and Sporting Life.
    # Exact IDs only; genuine point-to-point races remain excluded.
    "893449": ("2025-04-21", "Cork", "IRELAND", "NH Flat"),
    "893450": ("2025-04-21", "Cork", "IRELAND", "NH Flat"),
    # 6 April 2026 licensed Cork bumpers, exact Racing Post source IDs.
    # Independently corroborated Irish Racing final fields in Batch 3 evidence.
    "917073": ("2026-04-06", "Cork", "IRELAND", "NH Flat"),
    "917074": ("2026-04-06", "Cork", "IRELAND", "NH Flat"),
    # Independently corroborated licensed Rules races; exact source IDs only.
    "942175": ("2026-10-07", "Sedgefield", "GB", "Chase"),
    "780909": ("2021-03-24", "Tipperary", "IRELAND", "NH Flat"),
    # Exact independently reviewed licensed NH Flat races; not actual point-to-point races.
    "780054": ("2021-03-15", "Punchestown", "IRELAND", "NH Flat"),
    "839960": ("2023-05-04", "Tipperary", "IRELAND", "NH Flat"),
    "881647": ("2024-11-12", "Fairyhouse", "IRELAND", "NH Flat"),
}
original_eligible_ref=T.eligible_ref
def rules_eligible_ref(r):
    if r and T.Scope.classify(r.get("race_type"),r.get("race_name"),r.get("region_scope"))==T.Scope.P2P:return False
    if original_eligible_ref(r):return True
    if r:
        source=str(r.get("source_race_id") or r.get("stage2_race_id") or "").rsplit(":",1)[-1]
        reviewed=SATURDAY_RULES_REVIEW.get(source)
        if reviewed:
            day,course,region,kind=reviewed
            actual_kind=T.V.n(r.get("race_type")).lower()
            kinds={"NH Flat":{"nhflat","nationalhuntflat","nhf"},"Chase":{"chase","steeplechase","hunterchase"},"Hurdle":{"hurdle"}}
            if r.get("date")==day and T.venue(r.get("course"))==T.venue(course) and str(r.get("region_scope","")).upper()==region and actual_kind in kinds[kind]:return True
        expected=FRIDAY_RULES_REVIEW.get(source)
        if expected and (r.get("date"),r.get("course"),str(r.get("region_scope","")).upper(),r.get("race_type"))==expected:return True
    if not r or str(r.get("region_scope","")).upper()!="GB":return False
    source=str(r.get("source_race_id") or r.get("stage2_race_id") or "").rsplit(":",1)[-1]
    return source in RULES_RACE_IDS and T.V.n(r.get("race_type")) in ("hurdle","nhflat")
T.eligible_ref=rules_eligible_ref

# Exact reviewed Exeter conditional/amateur handicap hurdle, 4 December 2026.
# Its sponsored title mentions point-to-point recruits, not the race discipline.
# Racing Post 932674 and Racing Brief 2026-12-04/exeter/12-20 confirm the field.
EXETER_RULES_RAW="rac_32306496053"
def exeter_rules(date,course,kind,title,raw):
    return str(raw)==EXETER_RULES_RAW and date=="2026-12-04" and T.venue(course)=="exeter" and T.V.n(kind).lower()=="hurdle" and "pointtopointrecruits" in T.V.n(title).lower() and "handicaphurdle" in T.V.n(title).lower()
prior_eligible_ref=T.eligible_ref
def exact_eligible_ref(r):
    if prior_eligible_ref(r):return True
    return bool(r and str(r.get("region_scope","")).upper()=="GB" and exeter_rules(r.get("date"),r.get("course"),r.get("race_type"),r.get("race_name"),r.get("source_race_id")))
T.eligible_ref=exact_eligible_ref
prior_valid_field=T.valid_field
def exact_valid_field(data):
    if prior_valid_field(data):return True
    race,rows,title,raw=data
    if exeter_rules(race[1],race[2],race[3],title,raw):
        # Only the title-based rejection is waived. All identity, metadata,
        # field completeness and result guards still apply.
        return prior_valid_field((race,rows,"Verified Exeter handicap hurdle",raw))
    return False
T.valid_field=exact_valid_field

# Persist the same narrowly reviewed title exception across recovery and HPR.
_prior_monday_valid=T.valid_field
def monday_reviewed_rules_field(data):
    race,rows,title,raw=data
    if T.Scope.classify(race[3],title,T.R.region(race[2]))==T.Scope.P2P:return False
    if _prior_monday_valid(data):return True
    race,rows,title,raw=data
    source=str(raw).rsplit(":",1)[-1]
    reviewed={"942175":("2026-10-07","Sedgefield","chase"),"780909":("2021-03-24","Tipperary","nhflat"),"917073":("2026-04-06","Cork","nhflat"),"917074":("2026-04-06","Cork","nhflat"),"780054":("2021-03-15","Punchestown","nhflat"),"839960":("2023-05-04","Tipperary","nhflat"),"881647":("2024-11-12","Fairyhouse","nhflat")}.get(source)
    if not reviewed:return False
    day,course,kind=reviewed
    kinds={"chase":{"chase","steeplechase"},"nhflat":{"nhflat","nationalhuntflat","nhf"}}
    if race[1]!=day or T.venue(race[2])!=T.venue(course) or T.V.n(race[3]).lower() not in kinds[kind]:return False
    if "pointtopoint" not in T.V.n(title).lower():return False
    return _prior_monday_valid((race,rows,"Verified licensed Rules race",raw))
T.valid_field=monday_reviewed_rules_field

# Use the common scope decision at every import gate; existing reviewed
# exceptions remain restricted to their verified IDs and dates.
def rules_scope(date,course,kind,title,raw):
    from scripts import rules_race_scope as S
    scope=S.classify(kind,title,T.R.region(course))
    if scope!=S.REVIEW:return scope
    reviewed=SATURDAY_RULES_REVIEW.get(str(raw or "").rsplit(":",1)[-1])
    if reviewed:
        day,co,region,typ=reviewed
        if date==day and T.venue(course)==T.venue(co) and T.R.region(course)==region and S.norm(kind) in {"NH Flat":{"nhflat","nationalhuntflat","nhf"},"Hurdle":{"hurdle"},"Chase":{"chase","steeplechase","hunterchase"}}[typ]:return S.RULES
    return scope
T.EVIDENCE=T.W/"stage248-evidence.json"
W,DB,OUT,DATA=T.W,T.DB,T.REPORT,T.DATA
CAND=DB/"candidate-hpr.sqlite"
T.S.M.TERMINAL.update({"co":"CO","carriedout":"CO","carried":"CO"})
from scripts import stage239_trial_hpr as H
H.H.UNFINISHED.update({"co","dq","su"})
old_terminal=H.terminal_for_hpr
H.terminal_for_hpr=lambda st: {"CO":"co","DQ":"dq","SU":"su"}.get(st,old_terminal(st))

def evidence():
    ev={"schema":"stage239-evidence-v1","target":TARGET,**{k:[] for k in ("fields","scope","aliases","people","abandoned","fixtures")}}
    for p in sorted(DATA.glob("stage*-evidence-????-??-??.json"))+sorted(DATA.glob("stage239-trial-evidence-????-??-??.json")):
        d=T.read(p,{})
        if d.get("schema")!="stage239-evidence-v1":continue
        for k in ("fields","scope","aliases","people","abandoned","fixtures"):
            ev[k].extend(x for x in d.get(k,[]) if (x.get("date",TARGET)<TARGET or (k=="scope" and d.get("target")==TARGET and x.get("date")==TARGET and x.get("classification")=="VERIFIED_DEBUTANT")) and T.source_urls(x) and x.get("verified_by") in ("external_review","provider_crosscheck"))
    for k in ("fields","scope","aliases","people","abandoned","fixtures"):
        ev[k]=list({T.digest(x):x for x in ev[k]}.values())
    T.dump(T.EVIDENCE,ev)
    return ev

def restore():
    m=T.read(DB/"manifest.json"); assert m==T.read(W/"evidence/manifest.json")
    assert m["target_exclusive"] in (PREV,TARGET),("INCOMPATIBLE_CHECKPOINT",m["target_exclusive"])
    for v in T.VIEWS:
        db=DB/v/"candidate.sqlite"; ref=DB/v/"candidate-reference.csv"; meta=m["views"][v]
        assert T.sha(db)==meta["database_sha256"] and T.sha(ref)==meta["reference_sha256"]
        with sqlite3.connect(db) as c:
            assert c.execute("pragma quick_check").fetchone()==("ok",)
            assert c.execute("select max(race_date),count(*) from historical_races").fetchone()==(meta["through"],meta["races"])
            assert meta["through"]>=BASE and meta["through"]<TARGET
    if CAND.is_file():
        assert T.sha(CAND)==m.get("candidate_hpr_sha256"),"HPR_CHECKPOINT_HASH_MISMATCH"
    return m

def gap(row):
    return row["status"] in ("MISSING_FORM","MISSING_EARLIER_FORM","MISSING_MONDAY_START","POSSIBLE_DEBUT","OVERLAP_PRIOR_HISTORY_UNVERIFIED","OVERLAP_IDENTITY_CONFLICT","MISSING_MONTHLY_CAREER","MONTHLY_CAREER_CONFLICT")

def reviews(active,ov,ev):
    # Every scope exception must continue to match the current declaration.
    # A previous review is not sufficient if a horse ID or pedigree changes.
    cards={str(h["horse_id"]):h for h in active}
    def exact_scope(e):
        h=cards.get(str(e.get("horse_id")))
        return bool(h and T.V.n(h["horse"])==T.V.n(e.get("horse")) and all(e.get(k) and h.get(k) and T.E.parent(e[k])==T.E.parent(h[k]) for k in ("sire","dam")))
    ev={**ev,"scope":[e for e in ev.get("scope",[]) if exact_scope(e)]}
    out={}
    for v in T.VIEWS:
        original_scan=T.E.scan
        try:
            T.E.scan=lambda db,rows,target:original_scan(db,rows,PREV)
            rr=T.audit(DB/v/"candidate.sqlite",DB/v/"candidate-reference.csv",active,ov,False,ev)[0]
        finally:T.E.scan=original_scan
        for r in rr:
            if r["status"]=="PENDING_SAME_DAY_RESULT" and (not r.get("eligible_latest") or not r.get("expected") or r["expected"]>=PREV):
                r["status"]="OVERLAP_PRIOR_HISTORY_UNVERIFIED"
            # No history alone does not establish a debut. Only existing exact
            # identity-reviewed scope records can discharge this condition.
            if r["status"]=="MISSING_FORM" and not r.get("eligible_latest"):
                card=next(x for x in active if x["horse_id"]==r["horse_id"])
                for e in ev.get("scope",[]):
                    if e.get("classification")=="VERIFIED_OVERSEAS_ONLY" and e.get("horse_id")==r["horse_id"] and e.get("date")==r.get("expected") and e.get("earlier_rules_reviewed") is True and all(T.E.parent(e.get(k))==T.E.parent(card.get(k)) and e.get(k) for k in ("sire","dam")) and T.V.n(e.get("horse"))==T.V.n(card.get("horse")):
                        r["status"]="OVERSEAS_FORM_EXCLUDED";r["scope_sources"]=e["sources"];break
            if r["status"]=="POSSIBLE_DEBUT":
                card=next(x for x in active if x["horse_id"]==r["horse_id"])
                for e in ev.get("scope",[]):
                    if e.get("classification")=="VERIFIED_DEBUTANT" and e.get("horse_id")==r["horse_id"] and T.V.n(e.get("horse"))==T.V.n(card.get("horse")) and all(T.E.parent(e.get(k))==T.E.parent(card.get(k)) and e.get(k) for k in ("sire","dam")):
                        r["status"]="VERIFIED_DEBUTANT";break
            if r["status"] in ("POINT_TO_POINT_EXCLUDED","FRENCH_FORM_EXCLUDED"):
                proof=next((x for x in ev.get("scope",[]) if x.get("horse_id")==r["horse_id"] and x.get("date")==r.get("expected") and x.get("prior_date")),None)
                if proof and r.get("eligible_latest")!=proof["prior_date"]:
                    r["status"]="MISSING_FORM"
            # Exact reviewed void for Saturday's Turn And Finish. The public
            # result is void, not a missing completed start. Require the exact
            # current pedigree and an independently corroborated prior start.
            if TARGET=="2026-12-05" and r["horse_id"]=="hrs_44232769" and r["status"]=="MISSING_FORM" and r.get("expected")=="2026-11-10":
                h=cards[str(r["horse_id"])]
                proofs=[p for p in ev.get("abandoned",[]) if p.get("horse_id")==r["horse_id"] and p.get("race_id")=="947824" and p.get("date")==r["expected"] and T.source_urls(p) and exact_scope(p)]
                if len(proofs)==1:
                    p=proofs[0]
                    refs=T.refmap(DB/v/"candidate-reference.csv")
                    matches=[]
                    with sqlite3.connect(DB/v/"candidate.sqlite") as c:
                        for rid, in c.execute("select distinct u.race_id from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and (u.horse_source_id=? or u.horse_name_norm=?)",(p["prior_date"],h["horse_id"],T.I.normname(h["horse"]))):
                            full=T.get_full(c,rid)
                            if not full or not T.eligible_ref(refs.get(rid)) or T.venue(full[0][2])!=T.venue(p["prior_course"]):continue
                            matches.extend(x for x in full[1] if T.E.exact(h,T.V.aid(x)) and not T.V.conflict(h,T.V.aid(x)) and list(T.V.st(x))==p["prior_outcome"])
                    if len(matches)==1 and r.get("eligible_latest")==p["prior_date"]:
                        r["status"]="VERIFIED_VOID_EXCLUDED";r["scope_sources"]=p["sources"]
            if any(o["horse_id"]==r["horse_id"] and o["status"]=="OVERLAP_IDENTITY_CONFLICT" for o in ov):r["status"]="OVERLAP_IDENTITY_CONFLICT"
        # Date-specific audit exception only: externally confirmed void is not
        # a completed start. Require exact identity, exact void field and the
        # previous eligible result in the private database before clearing.
        if TARGET=="2026-12-04":
            cards={str(h["horse_id"]):h for h in active}
            for r in rr:
                if r["horse_id"]!="hrs_50065575" or r.get("expected")!="2026-11-10" or r["status"]!="MISSING_FORM":continue
                h=cards[r["horse_id"]]
                proofs=[x for x in ev.get("abandoned",[]) if x.get("horse_id")==r["horse_id"] and x.get("race_id")=="947824" and x.get("date")==r["expected"] and T.source_urls(x) and all(T.E.parent(h.get(k))==T.E.parent(x.get(k)) for k in ("sire","dam"))]
                if len(proofs)!=1:continue
                p=proofs[0];refs=T.refmap(DB/v/"candidate-reference.csv")
                with sqlite3.connect(DB/v/"candidate.sqlite") as c:
                    def exact_rows(day,course):
                        found=[]
                        for rid, in c.execute("select distinct u.race_id from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and (u.horse_source_id=? or u.horse_name_norm=?)",(day,h["horse_id"],T.I.normname(h["horse"]))):
                            race,rows=T.get_full(c,rid)
                            if T.venue(race[2])!=T.venue(course) or not T.eligible_ref(refs.get(rid)):continue
                            for u in rows:
                                if T.E.exact(h,T.V.aid(u)) and not T.V.conflict(h,T.V.aid(u)):found.append((rid,T.V.st(u)))
                        return found
                    void=exact_rows(p["date"],p["course"]);prior=exact_rows(p["prior_date"],p["prior_course"])
                if len(void)==1 and str(refs[void[0][0]].get("source_race_id"))=="947824" and void[0][1]==("UNKNOWN",None) and len(prior)==1 and list(prior[0][1])==p["prior_outcome"] and r.get("eligible_latest")==p["prior_date"]:
                    r["status"]="VERIFIED_VOID_EXCLUDED";r["scope_sources"]=p["sources"]
                    print("FRIDAY_VOID_VERIFIED",json.dumps({"view":v,"horse":h["horse"],"void":void,"prior":prior}),flush=True)
        out[v]=rr
    return out

def recent_archive_recovery(active, review):
    """Use complete verified local fields with exact archived declaration IDs first."""
    wanted={r["horse_id"] for rr in review.values() for r in rr if gap(r)}
    dates={r["expected"] for rr in review.values() for r in rr if gap(r) and r.get("expected") and T.S.BASE<r["expected"]<PREV}
    if not dates:return []
    root=W/"stage248-recent-archive";root.mkdir(exist_ok=True)
    for name in ("racecards.json","racecards-archive.json"):
        if (DATA/name).is_file():shutil.copy2(DATA/name,root/name)
    if (DATA/"stage178-history-evidence").is_dir():
        shutil.copytree(DATA/"stage178-history-evidence",root/"stage178-history-evidence",dirs_exist_ok=True)
    (root/"racing-results").mkdir(exist_ok=True)
    for d in dates:
        p=DATA/"racing-results"/(d+".json")
        if p.is_file():shutil.copy2(p,root/"racing-results"/p.name)
    T.S.build(root,PREV)
    for p in (root/T.S.LEDGER).glob("*.json"):
        doc=T.read(p)
        doc["races"]=[x for x in doc["races"] if any(str(h["card"]["horse_id"]) in wanted for h in x["runners"])]
        T.dump(p,doc)
    actions=[]
    for v in T.VIEWS:
        actions.extend({"view":v,"route":"LOCAL_VERIFIED_DECLARATION_ARCHIVE",**x} for x in T.S.append(DB/v/"candidate.sqlite",DB/v/"candidate-reference.csv",TARGET,root=root))
    return actions

def retained_source_version():
    """New canonical recovery is explicitly pinned; old historical replay stays V135."""
    if os.environ.get("CANONICAL_HISTORY_REQUIRED")=="1":
        from scripts.canonical_history_source import read_pointer
        return read_pointer()["version"]
    return 135

def retained_kaggle_source():
    """Restore the pinned private source only when targeted recovery needs it.
    No internet dataset downloads from daily recovery, ever.
    """
    import subprocess
    root=W/"retained-kaggle";src=root/"source";sealed=root/"sealed"
    canonical=os.environ.get("CANONICAL_HISTORY_REQUIRED")=="1"
    pointer=None
    if canonical:
        from scripts.canonical_history_source import read_pointer
        pointer=read_pointer()
    if (root/"verified").is_file():
        if canonical:assert (root/"verified").read_text()==pointer["source_handle"],"CANONICAL_RETAINED_RAW_VERSION_MISMATCH"
        return str(src.resolve())
    if not os.environ.get("HISTORY_BACKUP_PASSPHRASE"):raise RuntimeError("RETAINED_SOURCE_SECRET_MISSING")
    repo=os.environ["GITHUB_REPOSITORY"]
    release=None
    for version in ((pointer['version'],) if canonical else (135,134,132)):
        tag="stage248-kaggle-source-v"+str(version)
        # Direct ID for the verified retained v135 release; do not rely on
        # paginated listing of drafts. The recovery job has draft access.
        if canonical:
            q=subprocess.run(["gh","api",f"repos/{repo}/releases/{pointer['raw_source_release_id']}"],capture_output=True,text=True,timeout=60)
            if q.returncode:raise RuntimeError("CANONICAL_RETAINED_RAW_RELEASE_ACCESS_FAILED")
            raw=q.stdout.strip()
        elif version==135:
            q=subprocess.run(["gh","api",f"repos/{repo}/releases/466435839"],capture_output=True,text=True,timeout=60)
            if q.returncode:raise RuntimeError("RETAINED_V135_RELEASE_ACCESS_FAILED")
            raw=q.stdout.strip()
        else:
            raw=subprocess.check_output(["gh","api","--paginate",f"repos/{repo}/releases?per_page=100","--jq",'.[] | select(.tag_name=="'+tag+'")'],timeout=60,text=True).strip()
        if raw:
            release=json.loads(raw)
            if release.get("tag_name")!=tag:raise RuntimeError("RETAINED_KAGGLE_RELEASE_TAG_MISMATCH")
            break
    if release is None:raise RuntimeError("RETAINED_KAGGLE_SOURCE_NOT_READY_OR_DRAFT_NOT_VISIBLE")
    handle="deltaromeo/horse-racing-results-ukireland-2015-2025/versions/"+str(version)
    print("STAGE248_SOURCE_RELEASE_VISIBLE",version,release.get("id"),flush=True)
    if release.get("draft") is not True:raise RuntimeError("RETAINED_KAGGLE_NOT_PRIVATE_DRAFT")
    assets={a["name"]:a for a in release["assets"]}
    parts=sorted(n for n in assets if n.startswith("source.tar.gz.gpg.part-"))
    names=parts+["SHA256SUMS","source-manifest.json"]
    if not parts or any(n not in assets for n in names):raise RuntimeError("RETAINED_KAGGLE_ASSETS_INCOMPLETE")
    sealed.mkdir(parents=True,exist_ok=True);src.mkdir(parents=True,exist_ok=True)
    for n in names:
        with (sealed/n).open("wb") as f:
            subprocess.run(["gh","api",f"repos/{repo}/releases/assets/{assets[n]['id']}","-H","Accept: application/octet-stream"],stdout=f,check=True,timeout=420)
        if (sealed/n).stat().st_size!=assets[n]["size"]:raise RuntimeError("RETAINED_KAGGLE_ASSET_SIZE")
    subprocess.run(["sha256sum","--check","--strict","SHA256SUMS"],cwd=sealed,check=True,timeout=180)
    print("STAGE248_SOURCE_ARCHIVE_HASHES_OK",version,flush=True)
    if canonical and T.sha(sealed/"source-manifest.json")!=pointer["raw_source_manifest_sha256"]:raise RuntimeError("CANONICAL_RAW_MANIFEST_HASH_MISMATCH")
    m=T.read(sealed/"source-manifest.json")
    if m.get("schema")!="stage248-kaggle-source-v1" or m.get("handle")!=handle:raise RuntimeError("RETAINED_KAGGLE_VERSION_MISMATCH")
    env=dict(os.environ);env["STAGE248_SEALED"]=str(sealed.resolve());env["STAGE248_SOURCE"]=str(src.resolve());env["GNUPGHOME"]=str((root/"gnupg").resolve())
    (root/"gnupg").mkdir(mode=0o700,exist_ok=True)
    subprocess.run(["bash","-c",'set -euo pipefail; cat "$STAGE248_SEALED"/source.tar.gz.gpg.part-* | gpg --batch --yes --no-symkey-cache --pinentry-mode loopback --passphrase-fd 3 --decrypt 3<<<"$HISTORY_BACKUP_PASSPHRASE" | tar -xz -C "$STAGE248_SOURCE"'],env=env,check=True,timeout=420)
    expected={x["path"]:x for x in m["files"]}
    actual={x.relative_to(src).as_posix():x for x in src.rglob("*") if x.is_file()}
    if actual.keys()!=expected.keys():raise RuntimeError("RETAINED_KAGGLE_FILE_SET_MISMATCH")
    for n,x in actual.items():
        if x.is_symlink() or x.stat().st_size!=expected[n]["bytes"] or T.sha(x)!=expected[n]["sha256"]:raise RuntimeError("RETAINED_KAGGLE_FILE_HASH_MISMATCH")
    (root/"verified").write_text(handle)
    print("STAGE248_REUSED_PINNED_KAGGLE",json.dumps({"version":version,"files":len(actual),"fallback":version==132,"candidate_only":version==135,"maximum_approved_date":"2026-11-20" if version==132 else None}),flush=True)
    return str(src.resolve())

def monthly_compare(active,index):
    return {v:Monthly.compare(T,index,active,DB/v/"candidate.sqlite",DB/v/"candidate-reference.csv",PREV) for v in T.VIEWS}

def monthly_tasks(rr,monthly):
    result={v:list(rows) for v,rows in rr.items()}
    for v,rows in monthly.items():
        byid={str(x["horse_id"]):x for x in rr[v]}
        for x in rows:
            for d in sorted({z["date"] for z in x["missing_starts"]}):
                if str(x["horse_id"]) in byid:
                    base=byid[str(x["horse_id"])]
                    if not any(str(y["horse_id"])==str(x["horse_id"]) and y.get("expected")==d and gap(y) for y in result[v]):
                        result[v].append({**base,"expected":d,"status":"MISSING_FORM","monthly_candidate":True})
    return result

def monthly_gate(rr,monthly):
    for v,rows in monthly.items():
        byid={str(x["horse_id"]):x for x in rows}
        for r in rr[v]:
            x=byid[str(r["horse_id"])]
            if x["missing_starts"] and not gap(r):r["status"]="MISSING_MONTHLY_CAREER"
            if x["conflicts"] and not gap(r):r["status"]="MONTHLY_CAREER_CONFLICT"
            r["monthly_missing_starts"]=len(x["missing_starts"])
            r["monthly_conflicts"]=len(x["conflicts"])
            r["monthly_rich_feature_gaps"]=len(x["richer_source_fields"])
    return rr

def transfer_verified_legacy(active,monthly):
    # Only the independently audited December 3 transfer candidates; do not
    # use a legacy audit for a different date or overwrite current history.
    if TARGET!="2026-12-03" or not monthly:return []
    from scripts import stage248_legacy_gap_audit as L
    q=DB/"stage248-legacy-transfer-46949510265.json"
    if q.is_file():return T.read(q,[])
    repo=os.environ["GITHUB_REPOSITORY"];run=46949510265
    meta=json.loads(subprocess.check_output(["gh","api",f"repos/{repo}/actions/runs/{run}"],text=True,timeout=45))
    assert meta["conclusion"]=="success" and meta["status"]=="completed" and meta["head_branch"]=="main" and meta["path"]==".github/workflows/stage248-legacy-gap-audit.yml"
    work=W/"legacy-transfer";report=work/"report";report.mkdir(parents=True,exist_ok=True)
    subprocess.run(["gh","run","download",str(run),"--repo",repo,"--name","stage248-legacy-gap-audit-2026-12-03","--dir",str(report)],check=True,timeout=90)
    assert T.read(report/"summary.json")["target"]==TARGET
    wanted={(v,str(r["horse_id"]),x["date"],str(x["source_race_id"])) for v,rows in monthly.items() for r in rows for x in r["missing_starts"]}
    cards={str(r["horse_id"]):r for r in active}
    plans=[]
    for r in T.read(report/"matches.json",[]):
        k=(r["destination_view"],str(r["horse_id"]),r["date"],str(r["source_race_id"]))
        if k not in wanted or r["backup"]!="previous_reconciled" or r["status"]!="TRANSFER_CANDIDATE":continue
        valid=[x for x in r["matches"] if all(x.get(f) for f in ("exact_identity","same_slot","same_source_race_id","eligible","complete_field","field_signature"))]
        if len(valid)==1:plans.append((r,valid[0]))
    actions=[]
    if plans:
        L.ROOT=work
        root,m=L.restore(46292321767,"stage238d-three-refusal-repairs-46292321767",462549521,"stage238d-history-46292321767-1","previous_reconciled")
        seen=set()
        try:
            for r,x in plans:
                sv,dv=r["source_view"],r["destination_view"];rid=x["historical_race_id"]
                assert sv in T.VIEWS and dv in T.VIEWS
                refs=T.refmap(root/"restored"/sv/"candidate-reference.csv");ref=refs.get(rid)
                if not T.eligible_ref(ref):continue
                with sqlite3.connect((root/"restored"/sv/"candidate.sqlite").resolve().as_uri()+"?mode=ro",uri=True) as c:
                    full=T.get_full(c,rid)
                if not full:continue
                race,rows=full;data=(race,[u for u in rows if T.V.st(u)[0]!="NR"],ref.get("race_name"),ref.get("source_race_id"))
                if not T.valid_field(data) or T.digest(data)!=x["field_signature"]:continue
                if race[1]!=r["date"] or T.venue(race[2])!=T.venue(r["course"]) or str(ref.get("source_race_id") or "").rsplit(":",1)[-1]!=str(r["source_race_id"]):continue
                if sum(T.E.exact(cards[str(r["horse_id"])],T.V.aid(u)) for u in data[1])!=1:continue
                key=(dv,T.digest(data))
                if key in seen:continue
                seen.add(key)
                status=T.merge_field(DB/dv/"candidate.sqlite",DB/dv/"candidate-reference.csv",data)
                actions.append({"route":"VERIFIED_LEGACY_TRANSFER","view":dv,"race_id":rid,"status":status})
        finally:shutil.rmtree(root,ignore_errors=True)
    T.dump(q,actions);T.dump(OUT/"legacy-transfer.json",actions)
    print("STAGE248_LEGACY_TRANSFER",json.dumps(actions),flush=True)
    return actions

# Dec 3 priority: enrich the exact jumps census from the checksum-verified
# monthly source. Keep every accepted fact, never overwrite nonblank fields.
JUMPS_PRIORITY={"Thurles","Market Rasen","Wincanton","Leicester"}

def jumps_source_fields(src,keys):
    dates={k[0] for k in keys}
    groups=C.defaultdict(lambda:C.defaultdict(list)); meta=C.defaultdict(list)
    for fn,opener in T.I.source_iter(src):
      with opener() as f:
        rd=csv.DictReader(f); m=T.I.mapping(rd.fieldnames or [])
        if not all(m.get(k) for k in ('race_date','race_id','course','horse','finish')):continue
        for row in rd:
          d=T.I.value(row,m,'race_date')[:10]
          if d not in dates:continue
          if (d,T.venue(T.I.value(row,m,'course')),str(T.I.value(row,m,'race_id'))) not in keys:continue
          def v(k):return T.I.value(row,m,k) or None
          def number(k):return T.V.num(v(k))
          def integer(k):return int(number(k)) if number(k) is not None else None
          raw,co,h=v('race_id'),v('course'),v('horse')
          if not all((raw,co,h)):continue
          rid=T.I.SOURCE+':'+d+':'+T.I.normhead(co)+':'+re.sub('[^a-zA-Z0-9_-]','',raw)[:90]
          hid=v('horse_id'); key='id:'+hid if hid else 'name:'+T.I.normname(h)
          pos,o=T.I.intpos(v('finish')); dist=T.I.distance_f(v('distance'),m['distance'] or '') if m.get('distance') else None
          title=next((str(row.get(k) or '').strip() for k in rd.fieldnames if T.I.normhead(k) in ('race_name','race_title','race_description','title') and str(row.get(k) or '').strip()),None)
          facts=[rid,d,co,v('race_type'),v('surface'),dist,v('going'),v('race_class'),T.I.SOURCE,title,raw]
          if facts not in meta[rid]:meta[rid].append(facts)
          run=[rid,key,hid,h,T.I.normname(h),v('country'),v('foaled'),pos,o,v('trainer'),v('jockey'),number('rating'),T.I.weight_lbs(v('weight')),T.I.odds(v('sp')),integer('draw'),integer('age'),v('sex'),v('sire'),v('dam'),number('rpr'),number('ts'),v('comment'),v('beaten')]
          if run not in groups[rid][key]:groups[rid][key].append(run)
    return groups,meta

def jumps_source_self_test():
    # Exercise the actual CSV path, schema mapping, field assembly and
    # historical identity checks before processing millions of source rows.
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/"fixture.csv"
        header=["race_date","race_id","course","horse","horse_id","finish","race_name","race_type","surface","distance_f","going","trainer","jockey","sire","dam","rpr","ts","comment","beaten_lengths"]
        rows=[
            ["2026-10-08","test-1","Thurles","Fixture One","id1","1","Fixture Hurdle","Hurdle","Turf","16","Good","Trainer A","Jockey A","Sire A","Dam A","120","100","Led late","0"],
            ["2026-10-08","test-1","Thurles","Fixture Two","id2","2","Fixture Hurdle","Hurdle","Turf","16","Good","Trainer B","Jockey B","Sire B","Dam B","118","98","Stayed on","2"],
            ["2026-10-08","test-other","Thurles","Unrelated","id3","1","Unrelated Hurdle","Hurdle","Turf","16","Good","Trainer C","Jockey C","Sire C","Dam C","110","90","Led","0"]
        ]
        with p.open("w",newline="",encoding="utf-8") as fh:
            w=csv.writer(fh);w.writerow(header);w.writerows(rows)
        groups,meta=jumps_source_fields(p,{("2026-10-08",T.venue("Thurles"),"test-1")})
        assert len(groups)==len(meta)==1,"JUMPS_CSV_SCOPE_TEST"
        rid=next(iter(groups));race,md=T.V.merge_values(meta[rid])
        runs=[T.V.merge_values(x)[0] for x in groups[rid].values()]
        assert not md and len(runs)==2 and T.valid_field((race[:9],runs,race[9],race[10])),"JUMPS_COMPLETE_FIELD_TEST"
        row=next(x for x in runs if x[2]=="id1")
        assert T.E.exact({"horse":"Fixture One","horse_id":"id1","sire":"Sire A","dam":"Dam A"},T.V.aid(row)),"JUMPS_IDENTITY_TEST"
        assert row[19:23]==[120.0,100.0,"Led late","0"],"JUMPS_FEATURE_TEST"
        key=jumps_identity_key(T.V.aid(row));blankrow=list(row);blankrow[2]=None;blankrow[1]="name:fixtureone"
        fixture={rid:{"one":[blankrow]}}
        resolved,n=jumps_fill_source_ids(fixture,{key:{"id1"}})
        assert n==1 and resolved[rid]["one"][0][2]=="id1" and fixture[rid]["one"][0][2] is None,"JUMPS_VERIFIED_ID_FILL_TEST"
        unresolved,n=jumps_fill_source_ids(fixture,{key:{"id1","id2"}})
        assert n==0 and unresolved[rid]["one"][0][2] is None,"JUMPS_AMBIGUOUS_ID_HOLD_TEST"
    print("STAGE248_JUMPS_CSV_SELF_TEST_PASS",flush=True)

def jumps_identity_key(h):
    # IDs may be recovered only from the same name AND both exact parents.
    from scripts import horse_identity_policy as Identity
    return Identity.pedigree_key(h)

def jumps_identity_index(active,groups):
    names={T.I.normname(row[3]) for gg in groups.values() for vv in gg.values() for row in vv if T.blank(row[2]) and jumps_identity_key(T.V.aid(row))}
    class ProfileIndex(C.defaultdict):
        def __init__(self):
            super().__init__(set);self.profiles=C.defaultdict(list)
        def add_profile(self,h):
            key=jumps_identity_key(h)
            if key and h.get("horse_id"):
                hid=str(h["horse_id"])
                self[key].add(hid);self.profiles[hid].append(dict(h))
    index=ProfileIndex()
    def add(h):index.add_profile(h)
    for h in active:add(h)
    for view in T.VIEWS:
        db=DB/view/"candidate.sqlite";refs=T.refmap(DB/view/"candidate-reference.csv")
        with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as c:
            for name in sorted(names):
                for horse,hid,sire,dam,rid in c.execute("select u.horse_name,u.horse_source_id,u.sire,u.dam,u.race_id from historical_runs u join historical_races r on r.id=u.race_id where u.horse_name_norm=? and u.horse_source_id is not null and r.race_date<?",(name,TARGET)):
                    if T.eligible_ref(refs.get(rid)):add({"horse":horse,"horse_id":hid,"sire":sire,"dam":dam})
    return index

def jumps_fill_source_ids(groups,index):
    # Preserve source rows and provenance; never invent or overwrite an ID.
    out={};filled=0
    for rid,gg in groups.items():
        out[rid]={}
        for key,vv in gg.items():
            rows=[]
            for original in vv:
                row=list(original)
                ids=index.get(jumps_identity_key(T.V.aid(row)),set())
                if T.blank(row[2]) and len(ids)==1:
                    hid=next(iter(ids))
                    # The normalised key is a candidate lookup, not proof.
                    # Retain explicit country checks against every known profile.
                    profiles=getattr(index,"profiles",{}).get(hid,[])
                    if hasattr(index,"profiles") and (not profiles or not any(T.E.exact(T.V.aid(row),p) for p in profiles) or any(T.E.Identity.conflict_value(T.V.aid(row).get(k),p.get(k)) for p in profiles for k in ("horse","sire","dam"))):
                        rows.append(row);continue
                    row[2]=hid;row[1]="id:"+row[2];filled+=1
                rows.append(row)
            out[rid][key]=rows
    return out,filled

def jumps_archive_exact(rid,groups,meta,archives):
    # A trusted archived final field can independently corroborate outcomes
    # even if its own identity metadata is incomplete. Source IDs must have
    # been independently resolved; reject explicit pedigree or SP conflicts.
    race,md=T.V.merge_values(meta[rid])
    if md:return None,["SOURCE_RACE_CONFLICT"]
    by=T.A.source_field(groups,rid);options=[];reasons=[]
    for actual,af in archives.get(race[1],[]):
        if T.venue(actual.get("course"))!=T.venue(race[2]) or set(af)!=set(by):continue
        if not T.S.trusted(actual) or not T.V.verify_archive(actual,af,{}):continue
        if any(T.V.conflict(T.V.aid(row),af[name]) for name,vv in by.items() for row in vv):
            reasons.append("ARCHIVE_PEDIGREE_CONFLICT");continue
        if any(row[13] is not None and T.V.M.sp_decimal(af[name].get("sp")) is not None and abs(row[13]-T.V.M.sp_decimal(af[name].get("sp")))>1e-7 for name,vv in by.items() for row in vv):
            reasons.append("ARCHIVE_PRICE_CONFLICT");continue
        data,why=T.V.build_source(rid,groups,meta,actual,af,{})
        if data and T.valid_field(data):
            options.append(data)
        else:reasons.append(str(why).split(":")[0])
    unique={T.digest(x):x for x in options}
    if len(unique)==1:return next(iter(unique.values())),reasons
    if len(unique)>1:reasons.append("AMBIGUOUS_ARCHIVED_FIELD")
    return None,reasons

# Public field order corroborated by Sporting Life plus Racing Post (Fairyhouse)
# and Racing Bot (Clonmel). Preserve existing facts, and allow only equivalent
# representations of these exact two independently reviewed race metadata rows.
JUMPS_METADATA_REVIEW={
    "946918":("2026-11-03","fairyhouse",["Ceroc","Urbs Intacta Manet","Mistyburn","Ad Caelum","Hit The Frame","Schiehallion","Andyourbirdcansing"],"Chase",24+90/220,
        ["https://www.sportinglife.com/racing/results/2026-11-03/fairyhouse/946918/adare-manor-opportunity-handicap-chase","https://www.racingpost.com/results/182/fairyhouse/2026-11-03/932383/"]),
    "946905":("2026-11-05","clonmel",["Rokanako","Le Vent D'ex","S T Hamo","Kinbara Fiftyfifty","Don't Hold Back","Our Sonny","Pros And Cons","Dunville Destiny","Highland Call","Carleys Lilly","N Kelleher"],"Hurdle",16+157/220,
        ["https://www.sportinglife.com/racing/results/2026-11-05/clonmel/946905/connolly-s-red-mills-irish-ebf-auction-median-maiden-hurdle","https://theracingbot.com/results/2026-11-05/race-clonmel-125"])
}

def jumps_reconcile_metadata(db,ref,data,key):
    verified=JUMPS_METADATA_REVIEW.get(str(key[2]))
    if not verified:return "HELD_RACE_METADATA_CONFLICT",{}
    day,course,names,kind,distance,sources=verified
    race,runs,title,raw=data
    public={T.V.n(h):("FINISHED",i) for i,h in enumerate(names,1)}
    if (day,course)!=key[:2] or {T.V.n(x[3]):T.V.st(x) for x in runs}!=public:return "HELD_PUBLIC_FIELD_MISMATCH",{}
    refs=T.refmap(ref);matches=[]
    with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as c:
        for rid,cname in c.execute("select id,course from historical_races where race_date=?",(day,)):
            if T.venue(cname)!=course or not T.eligible_ref(refs.get(rid)):continue
            full=T.get_full(c,rid)
            if not full:continue
            oldrace,oldruns=full
            old=[x for x in oldruns if T.V.st(x)[0]!="NR"]
            by={T.V.n(x[3]):x for x in runs}
            if not old or len(old)!=len({T.V.n(x[3]) for x in old}):continue
            if all(T.V.n(x[3]) in by and T.E.exact(T.V.aid(x),T.V.aid(by[T.V.n(x[3])])) and T.V.st(x)==public[T.V.n(x[3])] for x in old):
                matches.append(oldrace)
    if len(matches)!=1:return "HELD_NONUNIQUE_REVIEWED_FIELD",{"matches":len(matches)}
    old=matches[0];adjusted=list(race);conflicts=[]
    for i,name in ((3,"race_type"),(4,"surface"),(5,"distance"),(6,"going"),(7,"race_class")):
        a,b=old[i],race[i]
        if T.blank(a) or T.blank(b) or str(a)==str(b):continue
        equivalent=T.V.n(str(a))==T.V.n(str(b))
        if i==3:equivalent=equivalent and T.V.n(a)==T.V.n(kind)
        if i==4:equivalent=equivalent and T.V.n(a)=="turf"
        if i==5:
            try:equivalent=abs(float(a)-float(b))<0.000001 or (abs(float(a)-distance)<=0.005 and abs(float(b)-distance)<=0.005)
            except (TypeError,ValueError):equivalent=False
        if equivalent:adjusted[i]=a
        else:conflicts.append(name)
    if conflicts:return "HELD_SUBSTANTIVE_METADATA_CONFLICT",{"columns":conflicts,"sources":sources}
    status=T.merge_field(db,ref,(adjusted,runs,title,raw))
    return status,{"sources":sources,"preserved_existing_metadata":True}

def jumps_monthly_merge(active,monthly,source,version,allowed_courses=None,*,bulk_index=None):
    """One retained-source merge across the complete audited census when bulk_index is supplied.
    The original date/meeting-specific callers retain their existing restrictions.
    """
    bulk=bulk_index is not None
    assert version==retained_source_version() and (bulk or (version==135 and (TARGET=="2026-12-03" or (TARGET=="2026-12-04" and set(allowed_courses or ())=={"Newcastle (AW)","Dundalk (AW)"}))))
    cards={str(x["horse_id"]):x for x in active if bulk or x.get("course") in (allowed_courses or JUMPS_PRIORITY)}
    assert cards,"EMPTY_JUMPS_CENSUS"
    if bulk:
        assert allowed_courses is None and len(cards)==len(active)
        assert bulk_index["version"]==version and bulk_index["cutoff"]==PREV
        assert (W/"retained-kaggle"/"verified").read_text().endswith("/"+str(version))
        assert all({str(r["horse_id"]) for r in monthly[v]}==set(cards) for v in T.VIEWS),"INCOMPLETE_BULK_CENSUS"
    wanted={v:C.defaultdict(dict) for v in T.VIEWS}
    for v in T.VIEWS:
        for x in monthly[v]:
            hid=str(x["horse_id"])
            if hid not in cards:continue
            for kind in ("missing_starts","richer_source_fields"):
                for r in x[kind]:
                    key=(r["date"],T.venue(r["course"]),str(r["source_race_id"]))
                    wanted[v][key].setdefault(hid,set()).add(kind)
        if bulk:
            # Include every uniquely identified source start, not only those
            # with one of the four fields covered by the original audit.
            for hid in cards:
                events=bulk_index["events"].get(hid,{})
                counts=C.Counter(tuple(next(iter(vv.values()))["slot"][:2]) for vv in events.values() if vv)
                for vv in events.values():
                    if len(vv)!=1:continue
                    fact=next(iter(vv.values()));slot=tuple(fact["slot"])
                    if counts[slot[:2]]!=1:continue
                    wanted[v][slot].setdefault(hid,set()).add("bulk_enrich")
    keys=set().union(*(set(x) for x in wanted.values()))
    groups,meta=jumps_source_fields(source,keys)
    # Work on missing-start fields only, using the existing verified checkpoints.
    missing_keys={key for v in T.VIEWS for key,focus in wanted[v].items() if any("missing_starts" in kinds for kinds in focus.values())}
    targeted={rid:gg for rid,gg in groups.items() if (meta[rid][0][1],T.venue(meta[rid][0][2]),str(meta[rid][0][10])) in missing_keys}
    known=jumps_identity_index(active,targeted)
    patched,filled=jumps_fill_source_ids(targeted,known)
    groups.update(patched)
    archives=T.V.archives(DATA,{key[0] for key in missing_keys})
    print("STAGE248_JUMPS_VERIFIED_SOURCE_IDS",filled,flush=True)
    bykey=C.defaultdict(list)
    for rid,rows in meta.items():
        first=rows[0];bykey[(first[1],T.venue(first[2]),str(first[10]))].append(rid)
    report=[];archive_cache={};exact_archive_cache={}
    for v in T.VIEWS:
        db=DB/v/"candidate.sqlite";ref=DB/v/"candidate-reference.csv"
        # First use the existing complete-field merge and its collision checks.
        for key,focus in sorted(wanted[v].items()):
            if not any("missing_starts" in kinds for kinds in focus.values()):continue
            ids=bykey.get(key,[])
            status="HELD_NONUNIQUE_SOURCE_RACE";diagnostics={"source_race_matches":len(ids)}
            route=f"PINNED_V{version}_COMPLETE_FIELD"
            if len(ids)==1:
                rid=ids[0];race,md=T.V.merge_values(meta[rid])
                rows=[];conflicts=C.Counter()
                for variants in groups[rid].values():
                    outcomes={T.V.st(x) for x in variants}
                    if len(outcomes)!=1:
                        conflicts["OUTCOME_VARIANTS"]+=1;continue
                    if next(iter(outcomes))[0]=="NR":continue
                    row,diffs=T.V.merge_values(variants)
                    if bulk and diffs:
                        # Optional feature disagreements cannot invalidate an
                        # otherwise complete source outcome field. Retain the
                        # original variants in the authenticated source; never
                        # choose a disputed value or overwrite an existing one.
                        optional={5,6,11,12,13,14,15,16,19,20,21,22}
                        for idx in set(diffs)&optional:row[idx]=None
                        diffs=[idx for idx in diffs if idx not in optional]
                    if diffs:
                        for idx in diffs:conflicts["RUNNER_COLUMN_"+str(idx)]+=1
                        continue
                    rows.append(row)
                data=(race[:9],sorted(rows,key=lambda x:x[1]),race[9],race[10])
                missing=[hid for hid,kinds in focus.items() if "missing_starts" in kinds]
                diagnostics.update({"race_metadata_conflict_columns":md,
                    "missing_race_metadata":[name for idx,name in ((3,"race_type"),(4,"surface"),(5,"distance"),(6,"going"),(9,"title")) if T.blank(race[idx])],
                    "runner_variant_conflicts":dict(conflicts),
                    "missing_runner_metadata":{name:sum(T.blank(row[idx]) for row in rows) for idx,name in ((2,"horse_id"),(9,"trainer"),(10,"jockey"),(17,"sire"),(18,"dam"))},
                    "source_runners":len(groups[rid]),"assembled_runners":len(rows),
                    "complete_positions":T.rank_complete({T.V.n(row[3]):T.V.st(row) for row in rows}),
                    "region_eligible":T.R.region(race[2]) in ("GB","IRELAND")})
                valid=not md and not conflicts and T.valid_field(data)
                if not valid:
                    # Reuse the established exact full-field archive corroboration
                    # route, not guesses or a relaxed complete-field validator.
                    if rid not in archive_cache:
                        try:
                            option,reasons=T.A.options(rid,groups,meta,DATA)
                            archive_cache[rid]=(option,reasons)
                        except (OSError,ValueError,KeyError,RuntimeError,TypeError) as e:
                            archive_cache[rid]=(None,["ARCHIVE_CHECK_"+type(e).__name__])
                    option,reasons=archive_cache[rid]
                    # Reports record reason categories, not raw source commentary.
                    diagnostics["archive_reasons"]=[str(x).split(":")[0] for x in reasons]
                    if option:
                        candidate=option[1]
                        if T.valid_field(candidate):
                            data=candidate;rows=data[1];valid=True;route=f"V{version}_ARCHIVE_CORROBORATED_FIELD"
                if not valid:
                    if rid not in exact_archive_cache:
                        exact_archive_cache[rid]=jumps_archive_exact(rid,groups,meta,archives)
                    candidate,reasons=exact_archive_cache[rid]
                    diagnostics["exact_archive_reasons"]=reasons
                    if candidate:
                        data=candidate;rows=data[1];valid=True;route=f"V{version}_VERIFIED_IDS_EXACT_ARCHIVE"
                if not valid:
                    status="HELD_INCOMPLETE_OR_CONFLICTING_KAGGLE_FIELD"
                elif not all(sum(T.E.exact(cards[hid],T.V.aid(row)) for row in rows)==1 for hid in missing):
                    status="HELD_SOURCE_IDENTITY"
                else:
                    status=T.merge_field(db,ref,data)
                    if status=="HELD_RACE_METADATA_CONFLICT" and str(key[2]) in JUMPS_METADATA_REVIEW:
                        status,detail=jumps_reconcile_metadata(db,ref,data,key)
                        diagnostics["reviewed_metadata"]=detail
            report.append({"view":v,"route":route,"date":key[0],"course":key[1],"source_race_id":key[2],"horse_ids":sorted(focus),"status":status,"diagnostics":diagnostics})
        # Populate only blank features on exactly matched existing historical runs.
        # A complete independent field is not needed to add a missing feature to an
        # already verified outcome. Require unique monthly source and DB match.
        refs=T.refmap(ref)
        with sqlite3.connect(db) as c:
            c.execute("pragma foreign_keys=ON")
            for key,focus in sorted(wanted[v].items()):
                ids=bykey.get(key,[])
                if len(ids)!=1:continue
                rid=ids[0];race,md=T.V.merge_values(meta[rid])
                # For an existing verified run, unrelated source metadata
                # variants do not invalidate every individual missing feature.
                # Never relax date/course/title/scope or identity/outcome.
                if (md and not bulk) or (bulk and set(md)&{0,1,2,3,9,10}) or rules_scope(race[1],race[2],race[3],race[9],race[10])!="RULES":continue
                source_rows=T.A.source_field(groups,rid)
                for hid,kinds in sorted(focus.items()):
                    if not ({"richer_source_fields","bulk_enrich"} & kinds):continue
                    card=cards[hid]
                    variants=source_rows.get(T.V.n(card["horse"]),[])
                    if not variants:continue
                    row,diffs=T.V.merge_values(variants)
                    if bulk:
                        if any(not T.E.exact(card,T.V.aid(x)) for x in variants):continue
                        if set(diffs)&{0,2,3,4,7,8,17,18} or len({T.V.st(x) for x in variants})!=1:continue
                    elif diffs:continue
                    if not T.E.exact(card,T.V.aid(row)) or T.V.st(row)[0] in ("UNKNOWN","NR"):continue
                    candidates=[]
                    for x in c.execute("select u.*,r.course from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and u.horse_name_norm=?",(key[0],T.I.normname(card["horse"]))):
                        old=list(x[:23])
                        if T.venue(x[23])==key[1] and T.eligible_ref(refs.get(old[0])) and T.E.exact(card,T.V.aid(old)) and T.E.exact(T.V.aid(row),T.V.aid(old)) and T.V.st(row)==T.V.st(old):
                            candidates.append(old)
                    if len(candidates)!=1:
                        report.append({"view":v,"route":f"PINNED_V{version}_FEATURES","date":key[0],"horse_id":hid,"status":"HELD_NONUNIQUE_EXISTING_RUN"});continue
                    old=candidates[0];changed=[]
                    cols=((19,"rpr"),(20,"topspeed"),(21,"race_comment"),(22,"beaten"))
                    if bulk:
                        # Keep every populated value and only take individual
                        # unambiguous fields. No name-only match, no rating
                        # defaults, no replacing a verified result.
                        names=[x[1] for x in c.execute("pragma table_info(historical_runs)")]
                        assert len(names)==23 and names[19:23]==["rpr","topspeed","race_comment","beaten"],"HISTORY_SCHEMA_DRIFT"
                        cols=tuple((i,names[i]) for i in (5,6,9,10,11,12,13,14,15,16,19,20,21,22))
                    for idx,col in cols:
                        if idx not in diffs and T.blank(old[idx]) and not T.blank(row[idx]):
                            c.execute("update historical_runs set "+col+"=? where race_id=? and runner_key=?",(row[idx],old[0],old[1]))
                            changed.append(col)
                    if changed:report.append({"view":v,"route":f"PINNED_V{version}_FEATURES","date":key[0],"course":key[1],"source_race_id":key[2],"horse_id":hid,"status":"ENRICHED","fields":changed})
            assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
            c.commit()
    T.dump(OUT/"jumps-kaggle-repairs.json",report)
    print("STAGE248_JUMPS_KAGGLE_REPAIRS",json.dumps(dict(C.Counter(x["view"]+":"+x["status"] for x in report))),flush=True)
    return report

def jumps_report(active,review,monthly):
    cards={str(x["horse_id"]):x for x in active if x.get("course") in JUMPS_PRIORITY}
    result={}
    for v in T.VIEWS:
        byid={str(x["horse_id"]):x for x in monthly[v]}
        result[v]=[{"meeting":cards[str(r["horse_id"])]["course"],"form":r,"kaggle":byid[str(r["horse_id"])]} for r in review[v] if str(r["horse_id"]) in cards]
    T.dump(OUT/"jumps-form-audit.json",result)
    summary={}
    for v,rows in result.items():
        summary[v]={}
        for course in sorted(JUMPS_PRIORITY):
            rr=[x for x in rows if x["meeting"]==course]
            summary[v][course]={"runners":len(rr),"form_gaps":sum(gap(x["form"]) for x in rr),**Monthly.summary([x["kaggle"] for x in rr])}
    print("STAGE248_JUMPS_AUDIT",json.dumps(summary),flush=True)
    T.dump(OUT/"jumps-summary.json",summary)

def pinned_declaration_identities(reviewed,groups,meta,index):
    """Use immutable pre-off declarations to resolve missing Kaggle IDs only.
    Full archive starters/positions, source race ID, both parents and clock must agree.
    No name-only match, no overwrite and no invented IDs."""
    plan=T.read(DATA/"stage248-targeted-plan-2026-12-03.json",{})
    reports=[]
    for spec in plan.get("identity_snapshots",[]):
        report={"date":spec["date"],"course":spec["course"],"status":"HELD","commit":spec["commit"]}
        reports.append(report)
        try:
            day=spec["date"]; clock=T.off({"race_time":spec["off"]})
            matches=[r for r in reviewed if r["date"]==day and T.venue(r["course"])==T.venue(spec["course"]) and T.off(r)==clock]
            if len(matches)!=1:report["status"]="HELD_REVIEW_NOT_UNIQUE";continue
            r=matches[0]; expected=T.states(r["runners"])
            archived=T.read(DATA/"racing-results"/(day+".json"),{}).get("results",[])
            # Match all starters and every known final position; explicitly
            # reviewed outcomes may resolve an unknown nonfinisher, never change a known one.
            archives=[]
            for a in archived:
                if a.get("status")!="final" or T.venue(a.get("course"))!=T.venue(r["course"]) or T.off(a)!=clock:continue
                ar=T.states(a["runners"])
                if set(ar)==set(expected) and all(st[0]=="UNKNOWN" or st==expected[n] for n,st in ar.items()):
                    archives.append(a)
            if len(archives)!=1:report["status"]="HELD_ARCHIVE_FIELD_OR_OUTCOME";continue
            raw=subprocess.check_output(["gh","api","-H","Accept: application/vnd.github.raw+json",
                "repos/"+os.environ["GITHUB_REPOSITORY"]+"/contents/data/racecards.json?ref="+spec["commit"]],text=True,timeout=60)
            doc=json.loads(raw); stamp=D.datetime.fromisoformat(doc["collected_at"].replace("Z","+00:00"))
            scheduled=D.datetime.fromisoformat(day+"T"+spec["off"]+":00+00:00")
            if stamp.tzinfo is None or stamp>=scheduled:report["status"]="HELD_NOT_PREOFF";continue
            cards=C.defaultdict(list)
            for h in doc["runners"]:
                if h.get("date")==day and T.venue(h.get("course"))==T.venue(r["course"]) and T.off(h)==clock and h.get("race_id"):
                    cards[str(h["race_id"])].append(h)
            declared=[rr for rr in cards.values() if len({T.V.n(h["horse"]) for h in rr})==len(rr) and set(expected)<={T.V.n(h["horse"]) for h in rr}]
            if len(declared)!=1:report["status"]="HELD_DECLARATION_NOT_UNIQUE";continue
            by={T.V.n(h["horse"]):h for h in declared[0] if T.V.n(h["horse"]) in expected}
            if not all(jumps_identity_key(h) and h.get("horse_id") for h in by.values()) or len({str(h["horse_id"]) for h in by.values()})!=len(by):
                report["status"]="HELD_DECLARATION_IDENTITY";continue
            source_ids=[rid for rid in groups if (not spec.get("source_race_id") or str(meta[rid][0][10])==str(spec["source_race_id"])) and meta[rid][0][1]==day and T.venue(meta[rid][0][2])==T.venue(r["course"]) and set(T.A.source_field(groups,rid))==set(expected)]
            if len(source_ids)!=1:report["status"]="HELD_KAGGLE_FIELD_NOT_UNIQUE";continue
            source=T.A.source_field(groups,source_ids[0]); updates=[]
            for name,variants in source.items():
                h=by[name];key=jumps_identity_key(h);hid=str(h["horse_id"])
                if not all(jumps_identity_key(T.V.aid(x))==key and (T.blank(x[2]) or str(x[2])==hid) for x in variants):continue
                updates.append((key,hid))
            for key,hid in updates:index[key].add(hid)
            report.update(status="VERIFIED_PREOFF_IDENTITIES",matched=len(updates),starters=len(expected),source_race_id=str(meta[source_ids[0]][0][10]),conflicting_or_missing=len(expected)-len(updates))
        except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
            report.update(status="HELD_SNAPSHOT_READ",error=type(exc).__name__)
    T.dump(OUT/"pinned-declaration-identity-review.json",reports)
    print("STAGE248_PINNED_DECLARATIONS",json.dumps(reports),flush=True)

def reviewed_field_repairs(active, review):
    """Use only the exact independently reviewed fields for unresolved runners."""
    doc=T.read(DATA/("stage248-evidence-"+TARGET+".json"),{})
    wanted={(r["horse_id"],r.get("expected")) for rr in review.values() for r in rr if gap(r)}
    reviewed=[]
    for e in doc.get("fields",[]):
        if not T.source_urls(e) or e.get("verified_by")!="external_review" or e.get("date",TARGET)>=PREV:continue
        r=T.external_field(e)
        names={T.V.n(h["horse"]) for h in r["runners"]}
        if any((a["horse_id"],r["date"]) in wanted and T.V.n(a["horse"]) in names for a in active):
            reviewed.append(r)
    actions=[];requests=[]
    if not reviewed:return actions,requests
    source=retained_kaggle_source()
    groups,meta=T.V.load_source(source,{r["date"] for r in reviewed})
    # Resolve missing source IDs only for exact reviewed fields, using the
    # already tested unique name + both parents identity index. No name-only IDs.
    if TARGET=="2026-12-03":
        relevant={rid:gg for rid,gg in groups.items() if any(meta[rid][0][1]==r["date"] and T.venue(meta[rid][0][2])==T.venue(r["course"]) and set(T.A.source_field(groups,rid))==set(T.states(r["runners"])) for r in reviewed)}
        ids=jumps_identity_index(active,relevant)
        if os.environ.get("STAGE248_TARGETED")=="true":
            pinned_declaration_identities(reviewed,relevant,meta,ids)
        patched,filled=jumps_fill_source_ids(relevant,ids)
        groups.update(patched)
        print("STAGE248_REVIEWED_FIELD_VERIFIED_IDS",filled,flush=True)
    for r in reviewed:
        candidates=[]
        for rid in groups:
            if meta[rid][0][1]!=r["date"] or T.venue(meta[rid][0][2])!=T.venue(r["course"]):continue
            if set(T.A.source_field(groups,rid))!=set(T.states(r["runners"])):continue
            data=T.exact_field_from_source(rid,groups,meta,r,active)
            if data and any((a["horse_id"],r["date"]) in wanted and T.E.exact(a,T.V.aid(u)) for a in active for u in data[1]):candidates.append(data)
        for v in T.VIEWS:
            db=DB/v/"candidate.sqlite";ref=DB/v/"candidate-reference.csv"
            status=T.repair_existing_verified_field(db,ref,r)
            actions.append({"route":"EXTERNAL_REVIEWED_EXISTING_FIELD","view":v,"date":r["date"],"course":r["course"],"status":status})
        unique={T.digest(x):x for x in candidates}
        if len(unique)!=1:
            requests.append({"stage":"EXACT_EXTERNAL_FIELD","date":r["date"],"course":r["course"],"off":r["race_time"],"reason":"NO_UNIQUE_COMPLETE_SOURCE_MATCH","matches":len(unique)})
            continue
        data=next(iter(unique.values()))
        for v in T.VIEWS:
            status=T.merge_field(DB/v/"candidate.sqlite",DB/v/"candidate-reference.csv",data)
            actions.append({"route":"EXTERNAL_REVIEWED_SOURCE_FIELD","view":v,"race_id":data[0][0],"status":status})
    print("STAGE248_EXACT_EXTERNAL_FIELD_REPAIR",json.dumps({"actions":actions,"requests":requests}),flush=True)
    return actions,requests

def recover(active,ov,ev,monthly=None):
    old=reviews(active,ov,ev);actions=[];errors=[];requests=[]
    print("STAGE248_TARGETED_START",flush=True)
    try:actions+=recent_archive_recovery(active,old)
    except (OSError,ValueError,KeyError) as e:errors.append({"stage":"LOCAL_ARCHIVE","error":type(e).__name__})
    current=reviews(active,ov,ev)
    if monthly:current=monthly_tasks(current,monthly)
    dates={r["expected"] for rr in old.values() for r in rr if gap(r) and r.get("expected") and r["expected"]<PREV}
    selected={r["horse_id"] for rr in current.values() for r in rr if gap(r)}
    if selected:
        subset=[r for r in active if r["horse_id"] in selected]
        for v in T.VIEWS:actions.append({"view":v,"identity_repairs":T.enrich_identity(DB/v/"candidate.sqlite",subset,ev)})
        print("STAGE248_IDENTITY_REPAIRS_DONE",flush=True)
        rr=reviews(active,ov,ev)
        for v,o in ((T.VIEWS[0],T.VIEWS[1]),(T.VIEWS[1],T.VIEWS[0])):
            actions+=T.mirror(DB/o/"candidate.sqlite",DB/o/"candidate-reference.csv",DB/v/"candidate.sqlite",DB/v/"candidate-reference.csv",[r for r in rr[v] if gap(r)],subset)
        print("STAGE248_MIRROR_DONE",flush=True)
        rr=reviews(active,ov,ev)
        if monthly:rr=monthly_tasks(rr,monthly)
        dates={r["expected"] for rows in rr.values() for r in rows if gap(r) and r.get("expected") and r["expected"]<PREV}
        if dates:
            # Rotate bounded provider date batches to avoid starving later dates.
            qfile=DB/"stage248-provider-queue.json";q=T.read(qfile,{})
            if q.get("target")!=TARGET:q={"target":TARGET,"attempts":{}}
            # Prefer the largest unresolved career-start clusters, not arbitrary
            # dates. Rotate attempted dates to prevent repeated failed work.
            impact=C.Counter()
            for v,rows in rr.items():
                for x in rows:
                    if gap(x) and x.get("expected") in dates:impact[x["expected"]]+=1
            batch=set(sorted(dates,key=lambda d:(q["attempts"].get(d,0),-impact[d],-D.date.fromisoformat(d).toordinal()))[:2])
            print("STAGE248_TARGETED_BATCH",json.dumps({"dates":sorted(batch),"target":TARGET}),flush=True)
            for d in batch:q["attempts"][d]=q["attempts"].get(d,0)+1
            T.dump(qfile,q)
            cache={};ext,errs=T.fetch_external(batch,cache);errors+=errs
            if not q.get("official_denied"):
                official,errs=T.fetch_racing_api(batch,subset,{v:[x for x in rows if x.get("expected") in batch] for v,rows in rr.items()})
                errors+=errs
                if any(e.get("http") in (401,402,403,429) for e in errs):q["official_denied"]=True
                for d,rows in official.items():ext[d].extend(rows)
                T.dump(qfile,q)
            original_download=None
            try:
                import kagglehub
                original_download=kagglehub.dataset_download
                def reuse_pinned(handle,*args,**kwargs):
                    if handle!="deltaromeo/horse-racing-results-ukireland-2015-2025/versions/134":raise RuntimeError("UNAPPROVED_KAGGLE_VERSION")
                    return retained_kaggle_source()
                kagglehub.dataset_download=reuse_pinned
                original_load=T.V.load_source
                def scoped_load(source,dates):
                    handle=(W/"retained-kaggle"/"verified").read_text()
                    version=int(handle.rsplit("/",1)[1])
                    if version==132:
                        dates={d for d in dates if d<="2026-11-20"}
                    # New monthly source is used for targeted, corroborated field repair only.
                    # No bulk import, model training, or baseline promotion here.
                    q["actual_kaggle_version"]=version
                    q["kaggle_source_date_scope"]=sorted(dates)
                    return original_load(source,dates) if dates else ({},{})
                T.V.load_source=scoped_load
                limited={v:[x for x in rows if x.get("expected") in batch and gap(x)] for v,rows in rr.items()}
                target_names={d:{T.V.n(x["horse"]) for rows in limited.values() for x in rows if x.get("expected")==d} for d in batch}
                ext={d:[r for r in ext.get(d,[]) if any(T.V.n(h.get("horse")) in target_names[d] for h in r.get("runners",[]))] for d in batch}
                scoped={**ev,"fields":[e for e in ev["fields"] if e["date"] in batch]}
                # Restrict source loading to this exact batch even when older
                # checkpoint HPR retry dates are present.
                prior_load=T.V.load_source
                T.V.load_source=lambda source,dates:prior_load(source,set(dates)&batch)
                dec,req=T.recover_fields(subset,limited,ext,scoped,PREV);actions+=dec;requests+=req
                print("STAGE248_TARGETED_BATCH_DONE",json.dumps({"dates":sorted(batch),"actions":len(dec),"requests":len(req)}),flush=True)
                q["retained_source_available"]=not any(x.get("stage")=="PINNED_KAGGLE" for x in req)
                T.dump(qfile,q)
            finally:
                if original_download is not None:kagglehub.dataset_download=original_download
                if "original_load" in locals():T.V.load_source=original_load
    return old,reviews(active,ov,ev),actions,errors,requests

def ingest(intake):
    # The full historical database is private; merge only verified race fields
    # from the matching hourly artifact, never a partial provider result.
    p=intake/"checkpoint.json"; state=T.read(p,{})
    if not state:return [],{},[]
    assert state["result_day"]==PREV and state["payload_sha256"]==Intake.digest(state["payload"])
    doc=T.read(intake/"verified-results.json"); assert doc["date"]==PREV
    groups=Intake.census(PREV,state["payload"]["declarations"],[],[])
    actions=[];profiles={};held=[]
    for r in doc["results"]:
        ids=[rid for rid,g in groups.items() if Intake.validate(r,g,D.datetime.now(Intake.TZ)) is None]
        if len(ids)!=1:held.append({"course":r["course"],"off":r["off_dt"],"reason":"NONUNIQUE_DECLARATION_MATCH"});continue
        rid=ids[0]; g=groups[rid]; by={Intake.horse(h["horse"]):h for h in g}; first=g[0]
        if not all(first.get(k) for k in ("race_name","type","surface","distance_f","going")):held.append({"race_id":rid,"reason":"MISSING_RACE_METADATA"});continue
        if not all(str(h.get(k))==str(first.get(k)) for h in g for k in ("race_name","type","surface","distance_f","going","race_class")):held.append({"race_id":rid,"reason":"CONFLICTING_RACE_METADATA"});continue
        hrid="stage248:"+PREV+":"+hashlib.sha256(rid.encode()).hexdigest()[:24]
        race=[hrid,PREV,first["course"],first["type"],first["surface"],T.I.number(first["distance_f"]),first["going"],first.get("race_class"),"STAGE248_VERIFIED_FINAL_FIELD"]
        rows=[];missing=[]
        for h in r["runners"]:
            st,pos=Intake.outcome(h)
            if st=="NR":continue
            a=by[Intake.horse(h["horse"])]
            if not all(a.get(k) for k in ("horse_id","sire","dam")) or not all(h.get(k) for k in ("trainer","jockey")):
                missing.append(h["horse"]);continue
            rows.append([hrid,"id:"+str(a["horse_id"]),str(a["horse_id"]),h["horse"],T.I.normname(h["horse"]),None,None,pos,st,h["trainer"],h["jockey"],T.I.number(a.get("ofr")),T.I.weight_lbs(a.get("lbs")),T.S.M.sp_decimal(h.get("sp")),T.I.number(a.get("draw")),T.I.number(a.get("age")),a.get("sex"),a["sire"],a["dam"],None,None,h.get("comment"),h.get("overall_beaten")])
        if missing:held.append({"race_id":rid,"reason":"MISSING_ACTUAL_PERSON_OR_PEDIGREE","horses":missing});continue
        data=(race,rows,first["race_name"],rid)
        if not T.valid_field(data):held.append({"race_id":rid,"reason":"INVALID_FIELD_METADATA"});continue
        status={v:T.merge_field(DB/v/"candidate.sqlite",DB/v/"candidate-reference.csv",data) for v in T.VIEWS}
        actions.append({"race_id":rid,"status":status})
        if any(s.startswith("HELD") for s in status.values()):held.append({"race_id":rid,"reason":"DATABASE_MERGE_HELD","status":status});continue
        for h in r["runners"]:
            if Intake.outcome(h)[0]!="NR":
                a=by[Intake.horse(h["horse"])];k=H.identity(a)
                if k:profiles[k]=a
    # Exact verified source for newly accepted tied fields.
    T.dump(DATA/"racing-results"/(PREV+".json"),doc)
    return actions,profiles,held

def rate(active,reviews,profiles,ev,prior):
    # Scope is every verified Thursday horse plus all verified current-day starters.
    # A missing form horse is quarantined, not permitted to block other horses.
    byid={r["horse_id"]:r for r in active}; badids={r["horse_id"] for rr in reviews.values() for r in rr if gap(r)}
    ready={H.identity(r):r for hid,r in byid.items() if hid not in badids and H.identity(r)}
    affected={**profiles,**ready}
    for hid in badids:
        if hid in byid:affected.pop(H.identity(byid[hid]),None)
    if not affected:return {"affected":0,"status":"NO_READY_HORSES","gaps":len(active)}
    ledger=W/"hpr-start.sqlite"; restore_live=H.Store.restore(DATA/"hpr/shards",W/"hpr-live.sqlite")
    if CAND.is_file():
        with sqlite3.connect(CAND) as c:
            c.execute("attach database ? as live",(str((W/"hpr-live.sqlite").resolve()),))
            assert not c.execute("select 1 from hpr_ratings where race_date>=? limit 1",(TARGET,)).fetchone()
        # Merge newly published live rows into a disposable copy, never the sealed source.
        # Identical payloads may have independent insertion timestamps; live timestamp wins.
        shutil.copy2(CAND,ledger)
        with sqlite3.connect(ledger) as c:
            c.execute("attach database ? as live",(str((W/"hpr-live.sqlite").resolve()),))
            key=" AND ".join("a."+k+"=b."+k for k in ("horse_key","race_key","model_version","revision"))
            fields=[k for k in H.Store.FIELDS.split(",") if k!="inserted_utc"]
            diff=" OR ".join("a."+k+" IS NOT b."+k for k in fields)
            conflicts=c.execute("SELECT count(*) FROM main.hpr_ratings a JOIN live.hpr_ratings b ON "+key+" WHERE "+diff).fetchone()[0]
            missing=c.execute("SELECT count(*) FROM live.hpr_ratings b WHERE NOT EXISTS (SELECT 1 FROM main.hpr_ratings a WHERE "+key+")").fetchone()[0]
            print("SATURDAY_HPR_LEDGER_DELTA",json.dumps({"conflicting_revision_payloads":conflicts,"new_live_rows":missing}),flush=True)
            assert not c.execute("SELECT 1 FROM live.hpr_ratings WHERE race_date>=? LIMIT 1",(TARGET,)).fetchone(),"LIVE_LEDGER_FUTURE_ROWS"
            # Divergent private and published revision namespaces cannot be merged.
            # Keep the sealed candidate intact; restart rating replay from the
            # authoritative published ledger, not from either conflicting revision.
            if not conflicts:
                c.execute("INSERT INTO main.hpr_ratings ("+H.Store.FIELDS+") SELECT "+H.Store.FIELDS+" FROM live.hpr_ratings b WHERE NOT EXISTS (SELECT 1 FROM main.hpr_ratings a WHERE "+key+")")
                c.execute("UPDATE main.hpr_ratings AS a SET inserted_utc=(SELECT b.inserted_utc FROM live.hpr_ratings b WHERE "+key+") WHERE EXISTS (SELECT 1 FROM live.hpr_ratings b WHERE "+key+" AND a.inserted_utc IS NOT b.inserted_utc)")
                assert not c.execute(f"SELECT {H.Store.FIELDS} FROM live.hpr_ratings EXCEPT SELECT {H.Store.FIELDS} FROM main.hpr_ratings LIMIT 1").fetchone(),"LIVE_LEDGER_NOT_SUBSET"
                assert c.execute("pragma quick_check").fetchone()==("ok",)
                c.commit()
        if conflicts:
            shutil.copy2(W/"hpr-live.sqlite",ledger)
            with sqlite3.connect(ledger) as c:
                assert c.execute("pragma quick_check").fetchone()==("ok",)
            print("SATURDAY_HPR_LEDGER_REBASE",json.dumps({"baseline":"PUBLISHED_LIVE","private_conflicts_retained_in_sealed_input":conflicts,"replay_scope":len(affected)}),flush=True)
    else:shutil.copy2(W/"hpr-live.sqlite",ledger)
    old=C.defaultdict(list);slots=set();counts=C.Counter();refs=T.refmap(DB/"shared/candidate-reference.csv")
    with sqlite3.connect(ledger) as c:
        for x,_,_ in H.latest(c,TARGET):
            if x["horse_key"] not in affected or x["model_version"]!=H.H.VERSION:continue
            ref=refs.get(x.get("source_race_id"))
            if ref and not T.eligible_ref(ref):continue
            sk=H.slot(x["horse_key"],x["date"],x.get("course"))
            old[x["horse_key"]].append(x);slots.add(sk);counts[x["model_version"],sk]+=1
    links,careers,bad,scan=H.link_candidates(DB/"shared/candidate.sqlite",DB/"shared/candidate-reference.csv",TARGET,set(affected),slots)
    updates,audit,why=H.reconcile(set(affected),old,links,careers,bad,counts)
    assert len({H.event_key(r) for r in updates})==len(updates)
    for r in updates:
        sk=H.slot(r["horse_key"],r["date"],r.get("course"))
        assert r["horse_key"] in affected and r["date"]<TARGET and len(links[sk])==1 and links[sk][0][2:]==H.result(r)
    tmp=W/"hpr-next.sqlite";shutil.copy2(ledger,tmp)
    with sqlite3.connect(tmp) as c:
        changes=H.H.save_ratings(c,updates)
        assert c.execute("pragma quick_check").fetchone()==("ok",)
        c.execute("attach database ? as original",(str(ledger.resolve()),))
        assert not c.execute(f"SELECT {H.Store.FIELDS} FROM original.hpr_ratings EXCEPT SELECT {H.Store.FIELDS} FROM main.hpr_ratings LIMIT 1").fetchone()
        c.execute("detach database original")
        again=H.H.save_ratings(c,updates)
        assert again.get("unchanged",0)==len(updates) and not again.get("inserted",0) and not again.get("revised",0)
        final=list(H.latest(c,TARGET))
    shutil.copy2(tmp,CAND)
    finalslots=C.Counter((r["model_version"],H.slot(r["horse_key"],r["date"],r.get("course"))) for r,_,_ in final)
    latest={}
    for r,_,_ in final:
        if r["horse_key"] in affected and r["model_version"]==H.H.VERSION and H.link_result(r,links,finalslots)[0]:
            latest[r["horse_key"]]=max(latest.get(r["horse_key"],""),r["date"])
    audit_by={x["horse_key_hash"]:x for x in audit}
    detail=[]
    for k,a in affected.items():
        expected=max((s[1] for s,e,rr in careers.get(k,[])),default=None)
        wanted={r.get("eligible_latest") for rr in reviews.values() for r in rr if r["horse_id"]==a["horse_id"] and r.get("eligible_latest")}
        if k in profiles:wanted.add(PREV)
        if wanted:expected=max(wanted)
        reason=audit_by.get(H.digest(k),{}).get("status","")
        no_history=not expected and not latest.get(k) and k not in profiles and all(r["status"] in ("VERIFIED_DEBUTANT","POINT_TO_POINT_EXCLUDED","FRENCH_FORM_EXCLUDED") for rr in reviews.values() for r in rr if r["horse_id"]==a["horse_id"])
        ok=bool((no_history or (expected and latest.get(k)==expected)) and not bad.get(k) and not reason.startswith("QUARANTINE"))
        detail.append({"horse":a["horse"],"horse_id":a["horse_id"],"expected":expected,"actual":latest.get(k),"today_starter":k in profiles,"status":"VERIFIED" if ok else "HPR_GAP","invalid_events":bad.get(k,[]),"replay":reason})
    T.dump(OUT/"hpr-review.json",detail)
    return {"affected":len(affected),"verified":sum(r["status"]=="VERIFIED" for r in detail),"gaps":sum(r["status"]=="HPR_GAP" for r in detail),"form_blocked":len(badids),"changes":changes,"replay":why,"scan":scan,"status":"HPR_PARTIAL" if any(r["status"]=="HPR_GAP" for r in detail) or badids else "HPR_VERIFIED_SCOPE"}

def targeted_reference_repairs(plan,selected):
    """Monday's exact existing-field repair. No source download or new race insertion."""
    cards={str(x["horse_id"]):x for x in selected}
    report=[]
    for case in plan["references"]:
        day,course,rid=case["date"],case["course"],case["race_id"]
        exp={T.V.n(h):("FINISHED",p) for h,p in case["order"]}
        assert T.source_urls(case) and len(case["sources"])>=2 and len(exp)==len(case["order"]) and T.rank_complete(exp)
        assert case["region"] in ("GB","IRELAND") and case["type"] in ("hurdle","nhflat","chase")
        assert day<PREV
        active_focus=[(name,hid) for name,hid in case["horses"] if hid in cards]
        if not active_focus:continue
        for v in T.VIEWS:
            db=DB/v/"candidate.sqlite";ref=DB/v/"candidate-reference.csv"
            action={"view":v,"route":"EXACT_EXISTING_RULES_REFERENCE","race_id":rid,"date":day,"source_race_id":case["source_race_id"],"horse_ids":[h for _,h in active_focus],"status":"HELD"}
            report.append(action)
            with sqlite3.connect(db) as c:
                full=T.get_full(c,rid)
                if not full:action["status"]="HELD_MISSING_EXISTING_FIELD";continue
                race,rows=full
                actual=[x for x in rows if T.V.st(x)[0]!="NR"]
                by={T.V.n(x[3]):x for x in actual}
                if race[1]!=day or T.venue(race[2])!=T.venue(course) or len(by)!=len(actual) or {k:T.V.st(x) for k,x in by.items()}!=exp:
                    action["status"]="HELD_FIELD_OUTCOME_CONFLICT";continue
                if any(T.V.n(n) not in by or not T.E.exact(cards[h],T.V.aid(by[T.V.n(n)])) for n,h in active_focus):
                    action["status"]="HELD_TARGET_IDENTITY_CONFLICT";continue
                allowed={"chase":{"chase","steeplechase"},"hurdle":{"hurdle"},"nhflat":{"nhflat","nationalhuntflat","nhf"}}[case["type"]]
                if T.V.n(race[3]).lower() not in allowed:
                    action["status"]="HELD_RACE_TYPE_CONFLICT";continue
                matches=[]
                for other,co in c.execute("select id,course from historical_races where race_date=?",(day,)):
                    if T.venue(co)!=T.venue(course):continue
                    other_full=T.get_full(c,other)
                    if other_full and {T.V.n(x[3]):T.V.st(x) for x in other_full[1] if T.V.st(x)[0]!="NR"}==exp:matches.append(other)
                if matches!=[rid]:action["status"]="HELD_NONUNIQUE_FIELD";continue
                old=T.refmap(ref).get(rid)
                if old and (old.get("date") not in ("",None,day) or (old.get("course") and T.venue(old["course"])!=T.venue(course)) or str(old.get("region_scope") or "").upper() not in ("",case["region"],"UNKNOWN","UNCLASSIFIED") or "pointtopoint" in T.V.n(old.get("race_name")).lower()):
                    action["status"]="HELD_EXISTING_REFERENCE_CONFLICT";continue
                assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
            if old and T.eligible_ref(old):
                action["status"]="ALREADY_ELIGIBLE";continue
            fields,_=T.V.refs(ref)
            entry={"stage2_race_id":rid,"date":day,"course":race[2],"race_type":race[3],"race_name":case["title"],"region_scope":case["region"],"source_race_id":case["source_race_id"]}
            if not old:
                T.V.write_refs(ref,fields,[entry])
            else:
                tmp=ref.with_suffix(".tmp")
                with ref.open(encoding="utf-8-sig",newline="") as f,tmp.open("w",encoding="utf8",newline="") as o:
                    rd=csv.DictReader(f);wr=csv.DictWriter(o,fieldnames=rd.fieldnames);wr.writeheader()
                    for row in rd:
                        if row["stage2_race_id"]==rid:
                            row["region_scope"]=entry["region_scope"]
                        wr.writerow(row)
                tmp.replace(ref)
            assert T.eligible_ref(T.refmap(ref)[rid])
            action.update(status="VERIFIED_EXISTING_RULES_REFERENCE",sources=case["sources"],existing_field_sha256=T.digest(full))
    return report


def aw_exact_remaining_fields(active, review):
    """Dec 3 only: independently reviewed final results + immutable provider IDs.
    Repair exact existing references or merge complete fields, no Kaggle download.
    All nonblank historical values and conflict gates remain authoritative."""
    assert TARGET=="2026-12-03"
    specs=[
        ("2026-11-26","Chelmsford (AW)","18:00","950412","fbbc5f24da1f0910c17d8c9eb08bed8cb163cfc0","hrs_17391389505","Class 5",
         ["2/1","66/1","5/2","3/1","7/1","7/1","66/1"],
         ["Billy Loughnane","Kieran O'Neill","Hector Crouch","David Egan","Paddy Bradley","Ethan Tindall(5)","Charles Bishop"]),
        ("2026-11-26","Chelmsford (AW)","20:00","950416","fbbc5f24da1f0910c17d8c9eb08bed8cb163cfc0","hrs_48112323","Class 5",
         ["15/2","14/1","14/1","12/1","13/8","3/1","7/2","100/1"],
         ["Laura Pearson","Chloe Lyons(7)","Billy Loughnane","William Carver","Marco Ghiani","David Egan","Rose Dawes(3)","John Egan"]),
        ("2026-11-04","Nottingham","12:15","947464","a5598d7b0c0789f4003b80c28c5fe6281216746f","hrs_17394897114","Class 4",
         ["4/11","9/1","25/1","4/1"],
         ["Sean Levey","Clifford Lee","George Downing","Josephine Gordon"]),
        ("2026-10-09","Kempton (AW)","18:15","942527",None,"hrs_65451645","Class 4",
         ["4/1","4/5","12/1","16/1","11/4","28/1","150/1","200/1","100/1","250/1"],
         ["David Probert","Billy Loughnane","Charles Bishop","Alec Voikhansky","Callum Shepherd","Sean Levey","Taylor Fisher","Kieren Fox","William Carson","Joe Leavy"])
    ]
    doc=T.read(DATA/("stage248-evidence-"+TARGET+".json"),{})
    cards={str(h["horse_id"]):h for h in active}
    wanted={str(r["horse_id"]) for rr in review.values() for r in rr if gap(r)}
    report=[];requests=[];snapshots={}
    for day,course,off,raw,pin,hid,klass,prices,jockeys in specs:
        if hid not in wanted or hid not in cards:continue
        try:
            clock=T.off({"race_time":off})
            evidence=[e for e in doc.get("fields",[]) if e.get("date")==day and e.get("verified_by")=="external_review" and T.source_urls(e) and T.venue(e["result"]["course"])==T.venue(course) and T.off(e["result"])==clock]
            assert len(evidence)==1,"EXACT_REVIEW_NOT_UNIQUE"
            result=T.external_field(evidence[0]);expected=T.states(result["runners"])
            ordered=sorted(expected,key=lambda k:expected[k][1])
            assert len(ordered)==len(prices)==len(jockeys) and all(expected[k]==("FINISHED",i) for i,k in enumerate(ordered,1)),"FIELD_ORDER"
            archive=T.read(DATA/"racing-results"/(day+".json"),{}).get("results",[])
            matching=[a for a in archive if T.venue(a.get("course"))==T.venue(course) and T.off(a)==clock and T.states(a.get("runners",[]))==expected]
            assert len(matching)==1,"FINAL_ARCHIVE_MISMATCH"
            final=matching[0];af={T.V.n(h["horse"]):h for h in final["runners"] if T.S.state(h)[0]!="NR"}
            if pin:
                if pin not in snapshots:
                    snapshots[pin]=json.loads(subprocess.check_output(["gh","api","-H","Accept: application/vnd.github.raw+json","repos/"+os.environ["GITHUB_REPOSITORY"]+"/contents/data/racecards.json?ref="+pin],text=True,timeout=60))
                snap=snapshots[pin]
                assert D.datetime.fromisoformat(snap["collected_at"].replace("Z","+00:00"))<D.datetime.fromisoformat(day+"T"+off+":00+00:00"),"NOT_PREOFF"
                grouped=C.defaultdict(list)
                for h in snap["runners"]:
                    if h.get("date")==day and T.venue(h.get("course"))==T.venue(course) and T.off(h)==clock and h.get("race_id"):grouped[h["race_id"]].append(h)
                candidates=[rr for rr in grouped.values() if set(expected)<={T.V.n(h["horse"]) for h in rr} and len({T.V.n(h["horse"]) for h in rr})==len(rr)]
                assert len(candidates)==1,"DECLARATION_NOT_UNIQUE"
                rr=candidates[0];first=rr[0];source=str(first["race_id"])
                assert all(str(h.get(k))==str(first.get(k)) for h in rr for k in ("course","type","surface","distance_f","going","race_name")),"DECLARATION_METADATA_CONFLICT"
                by={T.V.n(h["horse"]):h for h in rr if T.V.n(h["horse"]) in expected}
                # Extra declared horse must be explicitly scratched in final result.
                assert {T.V.n(h["horse"]) for h in rr}-set(expected)=={T.V.n(h["horse"]) for h in final["runners"] if T.S.state(h)[0]=="NR"},"UNVERIFIED_NONRUNNER"
                meta=(first["type"],first["surface"],T.I.number(first["distance_f"]),first["going"],first["race_name"])
            else:
                by=af;source=str(final["race_id"])
                meta=(final["type"],final["surface"],T.I.number(str(final["dist_f"]).rstrip("fF")),final["going"],final["race_name"])
            assert source.startswith("rac_") and len(by)==len(expected) and set(by)==set(expected),"FIELD_IDENTITY"
            assert all(jumps_identity_key(h) and h.get("horse_id") and h.get("trainer") and h.get("jockey") for h in by.values()),"INCOMPLETE_IDENTITY"
            assert len({h["horse_id"] for h in by.values()})==len(by),"DUPLICATE_ID"
            assert sum(str(h["horse_id"])==hid and T.E.exact(cards[hid],h) for h in by.values())==1,"CURRENT_TARGET_IDENTITY"
            def person(x):return re.sub(r"[^a-z]","",str(x).lower())
            rid="stage248-aw:"+day+":"+hashlib.sha256(source.encode()).hexdigest()[:24]
            race=[rid,day,course,meta[0],meta[1],meta[2],meta[3],klass,"STAGE248_EXACT_FINAL_FIELD"]
            rows=[]
            for n,price,jockey in zip(ordered,prices,jockeys):
                h=by[n];a=af[n]
                assert person(h["jockey"])==person(jockey),"ACTUAL_JOCKEY_CONFLICT"
                sp=T.S.M.sp_decimal(price)
                assert not a.get("sp") or T.S.M.sp_decimal(a["sp"])==sp,"ARCHIVED_PRICE_CONFLICT"
                key=str(h["horse_id"])
                rows.append([rid,"id:"+key,key,h["horse"],T.I.normname(h["horse"]),None,None,expected[n][1],"FINISHED",h["trainer"],h["jockey"],T.I.number(h.get("ofr") or h.get("or")),T.I.weight_lbs(h.get("lbs") or h.get("weight_lbs") or h.get("weight")),sp,T.I.number(h.get("draw")),T.I.number(h.get("age")),h.get("sex"),h["sire"],h["dam"],None,None,None,None])
            data=(race,rows,meta[4],raw)
            assert T.valid_field(data),"INVALID_RECONSTRUCTED_FIELD"
            for v in T.VIEWS:
                db=DB/v/"candidate.sqlite";ref=DB/v/"candidate-reference.csv";refs=T.refmap(ref)
                action={"view":v,"route":"AW_EXACT_ARCHIVED_FINAL_AND_IDENTITY","date":day,"course":course,"horse_id":hid,"source_race_id":raw,"declaration_commit":pin,"evidence":evidence[0]["sources"]}
                report.append(action)
                # Existing field: if all starters/outcomes and identities match,
                # restore a missing/ineligible reference without replacing data.
                matches=[];overlap=[]
                with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as c:
                    for oid,co in c.execute("select id,course from historical_races where race_date=?",(day,)):
                        if T.venue(co)!=T.venue(course):continue
                        oldrace,oldrows=T.get_full(c,oid);oldrows=[x for x in oldrows if T.V.st(x)[0]!="NR"]
                        names={T.V.n(x[3]) for x in oldrows}
                        if not names or not names&set(expected):continue
                        overlap.append(oid)
                        if len(names)!=len(oldrows) or names!=set(expected):continue
                        if any(T.V.st(x)!=expected[T.V.n(x[3])] or not T.E.exact(T.V.aid(x),by[T.V.n(x[3])]) for x in oldrows):continue
                        matches.append((oid,oldrace,oldrows))
                if len(matches)==1 and len(overlap)==1:
                    oid,oldrace,oldrows=matches[0];oldref=refs.get(oid)
                    if oldref and T.eligible_ref(oldref):
                        action["status"]="EXISTING_ELIGIBLE_FIELD";continue
                    if oldref and (oldref.get("date") not in ("",None,day) or (oldref.get("course") and T.venue(oldref["course"])!=T.venue(course)) or str(oldref.get("region_scope") or "").upper() not in ("","UNKNOWN","UNCLASSIFIED","GB") or "pointtopoint" in T.V.n(oldref.get("race_name"))):
                        action["status"]="HELD_EXISTING_REFERENCE_CONFLICT";continue
                    if not all(oldrace[i] for i in (3,4,5,6)) or T.V.n(oldrace[3])!="flat":
                        action["status"]="HELD_EXISTING_METADATA";continue
                    fields,_=T.V.refs(ref)
                    if oldref:
                        tmp=ref.with_suffix(".aw-tmp")
                        with ref.open(encoding="utf-8-sig",newline="") as f,tmp.open("w",encoding="utf8",newline="") as o:
                            rd=csv.DictReader(f);wr=csv.DictWriter(o,fieldnames=rd.fieldnames);wr.writeheader()
                            for row in rd:
                                if row["stage2_race_id"]==oid:
                                    row["region_scope"]="GB"
                                    if not row.get("race_name"):row["race_name"]=meta[4]
                                wr.writerow(row)
                        tmp.replace(ref)
                    else:
                        T.V.write_refs(ref,fields,[{"stage2_race_id":oid,"date":day,"course":oldrace[2],"race_type":oldrace[3],"race_name":meta[4],"region_scope":"GB","source_race_id":raw}])
                    assert T.eligible_ref(T.refmap(ref)[oid])
                    action["status"]="REPAIRED_EXACT_EXISTING_REFERENCE"
                elif overlap:
                    # Do not insert a second field if existing same-day rows conflict.
                    action["status"]="HELD_EXISTING_FIELD_OVERLAP";action["matches"]=len(matches)
                else:
                    action["status"]=T.merge_field(db,ref,data)
        except (AssertionError,KeyError,ValueError,TypeError,OSError,subprocess.SubprocessError) as exc:
            requests.append({"horse_id":hid,"date":day,"course":course,"reason":str(exc) or type(exc).__name__})
    T.dump(OUT/"aw-exact-field-repairs.json",{"actions":report,"requests":requests})
    print("STAGE248_AW_EXACT_FIELDS",json.dumps({"actions":report,"requests":requests}),flush=True)
    return report,requests

def targeted_repair(m,ev,active,ov):
    # This path deliberately does NOT certify whole-card form or HPR. The
    # rolling workflow must subsequently run the full census/intake gate.
    plan=T.read(DATA/"stage248-targeted-plan-2026-12-03.json")
    assert TARGET==plan["target"]=="2026-12-03" and plan["schema"]=="stage248-targeted-v1"
    ids={str(x["horse_id"]):x["expected"] for x in plan["horses"]}
    assert ids and len(ids)<=12 and all(D.date.fromisoformat(d)<D.date.fromisoformat(PREV) for d in ids.values())
    aw_only=plan.get("mode")=="aw_batch"
    aw_courses={"Chelmsford (AW)","Southwell (AW)"}
    selected=[r for r in active if r.get("course") in aw_courses] if aw_only else [r for r in active if str(r["horse_id"]) in ids]
    selected_ids={str(r["horse_id"]) for r in selected}
    scoped_overlap=[x for x in ov if str(x["horse_id"]) in selected_ids]
    before=reviews(selected,scoped_overlap,ev) if selected else {v:[] for v in T.VIEWS}
    # Scope the existing verified-field repair to explicit horse/date pairs.
    # Do not silently process older unrelated evidence or retry all jumps.
    tasks={v:[r for r in rr if str(r["horse_id"]) in ids and r.get("expected")==ids[str(r["horse_id"])] and gap(r)] for v,rr in before.items()}
    if plan.get("mode")=="existing_reference_only":
        actions,requests=targeted_reference_repairs(plan,selected),[]
    elif aw_only and selected and TARGET=="2026-12-03":
        actions,requests=aw_exact_remaining_fields(selected,before)
    elif aw_only and selected:
        # Use the verified audit as a worklist, not proof of current coverage.
        audit=W/"aw-last-full-audit";audit.mkdir(exist_ok=True)
        run=str(plan["audit_run"])
        meta=json.loads(subprocess.check_output(["gh","api","repos/"+os.environ["GITHUB_REPOSITORY"]+"/actions/runs/"+run],text=True,timeout=30))
        assert meta["conclusion"]=="success" and meta["head_branch"]=="main" and meta["path"]==".github/workflows/stage248-form-hpr.yml"
        subprocess.run(["gh","run","download",run,"--repo",os.environ["GITHUB_REPOSITORY"],"--name","stage248-form-report-"+TARGET,"--dir",str(audit)],check=True,timeout=60)
        proof=T.read(audit/"state.json");assert proof["target"]==TARGET and proof["monthly_source_audit"]["status"]=="ALL_RUNNERS_AUDITED" and proof["monthly_source_audit"]["version"]==135
        worklist={v:[x for x in T.read(audit/(v+"-monthly-source-after.json")) if str(x["horse_id"]) in selected_ids] for v in T.VIEWS}
        src=retained_kaggle_source();assert (W/"retained-kaggle"/"verified").read_text().endswith("/135")
        actions,requests=reviewed_field_repairs(selected,tasks)
        actions+=jumps_monthly_merge(selected,worklist,src,135,aw_courses)
        T.dump(OUT/"aw-targeted-worklist.json",{v:[{"horse":x["horse"],"horse_id":x["horse_id"],"missing_starts":x["missing_starts"]} for x in rr if x["missing_starts"]] for v,rr in worklist.items()})
    else:
        actions,requests=reviewed_field_repairs(selected,tasks) if selected else ([],[])
    after=reviews(selected,scoped_overlap,ev) if selected else {v:[] for v in T.VIEWS}
    readback={v:[{"horse":r["horse"],"horse_id":r["horse_id"],"expected":r.get("expected"),"status":r["status"],"eligible_latest":r.get("eligible_latest"),"eligible_starts":r.get("eligible_starts")} for r in rr] for v,rr in after.items()}
    target_gaps={v:sum(gap(r) for r in rr) for v,rr in after.items()}
    prior=T.read(W/"prior/state.json",{})
    last_full=prior.get("last_full_form_gaps",prior.get("form_gaps"))
    state={"target":TARGET,"result_day":PREV,"status":"TARGETED_FORM_REPAIR_ONLY","scope":"AW_ONLY_RECENT_AND_AUDITED_CAREER_GAPS" if aw_only else "EXPLICIT_HORSES_AND_DATES",
        "targeted_before":{v:sum(gap(r) for r in rr) for v,rr in before.items()},"targeted_after":target_gaps,
        "targeted_readback":readback,"targeted_horses_not_active":sorted(set(ids)-{str(r["horse_id"]) for r in selected}),
        "last_full_form_gaps":last_full,"form_gaps":last_full,"form_gaps_current":False,
        "active_runners":len(active),"races":len({r["race_id"] for r in active}),
        "form_actions":actions,"external_requests":requests,"stage_errors":[],
        "monthly_source_audit":{"status":"FULL_CENSUS_REAUDIT_REQUIRED"},"hpr":{"status":"BLOCKED_PENDING_FULL_FORM_AND_INTAKE_AUDIT"},
        "checkpoint_status":"VERIFIED_PARTIAL","score_ready":False,"production_changed":False}
    views={}
    for v in T.VIEWS:
        db=DB/v/"candidate.sqlite";ref=DB/v/"candidate-reference.csv"
        with sqlite3.connect(db) as c:
            assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
            d,n=c.execute("select max(race_date),count(*) from historical_races").fetchone()
            nr=c.execute("select count(*) from historical_runs").fetchone()[0]
            assert d<TARGET
        views[v]={"through":d,"races":n,"runners":nr,"database_sha256":T.sha(db),"reference_sha256":T.sha(ref)}
    new={**m,"target_exclusive":TARGET,"views":views,"candidate_hpr_sha256":T.sha(CAND) if CAND.is_file() else None,"monday_census_sha256":None,"monday_final_sha256":None,"production_changed":False}
    T.dump(DB/"manifest.json",new);T.dump(OUT/"checkpoint-manifest.json",new)
    T.dump(OUT/"state.json",state);T.dump(DB/"stage248-state.json",state)
    T.dump(OUT/"targeted-form-repair.json",{"plan":plan,"before":before,"after":after,"actions":actions,"requests":requests,"full_audit_required":True})
    print("STAGE248_TARGETED_READBACK",json.dumps(state,default=str),flush=True)



def dec4_source_field_cache(impact,byid,index):
    # Candidate rows only; all normal exact-field/outcome/identity gates still
    # run before insertion. Store only in the encrypted restored checkpoint.
    assert index.get("version")==135 and index.get("cutoff")==PREV
    key=T.digest({"target":TARGET,"index_key":index["key"],
        "pairs":sorted((d,hid,str(byid[hid].get("horse")),str(byid[hid].get("sire")),str(byid[hid].get("dam"))) for d,ids in impact.items() for hid in ids if hid in byid)})
    path=DB/"stage248-dec4-candidate-fields.json"
    cached=T.read(path,{})
    if cached.get("key")==key and cached.get("version")==135:
        assert cached["digest"]==T.digest({"groups":cached["groups"],"meta":cached["meta"]})
        print("STAGE248_DEC4_FIELD_CACHE_REUSED",len(cached["groups"]),flush=True)
        return cached["groups"],cached["meta"]
    src=retained_kaggle_source()
    assert (W/"retained-kaggle"/"verified").read_text().endswith("/135")
    original_groups,original_meta=T.V.load_source(src,set(impact))
    groups={};meta={}
    for rid,rows in original_groups.items():
        d=original_meta[rid][0][1]
        targets=[byid[hid] for hid in impact.get(d,set()) if hid in byid]
        if not targets:continue
        field=T.A.source_field(original_groups,rid)
        if any(T.E.exact(h,T.V.aid(x)) for h in targets for x in field.get(T.V.n(h["horse"]),[])):
            groups[rid]=dict(rows);meta[rid]=original_meta[rid]
    payload={"groups":groups,"meta":meta}
    T.dump(path,{"key":key,"version":135,"digest":T.digest(payload),**payload})
    print("STAGE248_DEC4_FIELD_CACHE_BUILT",json.dumps({"source_dates":len(impact),"candidate_fields":len(groups),"unfiltered_fields":len(original_groups)}),flush=True)
    return groups,meta

def dec4_fast_repair(selected,overlaps,ev,scoped,dates,impact,byid,before):
    actions=[];errors=[];requests=[]
    if not selected:return actions,errors,requests
    qfile=DB/"stage248-provider-queue.json";q=T.read(qfile,{})
    if q.get("target")!=TARGET:q={"target":TARGET,"attempts":{}}
    q.setdefault("attempts",{})
    for d in dates:q["attempts"][d]=q["attempts"].get(d,0)+1
    T.dump(qfile,q)
    tasks=monthly_tasks(before,scoped)
    limited={v:[x for x in rr if gap(x) and x.get("expected") in dates] for v,rr in tasks.items()}
    for v in T.VIEWS:actions.append({"view":v,"identity_repairs":T.enrich_identity(DB/v/"candidate.sqlite",selected,ev)})
    try:actions+=recent_archive_recovery(selected,limited)
    except (OSError,ValueError,KeyError) as e:errors.append({"stage":"LOCAL_ARCHIVE","error":type(e).__name__})
    for v,o in ((T.VIEWS[0],T.VIEWS[1]),(T.VIEWS[1],T.VIEWS[0])):
        actions.extend({"view":v,"route":"EXACT_EXISTING_DATABASE_TRANSFER",**a} for a in T.mirror(DB/o/"candidate.sqlite",DB/o/"candidate-reference.csv",DB/v/"candidate.sqlite",DB/v/"candidate-reference.csv",limited[v],selected))
    print("STAGE248_DEC4_TIER1_DONE",flush=True)
    index=T.read(DB/"stage248-monthly-source-index.json",{})
    current=reviews(selected,overlaps,ev)
    if index.get("version")==135 and index.get("cutoff")==PREV:
        current_monthly={v:Monthly.compare(T,index,selected,DB/v/"candidate.sqlite",DB/v/"candidate-reference.csv",PREV) for v in T.VIEWS}
        scoped={v:[{**r,"missing_starts":[x for x in r["missing_starts"] if x["date"] in dates],"richer_source_fields":[]} for r in rr] for v,rr in current_monthly.items()}
    current=monthly_tasks(current,scoped)
    limited={v:[x for x in rr if gap(x) and x.get("expected") in dates] for v,rr in current.items()}
    pending={x["expected"] for rr in limited.values() for x in rr}
    if not pending:
        print("STAGE248_DEC4_TIER1_ONLY_NO_SOURCE_RESTORE",flush=True)
        return actions,errors,requests
    wanted={d:{T.V.n(x["horse"]) for rr in limited.values() for x in rr if x["expected"]==d} for d in pending}
    ext,errs=T.fetch_external(pending,{})
    errors+=errs
    if not q.get("official_denied"):
        official,errs=T.fetch_racing_api(pending,selected,limited);errors+=errs
        if any(e.get("http") in (401,402,403,429) for e in errs):q["official_denied"]=True
        for d,rows in official.items():ext[d].extend(rows)
        T.dump(qfile,q)
    ext={d:[r for r in ext.get(d,[]) if any(T.V.n(h.get("horse")) in wanted[d] for h in r.get("runners",[]))] for d in pending}
    scoped_ev={**ev,"fields":[e for e in ev.get("fields",[]) if e.get("date") in pending and any(T.V.n(h.get("horse")) in wanted[e["date"]] for h in e.get("result",{}).get("runners",[]))]}
    # The retained source is read once for the saved worklist, then subsequent
    # batches retrieve just their complete candidate fields from the cache.
    groups,meta=dec4_source_field_cache(impact,byid,index)
    picked={rid:rows for rid,rows in groups.items() if meta[rid][0][1] in pending and any(T.V.n(x[3]) in wanted[meta[rid][0][1]] for vv in rows.values() for x in vv)}
    picked_meta={rid:meta[rid] for rid in picked}
    original_load=T.V.load_source;original_archives=T.V.archives
    import kagglehub
    original_download=kagglehub.dataset_download
    try:
        def cached_source(handle,*a,**kw):
            if handle!="deltaromeo/horse-racing-results-ukireland-2015-2025/versions/134":raise RuntimeError("UNAPPROVED_KAGGLE_VERSION")
            return str(DB)
        def cached_load(src,requested):
            chosen={rid:rows for rid,rows in picked.items() if picked_meta[rid][0][1] in requested}
            return chosen,{rid:picked_meta[rid] for rid in chosen}
        def scoped_archives(root,requested):
            original=original_archives(root,set(requested)&pending)
            return {d:[(r,af) for r,af in rr if any(T.V.n(h.get("horse")) in wanted[d] for h in r.get("runners",[]))] for d,rr in original.items()}
        kagglehub.dataset_download=cached_source
        T.V.load_source=cached_load;T.V.archives=scoped_archives
        more,requests=T.recover_fields(selected,limited,ext,scoped_ev,PREV)
        actions+=more
    finally:
        T.V.load_source=original_load;T.V.archives=original_archives;kagglehub.dataset_download=original_download
    print("STAGE248_DEC4_TIER2_DONE",json.dumps({"dates":sorted(pending),"candidate_fields":len(picked),"actions":len(actions),"requests":len(requests)}),flush=True)
    return actions,errors,requests

def tomorrow_targeted_batch(m,ev,active,ov):
    """Dec 4 follow-up: bounded repair from the saved verified gap report.
    No full monthly source rescan or HPR/selection generation."""
    assert TARGET=="2026-12-04"
    audit=W/"dec4-targeted-audit";audit.mkdir(exist_ok=True)
    run="47127066886"
    repo=os.environ["GITHUB_REPOSITORY"]
    meta=json.loads(subprocess.check_output(["gh","api","repos/"+repo+"/actions/runs/"+run],text=True,timeout=30))
    assert meta["conclusion"]=="success" and meta["head_branch"]=="main" and meta["path"]==".github/workflows/stage248-form-hpr.yml"
    subprocess.run(["gh","run","download",run,"--repo",repo,"--name","stage248-form-report-"+TARGET,"--dir",str(audit)],check=True,timeout=60)
    proof=T.read(audit/"state.json")
    assert proof["target"]==TARGET and proof["monthly_source_audit"]["status"]=="ALL_RUNNERS_AUDITED" and proof["monthly_source_audit"]["version"]==135
    byid={str(h["horse_id"]):h for h in active}
    old={v:T.read(audit/(v+"-pre-day-form-review.json")) for v in T.VIEWS}
    monthly={v:T.read(audit/(v+"-monthly-source-after.json")) for v in T.VIEWS}
    assert all(len(rr)==proof["active_runners"] for rr in monthly.values())
    impact=C.defaultdict(set)
    for v in T.VIEWS:
        for r in old[v]:
            hid=str(r["horse_id"]);d=r.get("expected")
            if hid in byid and gap(r) and d and d<PREV:impact[d].add(hid)
        for r in monthly[v]:
            hid=str(r["horse_id"])
            if hid in byid:
                for x in r["missing_starts"]:
                    if x["date"]<PREV:impact[x["date"]].add(hid)
    q=T.read(DB/"stage248-provider-queue.json",{})
    attempts=q.get("attempts",{}) if q.get("target")==TARGET else {}
    dates=sorted(impact,key=lambda d:(attempts.get(d,0),-len(impact[d]),-D.date.fromisoformat(d).toordinal()))[:2]
    selected_ids=set()
    for d in dates:
        for hid in sorted(impact[d]):
            if len(selected_ids)<12:selected_ids.add(hid)
    selected=[h for h in active if str(h["horse_id"]) in selected_ids]
    overlaps=[r for r in ov if str(r["horse_id"]) in selected_ids]
    scoped={v:[{**r,"missing_starts":[x for x in r["missing_starts"] if x["date"] in dates],"richer_source_fields":[]} for r in monthly[v] if str(r["horse_id"]) in selected_ids] for v in T.VIEWS}
    print("STAGE248_DEC4_TARGETED_SCOPE",json.dumps({"source_audit_run":int(run),"dates":dates,"horses":[{"horse":h["horse"],"horse_id":h["horse_id"]} for h in selected]}),flush=True)
    before=reviews(selected,overlaps,ev) if selected else {v:[] for v in T.VIEWS}
    actions=[];errors=[];requests=[]
    try:
        actions,errors,requests=dec4_fast_repair(selected,overlaps,ev,scoped,dates,impact,byid,before)
    except (OSError,ValueError,KeyError,RuntimeError,subprocess.SubprocessError) as e:
        errors.append({"stage":"TARGETED_FAST_BATCH","error":type(e).__name__,"detail":str(e)[:180]})
    after=reviews(selected,overlaps,ev) if selected else {v:[] for v in T.VIEWS}
    index=T.read(DB/"stage248-monthly-source-index.json",{})
    source_readback={}
    if index.get("version")==135 and index.get("cutoff")==PREV and selected:
        source_readback={v:Monthly.compare(T,index,selected,DB/v/"candidate.sqlite",DB/v/"candidate-reference.csv",PREV) for v in T.VIEWS}
    for v,rows in source_readback.items():T.dump(OUT/(v+"-targeted-monthly-readback.json"),rows)
    prior=T.read(W/"prior/state.json",{})
    last_full=prior.get("last_full_form_gaps",prior.get("form_gaps",proof["form_gaps"]))
    state={"target":TARGET,"result_day":PREV,"status":"TARGETED_FORM_REPAIR_ONLY","scope":"BOUNDED_SAVED_AUDIT_WORKLIST","source_audit_run":int(run),"targeted_dates":dates,"targeted_horses":len(selected),
        "targeted_before":{v:sum(gap(r) for r in rr) for v,rr in before.items()},"targeted_after":{v:sum(gap(r) for r in rr) for v,rr in after.items()},"targeted_readback":after,
        "targeted_monthly_readback":{v:Monthly.summary(rows) for v,rows in source_readback.items()},"last_full_form_gaps":last_full,"form_gaps":last_full,"form_gaps_current":False,
        "active_runners":len(active),"races":len({r["race_id"] for r in active}),"form_actions":actions,"external_errors":errors,"external_requests":requests,"stage_errors":[],
        "monthly_source_audit":{"status":"FULL_CENSUS_REAUDIT_REQUIRED"},"hpr":{"status":"BLOCKED_PENDING_FULL_FORM_AND_INTAKE_AUDIT"},"checkpoint_status":"VERIFIED_PARTIAL","score_ready":False,"production_changed":False}
    views={}
    for v in T.VIEWS:
        db=DB/v/"candidate.sqlite";ref=DB/v/"candidate-reference.csv"
        with sqlite3.connect(db) as c:
            assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
            d,n=c.execute("select max(race_date),count(*) from historical_races").fetchone()
            nr=c.execute("select count(*) from historical_runs").fetchone()[0]
            assert d<TARGET
        views[v]={"through":d,"races":n,"runners":nr,"database_sha256":T.sha(db),"reference_sha256":T.sha(ref)}
    new={**m,"target_exclusive":TARGET,"views":views,"candidate_hpr_sha256":T.sha(CAND) if CAND.is_file() else None,"monday_census_sha256":None,"monday_final_sha256":None,"production_changed":False}
    T.dump(DB/"manifest.json",new);T.dump(OUT/"checkpoint-manifest.json",new)
    T.dump(OUT/"state.json",state);T.dump(DB/"stage248-state.json",state)
    T.dump(OUT/"targeted-form-repair.json",{"before":before,"after":after,"actions":actions,"requests":requests,"full_audit_required":True})
    print("STAGE248_DEC4_TARGETED_READBACK",json.dumps(state,default=str),flush=True)

def main():
    if TARGET=="2026-12-03":jumps_source_self_test()
    m=restore();ev=evidence()
    z=T.read(DATA/"racecards.json");stamp=D.datetime.fromisoformat(z["collected_at"].replace("Z","+00:00"))
    assert 0<=(T.now()-stamp).total_seconds()<3600,"STALE_CARD"
    active=[r for r in z["runners"] if r.get("date")==TARGET and T.active_runner(r)]
    assert active and len({r["horse_id"] for r in active})==len(active)
    intake=Path("stage248-intake");c=T.read(intake/"checkpoint.json",{})
    previous=T.grouped(c.get("payload",{}).get("declarations",[])+[],PREV) if c else T.grouped(T.read(DATA/"racecards-archive.json",{}).get("runners",[]),PREV)
    if not previous:previous=T.grouped(z["runners"],PREV)
    ov=T.overlap(active,previous)
    for r in active:
        if T.E.expected(r,TARGET)!=PREV:continue
        options=[p for g in previous.values() for p in g if T.E.exact(r,p)]
        earlier={T.E.expected(p,PREV) for p in options if T.E.expected(p,PREV)}
        if len(earlier)==1:
            d=next(iter(earlier));r["last_run"]=(D.date.fromisoformat(TARGET)-D.date.fromisoformat(d)).days
    event=T.read(os.environ.get("GITHUB_EVENT_PATH","/nonexistent"),{})
    if TARGET=="2026-12-04" and (os.environ.get("STAGE248_DEC4_RECONCILE")=="true" or (event.get("head_commit") or {}).get("message","").startswith("Stage248 tomorrow kickoff: targeted batch")):
        tomorrow_targeted_batch(m,ev,active,ov)
        return
    if os.environ.get("STAGE248_TARGETED")=="true":
        targeted_repair(m,ev,active,ov)
        return
    old=reviews(active,ov,ev);stage_errors=[]
    monthly_index=None;monthly_before={};monthly_after={};monthly_status={"status":"AWAITING_MONTHLY_SOURCE_AUDIT"}
    try:
        src=retained_kaggle_source()
        version=int((W/"retained-kaggle"/"verified").read_text().rsplit("/",1)[1])
        cutoff=PREV if version!=132 else min(PREV,"2026-11-21")
        monthly_index=Monthly.source_index(T,src,active,cutoff,version,DB/"stage248-monthly-source-index.json")
        monthly_before=monthly_compare(active,monthly_index)
        monthly_status={"status":"ALL_RUNNERS_AUDITED","version":version,"source_latest_eligible_date":monthly_index["source_latest_eligible_date"],"source_rows_scanned":monthly_index["source_rows_scanned"],"before":{v:Monthly.summary(rows) for v,rows in monthly_before.items()}}
        for v,rows in monthly_before.items():T.dump(OUT/(v+"-monthly-source-before.json"),rows)
        print("STAGE248_MONTHLY_SOURCE_BEFORE",json.dumps(monthly_status),flush=True)
    except (OSError,ValueError,KeyError,RuntimeError,subprocess.SubprocessError) as e:
        monthly_status={"status":"MONTHLY_SOURCE_AUDIT_RETRY_REQUIRED","error":type(e).__name__,"reason":str(e) if isinstance(e,RuntimeError) and str(e).startswith(("RETAINED_","MONTHLY_")) else "SEE_STAGE_LOG"}
        print("STAGE248_MONTHLY_SOURCE_ERROR",json.dumps(monthly_status),flush=True)
        stage_errors.append({"stage":"MONTHLY_SOURCE_AUDIT","error":type(e).__name__})
    legacy_actions=[]
    if monthly_index and TARGET!="2026-12-03":
        try:
            legacy_actions=transfer_verified_legacy(active,monthly_before)
            if legacy_actions:monthly_before=monthly_compare(active,monthly_index)
        except (OSError,ValueError,KeyError,RuntimeError,subprocess.SubprocessError) as e:
            stage_errors.append({"stage":"LEGACY_TRANSFER","error":type(e).__name__})
    try:
        # Temporary Dec 3 targeted correction: skip low-yield broad repair
        # and re-evaluate existing rows under exact Rules-race exceptions.
        if TARGET=="2026-12-03":
            review=reviews(active,ov,ev);errors=[]
            actions=[];requests=[]
            # Reuse Shared's verified November 1 race field for Cerulean Summer.
            # The existing mirror requires exact identity and a complete field.
            wanted=[r for r in review["g5-stage167"] if r["horse_id"]=="hrs_37407944" and r.get("expected")=="2026-11-01" and gap(r)]
            cards=[r for r in active if r["horse_id"]=="hrs_37407944"]
            if wanted and cards:
                actions.extend({"route":"EXACT_SHARED_TO_G5_CERULEAN_SUMMER",**x} for x in T.mirror(DB/"shared"/"candidate.sqlite",DB/"shared"/"candidate-reference.csv",DB/"g5-stage167"/"candidate.sqlite",DB/"g5-stage167"/"candidate-reference.csv",wanted,cards))
            if monthly_index and version==135:
                actions+=jumps_monthly_merge(active,monthly_before,src,version)
            else:
                stage_errors.append({"stage":"JUMPS_MONTHLY_MERGE","error":"PINNED_V135_REQUIRED"})
            # Full-census audit and strict HPR dependency remain unchanged.
            jump_ids={str(r["horse_id"]) for r in active if r.get("course") in JUMPS_PRIORITY}
            scoped={v:[r for r in rr if str(r["horse_id"]) in jump_ids] for v,rr in (monthly_tasks(review,monthly_before) if monthly_before else review).items()}
            extra,requests=reviewed_field_repairs([r for r in active if str(r["horse_id"]) in jump_ids],scoped)
            actions+=extra
            review=reviews(active,ov,ev)
            print("STAGE248_EXACT_RULES_SCOPE_REVIEW",sorted(RULES_RACE_IDS),flush=True)
        else:old,review,actions,errors,requests=recover(active,ov,ev,monthly_before)
    except (OSError,ValueError,KeyError,RuntimeError) as e:
        stage_errors.append({"stage":"TARGETED_FORM","error":type(e).__name__});review=reviews(active,ov,ev);actions=[];errors=[];requests=[]
    if monthly_index:
        monthly_after=monthly_compare(active,monthly_index)
        monthly_status["after"]={v:Monthly.summary(rows) for v,rows in monthly_after.items()}
        for v,rows in monthly_after.items():T.dump(OUT/(v+"-monthly-source-after.json"),rows)
        review=monthly_gate(review,monthly_after)
        if TARGET=="2026-12-03":jumps_report(active,review,monthly_after)
        print("STAGE248_MONTHLY_SOURCE_AFTER",json.dumps(monthly_status),flush=True)
    for v,rr in review.items():T.dump(OUT/(v+"-pre-day-form-review.json"),rr)
    # First checkpoint: prior-day form only; current verified fields are then
    # merged, with separate reconciliation status, never treated as full day.
    try:merged,profiles,held=ingest(intake)
    except (OSError,ValueError,KeyError,RuntimeError) as e:
        stage_errors.append({"stage":"INCREMENTAL_INTAKE","error":type(e).__name__});merged=[];profiles={};held=[{"reason":"RETRY_INTAKE_STAGE"}]
    # Strict dependency: never calculate HPR against incomplete form.
    # Require the full declaration census, complete source audit and all
    # elapsed race fields integrated, with no pending metadata.
    intake_state=T.read(intake/"state.json",{})
    form_gaps={v:sum(gap(r) for r in rr) for v,rr in review.items()}
    unresolved_source={v:sum(bool(r.get("unresolved_identity_or_scope_rows")) for r in rows) for v,rows in monthly_after.items()}
    day_complete=(intake_state.get("result_day")==PREV and intake_state.get("status")=="VERIFIED_DAY_INTAKE" and intake_state.get("declared",0)>0 and intake_state.get("verified",0)+len(intake_state.get("abandoned",[]))==intake_state["declared"])
    form_complete=(not any(form_gaps.values()) and not held and day_complete and not stage_errors and monthly_status.get("status")=="ALL_RUNNERS_AUDITED" and set(monthly_after)==set(T.VIEWS) and not any(unresolved_source.values()) and all(len(rr)==len(active) for rr in review.values()))
    if not form_complete:
        hpr={"status":"BLOCKED_PENDING_100_PERCENT_FORM","affected":0,"verified":None,"gaps":None,"form_gaps":form_gaps,"result_fields_complete":day_complete,"integration_held":len(held),"unresolved_source_horses":unresolved_source,"changes":{}}
        print("STAGE248_HPR_SKIPPED_FORM_GATE",json.dumps(hpr),flush=True)
    else:
        backup=W/"stage248-hpr-before.sqlite"
        if CAND.is_file():shutil.copy2(CAND,backup)
        try:hpr=rate(active,review,profiles,ev,m)
        except (OSError,ValueError,KeyError,RuntimeError) as e:
            if backup.is_file():shutil.copy2(backup,CAND)
            else:CAND.unlink(missing_ok=True)
            stage_errors.append({"stage":"HPR","error":type(e).__name__});hpr={"status":"HPR_RETRY_REQUIRED","affected":0,"verified":0,"gaps":None}
        backup.unlink(missing_ok=True)
    views={}
    for v in T.VIEWS:
        db=DB/v/"candidate.sqlite";ref=DB/v/"candidate-reference.csv"
        with sqlite3.connect(db) as c:
            assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
            d,n=c.execute("select max(race_date),count(*) from historical_races").fetchone()
            nr=c.execute("select count(*) from historical_runs").fetchone()[0]
            assert d<TARGET
        views[v]={"through":d,"races":n,"runners":nr,"database_sha256":T.sha(db),"reference_sha256":T.sha(ref)}
    gaps={v:[r for r in rr if gap(r)] for v,rr in review.items()}
    T.dump(OUT/"form-review-requests.json",gaps)
    state={"target":TARGET,"result_day":PREV,"status":"PRE_DAY_FORM_VERIFIED" if not any(gaps.values()) else "PRE_DAY_FORM_GAPS","races":len({r["race_id"] for r in active}),"active_runners":len(active),"initial_form_gaps":{v:sum(gap(r) for r in rr) for v,rr in old.items()},"form_gaps":{v:len(rr) for v,rr in gaps.items()},"overlaps":ov,"form_actions":legacy_actions+actions,"external_errors":errors,"external_requests":requests,"incremental_merges":merged,"incremental_held":held,"hpr":hpr,"monthly_source_audit":monthly_status,"stage_errors":stage_errors,"checkpoint_status":"VERIFIED_PARTIAL" if stage_errors or any(gaps.values()) or held or hpr.get("status")!="HPR_VERIFIED_SCOPE" else "VERIFIED_SCOPE","score_ready":False,"production_changed":False}
    T.dump(OUT/"state.json",state);T.dump(DB/"stage248-state.json",state)
    new={**m,"target_exclusive":TARGET,"views":views,"candidate_hpr_sha256":T.sha(CAND) if CAND.is_file() else None,"monday_census_sha256":None,"monday_final_sha256":None,"production_changed":False}
    T.dump(DB/"manifest.json",new);T.dump(OUT/"checkpoint-manifest.json",new)
    print("STAGE248_FORM_HPR",json.dumps({k:v for k,v in state.items() if k not in ("form_actions","external_requests","overlaps","incremental_merges")},default=str),flush=True)

if __name__=="__main__":main()
