"""Prospective 26 Dec inputs adapter. Reuses frozen scoring functions, not fitted replacements."""
import ast, collections as C, csv, datetime as dt, gzip, hashlib, json, math, os, pathlib as P, re, sqlite3, statistics as S, textwrap
ROOT=P.Path(os.environ["PRIVATE"])
REPO=P.Path.cwd()
R=REPO/"research"
P26=R/"christmas-2026-prospective"
BASE=R/"christmas-deep-trends-2011-2025"
LIM=R/"limerick-christmas-deep-trends-2011-2025"
WF=REPO/".github/workflows"
DATE="2026-12-26"
def read(p):return json.loads(P.Path(p).read_text())
def readgz(p):return json.loads(gzip.open(p,"rt").read())
def normal(s):return re.sub(r"[^a-z0-9]+"," ",str(s or "").lower()).strip()
def write(p,x):P.Path(p).write_text(json.dumps(x,ensure_ascii=False,allow_nan=False))
def heredoc(path,name):
    text=path.read_text(); start=text.index("cat > "+name+" <<'PY'\n")+len("cat > "+name+" <<'PY'\n")
    end=text.index("\n          PY",start)
    return textwrap.dedent(text[start:end])
def namespace(source,extra,assignments=()):
    tree=ast.parse(source)
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) or isinstance(n,ast.Assign) and all(isinstance(t,ast.Name) and t.id in assignments for t in n.targets)]
    ns=dict(C=C,csv=csv,dt=dt,gzip=gzip,hashlib=hashlib,json=json,math=math,P=P,re=re,sqlite3=sqlite3,S=S,**extra)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),"<frozen-source-functions>","exec"),ns)
    return ns
def assert_digest(p,d):
    with p.open("rb") as f:assert hashlib.file_digest(f,"sha256").hexdigest()==d
db=ROOT/"extract/shared/candidate.sqlite"
manifest=read(ROOT/"extract/christmas-history-manifest.json")
assert_digest(db,manifest["db_sha256"])
overlay=read(ROOT/"overlay.json")
conn_review=read(ROOT/"connections.json")
card=read(P26/"opening-day-two-source-card-candidates-20261224.json")
refresh=read(P26/"opening-declaration-refresh-20261225.json")
conditions=read(P26/"opening-day-current-conditions-20261225.json")
review=read(P26/"opening-debutant-final-review-20261225.json")
profile_report=read(ROOT/"profile-preflight.json")
policy=read(P26/"model-policy.json")
assert policy["mode"]=="private_research_only" and not policy["recovery"]["publish_to_hot_pots"]
assert profile_report["counts"]=={"PROFILE_AVAILABLE":20}
assert refresh["matched_candidate_names"]==238 and conditions["active_count"]==237
assert len(review["rows"])==20 and all(x["status"]=="SUPPORTED_NO_PREVIOUS_DOMESTIC_RULES_START" and x["latest_sources"] for x in review["rows"])
idx=lambda x:(x["meeting"],x["time"],x["horse"])
career={idx(x):x for x in overlay["career"]}; links={idx(x):x for x in conn_review}
assert len(career)==len(links)==238
deb={idx(x) for x in review["rows"]}
assert deb=={k for k,x in career.items() if x["status"]=="LIKELY_DEBUT_NO_EXACT_HISTORY"}
assert len(overlay["patches"])==39 and len(overlay["race_field_resolutions"])==2
assert sum(len(x["uk_ie_candidates"]) for x in career.values())==2141
cx=sqlite3.connect(db);cx.row_factory=sqlite3.Row
assert cx.execute("select max(race_date) from historical_races").fetchone()[0]=="2026-12-22"
for e in overlay["patches"]:
    field=e["field"];assert field in ("sp_decimal","weight_lbs")
    old=cx.execute(f"select {field} from historical_runs where race_id=? and runner_key=?",(e["race_id"],e["runner_key"])).fetchall()
    assert len(old)==1 and old[0][0] in (None,"")
    hit=cx.execute(f"update historical_runs set {field}=? where race_id=? and runner_key=?",(e["value"],e["race_id"],e["runner_key"]))
    assert hit.rowcount==1
