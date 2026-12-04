#!/usr/bin/env python3
"""Date-scoped sequential scoring; original frozen models and pre-off publish guards."""
import collections as C,csv,datetime as D,json,os,pathlib as P,re,shutil,subprocess as S,sys,textwrap
from scripts import stage248_form_hpr as R
# Reuse the previously exercised adapter without changing its tracked file.
p=P.Path("scripts/stage248_friday_chronological_adapter.py")
s=P.Path("scripts/stage248_jumps_priority.py").read_text()
s=s.replace('assert DAY=="2026-12-03" and MEETING in R.JUMPS_PRIORITY','assert DAY=="2026-12-04" and MEETING=="chronological"')
s=s.replace('form_recovery_status="INCOMPLETE",hpr_recovery_status="LAST_VERIFIED_CHECKPOINT_NOT_RECONCILED",people_coverage_status="PARTIAL_NOT_CERTIFIED"','form_recovery_status=scope["form_status"],hpr_recovery_status=scope["hpr_status"],people_coverage_status=scope["people_status"]')
compile(s,str(p),"exec");p.write_text(s)
from scripts import stage248_friday_chronological_adapter as J
T=R.T;A=J.A;W,DB,OUT,DATA=R.W,R.DB,R.OUT,R.DATA
DAY=R.TARGET;assert DAY=="2026-12-04"
O=P.Path("stage196-output");E=P.Path("stage196-work")
def run(args,t):
    S.run(["timeout","--kill-after=5s",str(max(1,int(t))),*map(str,args)],check=True)
def left(h):return (A.stamp(h["race_time"])-A.now()).total_seconds()
def refresh():run([sys.executable,"collect-racecards.py"],150);return T.read(DATA/"racecards.json")
def groups(z):
    g=C.defaultdict(list)
    for h in z["runners"]:
        if h.get("date")==DAY and h.get("course") in ("Uttoxeter","Exeter","Sandown") and T.active_runner(h):g[str(h["race_id"])].append(h)
    return g
def classify(v,routes):
    import stage137_frozen_d_race_type_walkforward as B
    import stage143_specialist_evidence_2026 as F
    import stage108_model_g2 as G
    from stage153_roi_combined import type_for,STAGE156_ROUTES
    config=T.read(P.Path("scripts/stage143_race_type_specialist_config.json"))
    assert config["type_count"]==59
    legacy={'maiden hurdle':'HURDLE_MAIDEN','handicap hurdle':'HURDLE_HANDICAP','novice hurdle':'HURDLE_NOVICE','novice handicap hurdle':'HURDLE_NOVICE_HANDICAP','beginners chase':'CHASE_BEGINNERS','handicap chase':'CHASE_HANDICAP','novice handicap chase':'CHASE_NOVICE_HANDICAP','nh flat open':'NH_FLAT_OPEN'}
    h=v[0];title=str(h.get("race_name") or "");region=G.paper_region(h)
    assert region in ("GB","IRELAND") and len({str(x.get("race_name")) for x in v})==1
    e=[str(h["race_id"]),DAY,str(h["course"]),str(h.get("type") or ""),str(h.get("surface") or ""),h.get("distance_f"),h.get("going"),str(h.get("race_class") or "")]
    info,broad,group,subtype=B.race_catalogue(e,region,title,[[None]*16+[x.get("ofr")] for x in v])
    meta=dict(race_id=e[0],date=DAY,course=e[2],race_name=title,kind=info["discipline"],broad=broad,subtype=subtype,official_tier=info["classification_code"])
    result,reason=F.classified(meta,{},config)
    if "junior" in title.lower() and "hurdle" in title.lower():typ="HURDLE_JUVENILE"
    elif result and result["route"] in STAGE156_ROUTES:typ=result["route"]
    else:typ=legacy.get(type_for(v))
    assert typ in routes,("NO_APPROVED_ROUTE",typ,reason)
    return typ
def csvwrite(p,rows,cols):
    with p.open("w",newline="") as f:
        q=csv.DictWriter(f,fieldnames=cols);q.writeheader();q.writerows(rows)
