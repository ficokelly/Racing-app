"""Restore exact held Rules references from complete reviewed results; no duplicate races."""
import collections as C
import csv,json,pathlib as P,sqlite3
from scripts import stage248_form_hpr as R
from scripts.stage470_monday_final_exceptions import LADY_PED
T=R.T;T.VIEWS=("shared",)
IN=P.Path("stage471-input");OUT=P.Path("stage471-output")
def main():
    db=R.DB/"shared/candidate.sqlite";ref=R.DB/"shared/candidate-reference.csv";m=T.read(R.DB/"manifest.json")
    assert T.sha(db)==m["views"]["shared"]["database_sha256"] and T.sha(ref)==m["views"]["shared"]["reference_sha256"]
    prior=T.read(IN/"summary.json");assert prior["unique_gap_horses"]==3 and prior["full_day_census_ready"] is True
    active=T.read(R.OUT/"historical-declaration-snapshot.json")["runners"];cards={str(x["horse_id"]):x for x in active}
    reviews=T.read(R.OUT/"shared-form-review.json");old={str(x["horse_id"]):x for x in reviews}
    work=T.read(IN/"gap-worklist.json");ids={str(x["horse_id"]) for x in work["form"]+work["monthly"]};sub=[cards[hid] for hid in ids]
    manual=T.read("data/stage468-monday-consolidated-reviewed-evidence.json")
    with ref.open(encoding="utf-8-sig",newline="") as f:
        rd=csv.DictReader(f);columns=rd.fieldnames;refs=list(rd)
    ref_by={q["stage2_race_id"]:q for q in refs};actions=[]
    for name,date,exact_id in (("Jaipaletemps","2026-11-05","STAGE65L|2026-11-05|plumpton|1522"),("Katie Daniels","2026-11-04","STAGE65L|2026-11-04|wexford|1510"),("Lady Blackmore","2026-11-14",None)):
        e=next(x for x in manual["fields"] if x["horse"]==name and x["date"]==date)
        result=T.external_field(e);wanted={T.V.n(h["horse"]):T.S.state(h) for h in result["runners"]}
        card=next(x for x in sub if x["horse"]==name);targets=[]
        with sqlite3.connect(db) as c:
            for race_id,co in c.execute("select id,course from historical_races where race_date=?",(date,)):
                if T.venue(co)!=T.venue(result["course"]):continue
                race,rows=T.get_full(c,race_id);by={T.V.n(x[3]):x for x in rows if T.V.st(x)[0]!="NR"}
                if set(by)==set(wanted) and len(by)==len([x for x in rows if T.V.st(x)[0]!="NR"]) and all(T.V.st(x)==wanted[k] for k,x in by.items()):targets.append((race_id,race,by))
            if len(targets)!=1 or exact_id and targets[0][0]!=exact_id:
                actions.append({"horse":name,"status":"HELD_NO_UNIQUE_EXACT_RESULT","matches":[x[0] for x in targets]});continue
            race_id,race,by=targets[0];x=by[T.V.n(name)]
            before=T.V.aid(x);after=dict(before)
            if name=="Lady Blackmore":
                # Horse-specific documented alias only; do not broaden identity policy.
                assert T.E.parent(card["sire"])==T.E.parent("Bathyrhon") and T.E.parent(card["dam"])==T.E.parent("Pennsylvanie I")
                if x[17] and T.E.parent(x[17])!=T.E.parent(card["sire"]):
                    actions.append({"horse":name,"race":race_id,"status":"HELD_SIRE_CONFLICT"});continue
                if x[18] and T.E.parent(x[18]) not in {T.E.parent("Pennsylvanie"),T.E.parent("Pennsylvanie I")}:
                    actions.append({"horse":name,"race":race_id,"status":"HELD_DAM_CONFLICT"});continue
                after["sire"]=card["sire"];after["dam"]=card["dam"]
                if not after["horse_id"]:after["horse_id"]=card["horse_id"]
            if not T.E.exact(card,after) or T.V.conflict(card,after):
                actions.append({"horse":name,"race":race_id,"status":"HELD_IDENTITY_CONFLICT","observed":before});continue
            if before!=after:
                c.execute("create table if not exists stage471_exact_identity_repairs (race_id text,runner_key text,original_json text,canonical_json text,primary key(race_id,runner_key))")
                c.execute("insert or ignore into stage471_exact_identity_repairs values(?,?,?,?)",(race_id,x[1],json.dumps(before),json.dumps(after)))
                c.execute("update historical_runs set horse_source_id=?,sire=?,dam=? where race_id=? and runner_key=?",(after["horse_id"],after["sire"],after["dam"],race_id,x[1]))
            prev=ref_by.get(race_id)
            title=result["race_name"];kind=result["type"]
            region=T.R.region(result["course"])
            row={**(prev or {}),"stage2_race_id":race_id,"date":date,"course":race[2],"race_type":kind,"race_name":title,"region_scope":region,"source_race_id":(prev or {}).get("source_race_id") or race_id}
            assert T.eligible_ref(row)
            # Exact independently reviewed field, uniquely matched names AND outcomes.
            if prev is None:refs.append(row)
            elif not T.eligible_ref(prev):
                for i,q in enumerate(refs):
                    if q["stage2_race_id"]==race_id:refs[i]=row
            else:row=prev
            ref_by[race_id]=row
            actions.append({"horse":name,"status":"EXACT_RULES_REFERENCE_REPAIRED","race":race_id,"prior_reference":prev,"reference":row,"sources":e["sources"]})
    tmp=ref.with_suffix(".stage471.tmp")
    with tmp.open("w",encoding="utf-8",newline="") as f:
        wr=csv.DictWriter(f,fieldnames=columns,extrasaction="ignore");wr.writeheader();wr.writerows(refs)
    tmp.replace(ref)
    fresh,_,_=T.audit(db,ref,sub,[],True,{"scope":[]})
    for x in fresh:
        if x["status"]=="VERIFIED_RULES_HISTORY":old[str(x["horse_id"])].update(x)
    index=T.read(R.DB/"stage248-monthly-source-index.json")
    monthly=T.read(R.OUT/"shared-monthly-source-audit.json");new=R.monthly_compare(sub,index)["shared"]
    by={str(x["horse_id"]):x for x in new};monthly=[by.get(str(x["horse_id"]),x) for x in monthly]
    R.monthly_gate({"shared":reviews},{"shared":monthly})
    gaps=[{"horse":x["horse"],"horse_id":x["horse_id"],"status":x["status"],"expected":x.get("expected")} for x in reviews if R.gap(x) or x["status"]=="PENDING_SAME_DAY_RESULT"]
    mg=[{"horse_id":x["horse_id"],"horse":cards[str(x["horse_id"])]["horse"],"dates":[v["date"] for v in x["missing_starts"]],"conflicts":len(x["conflicts"]),"feature_gaps":len(x["richer_source_fields"])} for x in monthly if x["missing_starts"] or x["conflicts"] or x["richer_source_fields"]]
    gids={str(x["horse_id"]) for x in gaps+mg}
    with sqlite3.connect(db) as c:
        assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
        last,n=c.execute("select max(race_date),count(*) from historical_races").fetchone()
    T.dump(R.OUT/"shared-form-review.json",reviews);T.dump(R.OUT/"shared-monthly-source-audit.json",monthly)
    m["views"]["shared"].update(through=last,races=n,database_sha256=T.sha(db),reference_sha256=T.sha(ref));T.dump(R.DB/"manifest.json",m)
    coverage=round(100*(len(active)-len(gids))/len(active),2)
    report={**prior,"source_run":52167046661,"status":"EXACT_RULES_REFERENCE_RECONCILIATION","active_runners":len(active),"final_form_coverage":coverage,"historical_form_coverage":coverage,"coverage":coverage,"unique_gap_horses":len(gids),"remaining_gaps":len(gids),"status_counts":dict(C.Counter(x["status"] for x in reviews)),"historical_through":last,"historical_races":n,"score_ready":False}
    for name,v in (("summary.json",report),("gap-worklist.json",{"form":gaps,"monthly":mg}),("actions.json",actions)):
        T.dump(OUT/name,v)
    print("STAGE471_SUMMARY",json.dumps(report),flush=True)
    print("STAGE471_ACTIONS",json.dumps(actions),flush=True)
    print("STAGE471_REMAINING",json.dumps(gaps+mg),flush=True)
if __name__=="__main__":main()