cx.commit()
meta_comb=readgz(BASE/"identity-audit.json.gz");meta_lim=read(LIM/"identity-audit.json")
assert isinstance(meta_comb,list) and isinstance(meta_lim,list)
REF={}
with (ROOT/"ref/all_races_with_reference_event_ids.csv").open(encoding="utf-8-sig",newline="") as f:
    for m in csv.DictReader(f):
        if m["date"]<"2026-01-01":
            REF[m["stage2_race_id"]]=(m["race_name"],m["event_id"] if m["match_status"] in ("CURATED_CANDIDATE","REFERENCE_SERIES_CANDIDATE","STRONG_AUTOMATED") else "",m["region_scope"])
series_comb={str(x["stage2_race_id"]):x.get("series") for x in meta_comb}
series_lim={str(x["stage2_race_id"]):x.get("series") for x in meta_lim}
base_src=(BASE/"scoring-specification.py").read_text()
lim_src=heredoc(WF/"limerick-christmas-deep-relative-ability.yml","deep.py")
chall_src=heredoc(WF/"christmas-relative-ability-challengers.yml","experiment.py")
spec_src=heredoc(WF/"christmas-three-meetings-v6-v10.yml","scoring.py")
d1=namespace(base_src,{"REF":REF,"SERIES":series_comb},("MODELS","NR"))
d2=namespace(lim_src,{"REF":REF,"SERIES":series_lim},("MODELS","NR"))
common={"DB":db,"OUT":ROOT/"out"}
ch=namespace(chall_src,common,("MODELS","NR","FIELDS","LABELS"))
sp=namespace(spec_src,{**common,"IDENTITY":meta_comb+meta_lim},("MODELS","NR","FIELDS","LABELS","NEW","ALL","COURSES","ABILITY","SUIT","CONNECT","MARKET"))
profiles1=readgz(BASE/"final-2011-2025-deep-trend-profiles.json.gz")
profiles2=readgz(LIM/"final-2011-2025-deep-trend-profiles.json.gz")
profiles2=profiles2.get("profiles",profiles2)
profile_idx={(x["meeting"],x["time"]):x for x in profile_report["races"]}
condition_idx={(x["meeting"],x["time"]):x for x in conditions["races"]}
nr={(x["meeting"],x["time"],x["horse"]) for x in refresh["nonrunner_reports"]}
assert len(nr)==1
# Exact canonical pre-race historical rows, never a name-only fuzzy search.
def historical(z):
    rec=cx.execute("""select u.*,r.race_date as race_date,r.course as course,r.going as going,r.distance_f as distance_f,r.race_type as race_type,r.surface as surface,r.race_class as race_class,d.pattern as pattern,d.race_name as race_name from historical_runs u join historical_races r on r.id=u.race_id left join stage65p_race_details d on d.race_id=r.id where u.race_id=? and u.runner_key=?""",(z["race_id"],z["runner_key"])).fetchall()
    assert len(rec)==1
    h=dict(rec[0])
    assert h["race_date"]==z["audit_date"] and h["course"]==z["audit_course"] and h["race_date"]<DATE
    assert h["sp_decimal"] is not None and h["weight_lbs"] is not None
    return h
def suffix(s):
    m=re.search(r"\s*\(([A-Z]{2,3})\)$",s);return (s[:m.start()].strip(),m[1]) if m else (s,"")
