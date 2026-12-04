#!/usr/bin/env python3
"""Read-only input/provenance audit. No scoring, betting, publication or raw historical exports."""
import collections as C, csv, hashlib, json, pathlib as P, re, sqlite3, subprocess, sys
OUT=P.Path("parity-report");OUT.mkdir(exist_ok=True)
def write(name,obj):
    (OUT/name).write_text(json.dumps(obj,indent=2,default=str)+"\n")
    print(name,json.dumps(obj,default=str),flush=True)
def one(root,name):
    xs=list(P.Path(root).rglob(name))
    assert len(xs)==1,(root,name,len(xs))
    return xs[0]
def connect(p):
    return sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True)
def fingerprint(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def profile(db,ref):
    refs=C.Counter();periods=[("warmup","1988-01-01","2022-01-01"),("D142_training","2023-01-01","2026-10-01"),("Dc_train","2024-01-01","2025-01-01"),("Dc_validation","2025-01-01","2026-01-01"),("post_Q3","2026-10-01","2026-11-11"),("recent","2026-11-11","2026-11-30")]
    def jump(typ):return any(k in str(typ).lower() for k in ("hurdle","chase","nh flat","national hunt flat","bumper"))
    with ref.open(encoding="utf-8-sig",newline="") as f:
        for x in csv.DictReader(f):
            if not jump(x.get("race_type")):continue
            for label,lo,hi in periods:
                if lo<=x.get("date","")<hi:refs[label,str(x.get("region_scope") or "blank"),"point-to-point" in str(x.get("race_name","")).lower()]+=1
    with connect(db) as c:
        tables={r[0] for r in c.execute("select name from sqlite_master where type='table'")}
        result={"database_sha256":fingerprint(db),"reference_sha256":fingerprint(ref),"tables":sorted(tables),"range":c.execute("select min(race_date),max(race_date),count(*) from historical_races").fetchone(),"runners":c.execute("select count(*) from historical_runs").fetchone()[0],"jump_reference_counts":[[a,b,d,n] for (a,b,d),n in sorted(refs.items())],"periods":{}}
        jp="(lower(r.race_type) like '%hurdle%' or lower(r.race_type) like '%chase%' or lower(r.race_type) like '%nh flat%' or lower(r.race_type) like '%national hunt flat%' or lower(r.race_type) like '%bumper%')"
        cols={r[1] for r in c.execute("pragma table_info(historical_runs)")}
        fields=[k for k in ("horse_source_id","sire","dam","trainer","jockey","official_rating","weight_lbs","rpr","topspeed","beaten","race_comment","sp_decimal") if k in cols]
        for label,lo,hi in periods:
            p=[lo,hi]
            row=c.execute("select count(distinct r.id),count(*)"+ "".join(",sum(case when u."+k+" is null or cast(u."+k+" as text)='' then 1 else 0 end)" for k in fields)+" from historical_races r join historical_runs u on u.race_id=r.id where r.race_date>=? and r.race_date<? and "+jp,p).fetchone()
            result["periods"][label]={"races":row[0],"runners":row[1],"missing_features":dict(zip(fields,row[2:]))}
        if "historical_race_details" in tables:
            result["race_details_columns"]=[x[1] for x in c.execute("pragma table_info(historical_race_details)")]
            result["race_details_rows"]=c.execute("select count(*) from historical_race_details").fetchone()[0]
        return result
def compare(base,other):
    with connect(base) as c:
        c.execute("attach database ? as candidate",(other.resolve().as_uri()+"?mode=ro",))
        result={}
        for label,lo,hi in [("warmup","1988-01-01","2022-01-01"),("D142_train","2023-01-01","2026-10-01"),("Dc_train","2024-01-01","2025-01-01"),("Dc_validate","2025-01-01","2026-01-01"),("recent_common","2026-10-01","2026-11-11")]:
            p=(lo,hi)
            scope=" where r.race_date>=? and r.race_date<? and (lower(r.race_type) like '%hurdle%' or lower(r.race_type) like '%chase%' or lower(r.race_type) like '%nh flat%' or lower(r.race_type) like '%bumper%')"
            miss=c.execute("select count(*) from historical_races r left join candidate.historical_races q on q.id=r.id"+scope+" and q.id is null",p).fetchone()[0]
            extra=c.execute("select count(*) from candidate.historical_races r left join historical_races q on q.id=r.id"+scope+" and q.id is null",p).fetchone()[0]
            fields=["race_type","surface","distance_f","going","race_class"]
            changed=c.execute("select "+",".join("sum(r."+k+" is not q."+k+")" for k in fields)+" from historical_races r join candidate.historical_races q on q.id=r.id"+scope,p).fetchone()
            uf=["horse_source_id","sire","dam","finish_pos","outcome","trainer","jockey","official_rating","weight_lbs","rpr","topspeed","beaten"]
            values=c.execute("select count(*),"+",".join("sum(u."+k+" is not v."+k+")" for k in uf)+" from historical_races r join historical_runs u on u.race_id=r.id join candidate.historical_runs v on v.race_id=u.race_id and v.runner_key=u.runner_key"+scope,p).fetchone()
            result[label]={"missing_base_race_ids":miss,"additional_race_ids":extra,"race_metadata_differences":dict(zip(fields,changed)),"matched_runner_keys":values[0],"runner_value_differences":dict(zip(uf,values[1:]))}
        return result
def database():
    base=one("parity-input/stage2","historical_ukie_staging.sqlite")
    ref=one("parity-input/stage4","all_races_with_reference_event_ids.csv")
    launch=P.Path("stage239-work/restored")
    m=json.loads((launch/"manifest.json").read_text())
    assert m["target_exclusive"]=="2026-11-30"
    write("original-core-profile.json",profile(base,ref))
    for v in ("shared","g5-stage167"):
        db=launch/v/"candidate.sqlite";rr=launch/v/"candidate-reference.csv"
        write(v+"-launch-profile.json",profile(db,rr))
        write(v+"-vs-original-core.json",compare(base,db))
    write("scope.json",{"standalone_core_source_run":43089770857,"launch_checkpoint_run":46292321767,"standalone_effective_history_note":"Stage167 reconstructs v132 + verified overlays for standalone D142/G5/146 after Nov20; core comparison alone is not exact effective standalone parity. D(c) uses v129 and separate enrichment/cache.","no_rank_replay":True,"production_changed":False})
def provenance():
    p=one("parity-input/selection","settlements.csv")
    rows=list(csv.DictReader(p.open(encoding="utf-8-sig")))
    selected={"D(c)","A","D142_LONG_CORE_FORM_OR_WEIGHT","G5_STRENGTH_QUARTERLY","STAGE146_A_RETRAINED_TRENDS"}
    source=C.defaultdict(set)
    for r in rows:
        if r.get("scope")=="standalone" and r.get("model") in selected:
            source[r["model"]].add(str(r.get("source","")))
    inv={}
    for model,refs in source.items():
        by=C.Counter(x.split(":")[0] for x in refs)
        runs=sorted({int(m.group(1)) for x in refs if (m:=re.match(r"artifact:(\d+):",x))})
        inv[model]={"sources":sorted(refs),"artifact_runs":runs,"source_types":dict(by)}
    write("actual-standalone-provenance.json",inv)
    # Inspect archived launch and standalone audit metadata, not raw database contents.
    output=[]
    for f in P.Path("parity-input/launch").rglob("*.json"):
        if "audit" not in f.name.lower() and "provenance" not in f.name.lower():continue
        if f.stat().st_size>500000:continue
        obj=json.loads(f.read_text())
        if not isinstance(obj,dict):continue
        keep={k:v for k,v in obj.items() if k in ("model","model_version","training_races","trained_through","historical_source_through","historical_results_through","hpr_coverage","historical_source_age_days","1988_2021_verified_warmup_races","cohort_alignment","baseline_audit","extension_audit","weight_audit","source_sha256","generated_engine_sha256","policy","status")}
        if keep:output.append({"file":f.name,"metadata":keep})
    write("launch-audits.json",output)
if __name__=="__main__":
    {"database":database,"provenance":provenance}[sys.argv[1]]()