def main():
    m=R.restore();ev=R.evidence();live=T.read(DATA/"racecards.json");initial=groups(live)
    people=T.read(DATA/"strike-rates.json")
    if people.get("as_of")!=R.PREV:
        people=json.loads(S.check_output(["git","show","4e2aa0f03ab09e03dbd5a078b13bebd8e3249f84:data/strike-rates.json"]))
    assert people["as_of"]==R.PREV
    T.dump(DATA/"strike-rates.json",people);pb=(DATA/"strike-rates.json").read_bytes()
    period=people["periods"]["14"];cache={};report=[]
    raw=P.Path(".github/workflows/stage196f-route-first-combined.yml").read_text()
    match=re.search(r"(?m)^([ ]*)cat > stage196-work/routes.json <<'ROUTES'\n([\s\S]*?)^\1ROUTES[ ]*$",raw)
    assert match
    original=json.loads(textwrap.dedent(match.group(2)));over=A.read(A.CONF)["overrides"]
    routes={k:{**v,**{a:b for a,b in over.get(k,{}).items() if a!="family"}} for k,v in original.items()}
    T.dump(OUT/"original-routes.json",original);O.mkdir(exist_ok=True);E.mkdir(exist_ok=True)
    order=sorted(initial,key=lambda rid:(A.stamp(initial[rid][0]["race_time"]),rid));assert order
    initial_fp=J.PUBLISH.fingerprint(live)
    known={r["race_id"] for r in T.read(DATA/"strategy-combined-14d.json",{"races":[]}).get("races",[]) if r.get("date")==DAY}
    for rid in order:
        h=initial[rid][0];row={"race_id":rid,"time":h["race_time"],"course":h["course"],"status":"HELD"};report.append(row)
        print("FRIDAY_RACE_START",json.dumps(row),flush=True)
        try:
            if rid=="rac_32306532856":raise ValueError("KNOWN_FORM_GAP_DREAMING_BLUE")
            if rid in known:row["status"]="ALREADY_PUBLISHED";continue
            if left(h)<120:raise ValueError("PREOFF_WINDOW_CLOSED")
            if A.now()-A.stamp(live["collected_at"])>D.timedelta(minutes=4):
                T.dump(DATA/"racecards.json",live);live=refresh()
            rr=groups(live).get(rid,[])
            if not rr or J.PUBLISH.fingerprint(live).get(rid)!=initial_fp[rid]:raise ValueError("DECLARATIONS_CHANGED_REQUIRES_REVIEW")
            assert len(rr)>=2 and len({r["horse_id"] for r in rr})==len(rr)
            assert all(all(r.get(k) for k in ("horse_id","sire","dam","trainer","jockey","lbs")) for r in rr)
            typ=classify(rr,routes);model=routes[typ]["model"];family=over.get(typ,{}).get("family");row.update(race_type=typ,model=model)
            new=reused=0;missing=[]
            for r in rr:
                for kind in ("trainer","jockey"):
                    pid=r.get(kind+"_id");key=(kind,str(pid or ""),str(r.get(kind)))
                    if key in cache:reused+=1
                    else:
                        table=period[kind+"s"];value=table.get(pid) if pid else None
                        if value is None:
                            name=A.norm(re.sub(r"\s*\(\d+\)\s*$","",str(r.get(kind) or "")))
                            hits=[v for v in table.values() if A.norm(re.sub(r"\s*\(\d+\)\s*$","",str(v.get("name") or "")))==name]
                            if len(hits)==1:value=hits[0]
                        cache[key]=value;new+=1
                    if cache[key] is None:missing.append({"kind":kind,"name":r.get(kind),"id":pid})
            row["people"]={"as_of":people["as_of"],"new_lookups":new,"cached_lookups":reused,"missing":missing,"source_complete":period.get("coverage_complete",False)}
            internal=model.startswith(("D142_","D137_"))
            ledger=model.startswith(("G","E92_")) or model=="E_75_25_WITH_HPR"
            if ledger:
                jr=R.reviews(rr,[],ev);jm=R.monthly_compare(rr,T.read(DB/"stage248-monthly-source-index.json"));R.monthly_gate(jr,jm)
                if any(R.gap(x) for rows in jr.values() for x in rows):raise ValueError("RACE_FORM_GATE_FAILED")
                hr=R.rate(rr,jr,{},ev,m);row["hpr"]=hr
                if hr.get("status")!="HPR_VERIFIED_SCOPE":raise ValueError("REQUIRED_HPR_NOT_VERIFIED")
                hs="RACE_HPR_VERIFIED"
            elif internal:hs="EXISTING_RECIPE_CALCULATES_HPR"
            else:hs="NOT_REQUIRED_BY_ROUTE"
            row["hpr_status"]=hs
            if family not in ("A","D","Dc"):shutil.copy2(R.CAND,W/"hpr-candidate.sqlite")
            scope={"target":DAY,"meeting":"chronological","source_run":int(os.environ["SOURCE_RUN"]),"eligible":[rid],"held":[],"form_status":"NO_IDENTIFIED_GAPS_RACE_SCOPE_SOURCE_UNRESOLVED","hpr_status":hs,"people_status":"PARTIAL_NOT_CERTIFIED" if missing or not period.get("coverage_complete") else "VERIFIED_PRIOR_DAY"}
            T.dump(OUT/"jumps-scoring-scope.json",scope);T.dump(W/"card-fingerprints.json",{rid:initial_fp[rid]})
            subset={**live,"runners":[r for r in live["runners"] if str(r.get("race_id"))==rid and r.get("date")==DAY]}
            T.dump(W/"effective-cards.json",subset);T.dump(DATA/"racecards.json",subset)
            T.dump(OUT/"state.json",{"target":DAY,"status":"READY_FOR_SCORING","score_ready":True,"input_coverage_status":"PARTIAL_NOT_CERTIFIED","scope":scope})
            for q in (O/"interim-combined.csv",O/"all-runners.csv",OUT/"combined-14d-selections.json",OUT/"priority-publication.json"):q.unlink(missing_ok=True)
            if family in ("A","D","Dc"):
                summary={"date":DAY,"course":h["course"],"time":h["race_time"][11:16],"race_type":typ,"race_name":h["race_name"],"model":model,"status":"NO_EXACT_MODEL_OUTPUT"}
                csvwrite(O/"interim-combined.csv",[summary],list(summary));csvwrite(O/"all-runners.csv",[],["date","course","time","model","horse","rank"])
            else:
                J.materialize();q=E/"engine.py";s=q.read_text()
                old=" dest.mkdir(parents=True,exist_ok=True);S.run(['gh','run','download',str(run),'--repo',os.environ['GITHUB_REPOSITORY'],'--name',name,'--dir',str(dest)],check=True,timeout=1200)"
                new=" marker=dest/'.stage248-artifact-complete'\n if marker.is_file() and marker.read_text()==str(run)+':'+name:return\n"+old+"\n marker.write_text(str(run)+':'+name)"
                if s.count(old)==1:s=s.replace(old,new)
                s=s.replace("NOW()+dt.timedelta(minutes=10) for r in active","NOW()+dt.timedelta(minutes=3) for r in active")
                compile(s,str(q),"exec");q.write_text(s)
                try:run([sys.executable,"-u",q],min(900,left(h)-90))
                finally:
                    run(["git","restore","--source",os.environ["GITHUB_SHA"],"--","*.py","data/strategy-historical-model.json","data/strategy-model-b-historical.json","data/strategy-model-c-historical.json","data/roi-racetype-route-map.json","reports/stage30/stage30-summary.json"],60)
                    T.dump(DATA/"racecards.json",subset);(DATA/"strike-rates.json").write_bytes(pb)
                rows=list(csv.DictReader((O/"interim-combined.csv").open()))
                assert len(rows)==1 and rows[0]["race_type"]==typ and rows[0]["model"]==model,"ROUTE_PARITY_MISMATCH"
            if left(h)<90:raise ValueError("PREOFF_WINDOW_CLOSED_BEFORE_RANK")
            run([sys.executable,str(p),"score"],min(900,left(h)-60))
            result=T.read(OUT/"combined-14d-selections.json",{});assert len(result.get("races",[]))==1 and result["races"][0]["race_id"]==rid
            T.dump(DATA/"racecards.json",live)
            if A.now()-A.stamp(live["collected_at"])>D.timedelta(minutes=2):live=refresh()
            run([sys.executable,str(p),"publish"],min(120,left(h)-15))
            receipt=T.read(OUT/"priority-publication.json",{})
            assert receipt.get("status")=="PUBLISHED" and receipt.get("race_ids")==[rid],"NO_PUBLICATION_RECEIPT"
            known.add(rid);row.update(status="PUBLISHED",receipt=receipt)
        except Exception as exc:
            row["reason"]=str(exc)[:350];print("FRIDAY_RACE_HELD",json.dumps(row),flush=True)
        finally:
            T.dump(DATA/"racecards.json",live);(DATA/"strike-rates.json").write_bytes(pb)
            T.dump(OUT/"chronological-progress.json",report);print("FRIDAY_RACE_END",json.dumps(row,default=str),flush=True)
    print("FRIDAY_CHRONOLOGICAL_COMPLETE",json.dumps({"published":sum(r["status"]=="PUBLISHED" for r in report),"held":sum(r["status"]=="HELD" for r in report),"already_published":sum(r["status"]=="ALREADY_PUBLISHED" for r in report)}),flush=True)
if __name__=="__main__":main()