def key(r):return ch["key"](r)
fields={};hist=C.defaultdict(list);target_meta={};display={};resolved_connections=({},{});counts=C.Counter()
for r in card["races"]:
    meeting,time=r["meeting"],r["time"];pr=profile_idx[meeting,time];co=condition_idx[meeting,time]
    rid="prospective-20261226-"+normal(meeting)+"-"+time.replace(":","")
    race_type="nh flat" if co["race_type"]=="bumper" else co["race_type"]
    n=r["race_name"];m=re.search(r"Class\s*(\d)",n,re.I);g=re.search(r"Grade\s*(\d)",n,re.I)
    dist=d1["dist"](n.split()[0]);assert dist>0
    # Match the represented full course name in the approved historical rows, not a new spelling.
    course=meeting
    meta=dict(stage2_race_id=rid,date=DATE,meeting=meeting,course=course,race_name=n,race_type=race_type,series=pr["series"],distance=n.split()[0],time=time)
    target_meta[rid]=meta;fields[rid]=[]
    (series_lim if meeting=="Limerick" else series_comb)[rid]=pr["series"]
    for h in r["runners"]:
        k=(meeting,time,h["horse"])
        if k in nr:continue
        ca=career[k];cn=links[k];assert not cn["withdrawal_reported"]
        past=sorted([historical(x["row"]) for x in ca["uk_ie_candidates"]],key=lambda z:(z["race_date"],str(z["race_id"])))
        assert len({(z["race_id"],z["runner_key"]) for z in past})==len(past)
        sec=h["secondary"];name,country=suffix(sec["horse"]);assert country
        last=past[-1] if past else None
        # Latest canonical spelling for horses with a validated career; current card identity for debutants.
        rr=dict(race_id=rid,horse_name=h["horse"],horse_name_norm=last["horse_name_norm"] if last else normal(name),horse_country=last["horse_country"] if last else country,foaled=last.get("foaled") if last else None,age=h["age"],sex=last.get("sex") if last and last.get("sex") else sec["sex_colour"].split()[-1],sire=last.get("sire") if last and last.get("sire") else suffix(sec["sire"])[0],dam=last.get("dam") if last and last.get("dam") else suffix(sec["dam"])[0],official_rating=h["official_rating"],weight_lbs=h["weight_lb"],race_date=DATE,course=course,going=co["going_primary"],distance_f=dist,race_type=race_type,surface="Turf",race_class=m[1] if m else None,pattern="Grade "+g[1] if g else None,race_name=n,age_band=None)
        for i,k2 in enumerate(("trainer","jockey")):
            v=cn[k2];assert not v["final_review"].startswith("PENDING") and v["resolved_runs"] is not None
            raw=re.sub(r"\s*\(\d+\)$","",h[k2]).strip()
            rr[k2]=v["resolved_model_key"] or raw
            nm=normal(rr[k2])
            a=[v["resolved_runs"],v["resolved_wins"]]
            assert nm not in resolved_connections[i] or resolved_connections[i][nm]==a
            resolved_connections[i][nm]=a
        assert not any(x in rr for x in ("sp_decimal","finish_pos","outcome","rpr","topspeed","beaten"))
        kk=key(rr);assert kk not in hist or hist[kk]==past
        hist[kk]=past
        fields[rid].append(rr);display[(rid,kk)]=h
        counts["runner_rows"]+=1;counts["career_rows"]+=len(past)
    assert len(fields[rid])==co["active_count"] and len({key(z) for z in fields[rid]})==len(fields[rid])
assert counts["runner_rows"]==237 and len(fields)==20
# Prepare immutable-input baseline using the exact frozen ranking implementation and frozen profile.
baseline=[]
for rid,field in fields.items():
    meta=target_meta[rid];islim=meta["meeting"]=="Limerick";d=d2 if islim else d1
    profile=(profiles2 if islim else profiles1)[meta["series"]]
    feat=[]
    for rr in field:
        fp,cats,form,n=d["base_features"](rr,field,hist)
        assert n==len(hist[key(rr)]),("career count mismatch",meta["meeting"],meta["time"])
        feat.append(dict(r=rr,fp=fp,cats=cats,form=form,history_n=n,won=None))
    baseline.append(dict(meta=meta,editions=profile["editions"],trend_active=bool(profile["selected"]),rules=len(profile["selected"]),models=d["ranking"](feat,profile)))
# Invoke the exact challenger and specialist score functions, changing only their data-loading interfaces.
base_doc=dict(year=2026,train_through=2025,selections=baseline,missing=[])
cx.close()
for mod in (ch,sp):
    old_fields=mod["load_fields"]
    def load_fields(dbconn,ids,labels=False,old_fields=old_fields):
        ids=list(ids);target=[i for i in ids if i in fields];old=[i for i in ids if i not in fields]
        assert not (target and labels),"Target labels are prohibited"
        return {**(old_fields(dbconn,old,labels) if old else {}),**{i:fields[i] for i in target}}
    old_hist=mod["load_hist"]
    first=[True]
    def load_hist(dbconn,names,cutoff,lower="2005-01-01",old_hist=old_hist,first=first):
        assert cutoff==DATE
        if first[0]:
            first[0]=False
            return hist
        result=old_hist(dbconn,names,cutoff,lower)
        for k,hh in result.items():
            result[k]=[h for h in hh if not d1["foreign"](h) and "point to point" not in normal(h.get("race_type"))]
        return result
    mod["load_fields"]=load_fields;mod["load_hist"]=load_hist
ch["recent_connections"]=lambda cx,cutoff:resolved_connections
ch["read"]=lambda path:base_doc
ch["OUT"]=ROOT/"challenger";ch["OUT"].mkdir()
ch["score"](2026)
challenger=read(ch["OUT"]/"locked-2026.json")
# Specialist reads the exact original per-meeting baseline divisions; it never receives target outcomes.
sp["read"]=lambda path:{**challenger,"selections":[x for x in challenger["selections"] if (x["meta"]["meeting"]=="Limerick")==("old-limerick" in str(path))]}
sp["OUT"]=ROOT/"specialist";sp["OUT"].mkdir()
sp["score"](2026)
specialist=read(sp["OUT"]/"locked-2026.json")
special_by={x["meta"]["stage2_race_id"]:x for x in specialist["selections"]}
result=[]
for x in challenger["selections"]:
    m=x["meta"];rid=m["stage2_race_id"];pr=profile_idx[m["meeting"],m["time"]];model=pr["route"]
    assert model==("V1_DEEP_TRENDS" if m["meeting"]=="Kempton" else "V3_OPPOSITION" if m["meeting"]=="Leopardstown" else "V2_WEIGHT_ABILITY" if x["handicap"] else "V7_CONNECTIONS")
    if model=="V7_CONNECTIONS":
        spec=special_by[rid]
        # Exactly the frozen V7 formula and tie-break, expanding the top-two result to all runners.
        q=[dict(horse=r["horse"],horse_key=r["horse_key"],score=.20*r["baseline"]+.40*r["connections"]+.40*r["ability"],baseline=r["baseline"],baseline_form=r["baseline_form"]) for r in spec["runner_features"]]
        q.sort(key=lambda r:(-r["score"],-r["baseline"],-r["baseline_form"],tuple(r["horse_key"])))
        assert q[0]["horse_key"]==spec["models"][model]["rank1"] and q[1]["horse_key"]==spec["models"][model]["rank2"]
    else:q=x["models"][model]["rankings"]
    rankings=[]
    for i,r in enumerate(q,1):
        a=display[(rid,tuple(r["horse_key"]))]
        rankings.append(dict(rank=i,horse=a["horse"],model_score=r["score"],trainer=a["trainer"],jockey=a["jockey"],weight_lbs=a["weight_lb"],official_rating=a["official_rating"]))
    assert len(rankings)==len(fields[rid])
    result.append(dict(meeting=m["meeting"],time=m["time"],race_name=m["race_name"],series=m["series"],model=model,profile_editions=pr["editions"],rankings=rankings))
assert len(result)==20 and sum(len(x["rankings"]) for x in result)==237
# Scores are not calibrated probabilities: no invented win percentages.
write(ROOT/"rankings.json",dict(date=DATE,mode="private_prospective_scored_candidate",source_cutoff="2026-12-25",publication="none",lock_status="PRE_LOCK_REVALIDATION_REQUIRED",races=result,score_semantics="Frozen within-field model scores, not calibrated win probabilities",validation_note="Recheck race-day going, withdrawals, reserves and rider changes before prospective lock. No target SP/results used."))
summary=dict(races=len(result),runners=237,models=dict(C.Counter(x["model"] for x in result)),historical_rows_in_active_field=counts["career_rows"],private_scoring_complete=True,locked=False,production_changed=False,emailed=False,score_semantics="not calibrated probabilities")
write(ROOT/"out/summary.json",summary)
print("PROSPECTIVE_SCORE_SUMMARY",json.dumps(summary),flush=True)
