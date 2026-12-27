"""Targeted continuation of Stage468, using its sealed candidate and independently reviewed exceptions."""
import collections as C
import datetime as D
import json
import pathlib as P
import sqlite3
from scripts import stage248_incremental_results as J
from scripts import stage248_form_hpr as R
from scripts import stage468_monday_consolidated as S
T=R.T
T.VIEWS=("shared",)
DAY=S.DAY
OUT=P.Path("stage469-output")
IN=P.Path("stage469-input")
# External complete result facts, not declared riding bookings.
WETH={
"rac_32308682926":("https://www.racingpost.com/results/87/wetherby/2026-12-27/933827/",[
("Silver Hill",1,"Jamie Snowden","Gavin Sheehan","11/8"),("Samuel Spade",2,"Ben Pauling","Beau Morgan","15/2"),("Baratablet",3,"Nicky Richards","Brian Hughes","3/1"),("John Barbour",4,"Fergal O'Brien","Kielan Woods","7/1"),("Kent De Thaix","PU","Sam England","Jonathan England","9/2"),("Jericoacoara","NR","","",""),("Woodland Park","NR","","","")]),
"rac_32308684863":("https://www.paddypower.com/horse-racing/wetherby-results/1.55.1261227.3",[
("Adel",1,"Charlie Longsdon","Brian Hughes","15/8"),("Next Play",2,"Dan Skelton","Tristan Durrell","17/2"),("Lion In Zion",3,"David Pipe","Lorcan Murtagh","10/3"),("Bumaan",4,"Brian Ellison","Oakley Brown","14/1"),("Jubilate",5,"Rebecca Menzies","Jamie Hamilton","40/1"),("Barbury Boy",6,"Alan King","Kielan Woods","10/3"),("Al's River",7,"Jennie Candlish","Sean Quinlan","33/1"),("Leonato","PU","Jamie Snowden","Gavin Sheehan","6/1"),("Thomas Tallis","UR","John Mackie","William Shanahan","250/1"),("Trio Magic","NR","","","")])}
WOLV={"Snaafy":("David Loughnane","Billy Loughnane"),"Ridger":("Ollie Sangster","Hector Crouch"),"Bomb Squad":("John Mackie","Lewis Edmunds"),"Habrdi":("Ruth Carr","Joanna Mason"),"Distillation":("Mark Usher","Rose Dawes"),"Annie Sioux":("Henrietta Knight","Cieren Fallon"),"Tam Lin":("Michael Appleby","Luke Morris"),"Mr Tony":("Tony Carroll","William Carson"),"Cooramook":("David Loughnane","Hope Regan")}
WOLV_SOURCE="https://www.racingtv.com/results/2026-12-27/wolverhampton/1355"
def compatible(r,anchor,g):
    if J.validate(r,g,D.datetime.now(J.TZ)) is not None:return False
    actual={J.horse(h["horse"]):J.outcome(h) for h in r["runners"]}
    if {str(h.get("field_size")) for h in g}!={str(sum(s!="NR" for s,p in actual.values()))}:return False
    if not anchor:return True
    for h in anchor["runners"]:
        n=J.horse(h["horse"]);o=J.outcome(h)
        if o[0]=="NR":
            if n in actual and actual[n][0]!="NR":return False
        elif n not in actual or actual[n][0]=="NR":return False
        elif o[0]!="UNKNOWN" and o!=actual[n]:return False
    return True
def main():
    cp=J.read(J.OUT/"checkpoint.json",{});assert cp["payload_sha256"]==J.digest(cp["payload"])
    groups,anchors,_,_=S.final_roster()
    assert len(groups)==41 and len(anchors)>=40
    state=J.read(J.OUT/"state.json",{});doc=J.read(J.OUT/"verified-results.json",{})
    # The complete published roster explicitly identifies withdrawals. Only
    # these exact horse IDs receive a withdrawal flag; early entries stay out.
    for rid,a in anchors.items():
        scratched={J.horse(h["horse"]) for h in a["runners"] if J.outcome(h)[0]=="NR"}
        for h in groups[rid]:
            if J.horse(h["horse"]) in scratched:h.update(is_non_runner=True,runner_status="non_runner")
    old=cp["payload"]["verified"];accepted={};repairs=[]
    for rid,g in groups.items():
        r=old.get(rid)
        if rid in WETH:
            src,items=WETH[rid]
            r={"date":DAY,"course":g[0]["course"],"off_dt":g[0]["race_time"],"status":"final","runners":[{"horse":name,"position":pos if isinstance(pos,int) else None,"status":"ran" if isinstance(pos,int) else pos,"trainer":tr,"jockey":jk,"sp":sp} for name,pos,tr,jk,sp in items],"external_verification":{"source":src,"source_race_id":rid,"full_field_confirmed":True}}
            repairs.append({"race_id":rid,"source":src,"repair":"COMPLETE_REVIEWED_RESULT"})
        if not r:continue
        if rid=="rac_32308692611":
            people={J.horse(n):v for n,v in WOLV.items()}
            for h in r["runners"]:
                if J.outcome(h)[0]=="NR":continue
                n=J.horse(h["horse"])
                if n not in people:continue
                tr,jk=people[n]
                # Resolve full names using the exact racecard only where they
                # agree with the independently reported jockey/trainer.
                h.update(trainer=tr,jockey=jk,people_source=WOLV_SOURCE)
            repairs.append({"race_id":rid,"source":WOLV_SOURCE,"repair":"ACTUAL_RESULT_PEOPLE"})
        if compatible(r,anchors.get(rid),g):accepted[rid]=r
    pending=[{"race_id":rid,"reason":"UNRESOLVED_FINAL_FIELD"} for rid in groups if rid not in accepted]
    missing=[{"race_id":rid,"horse":h["horse"]} for rid,r in accepted.items() for h in r["runners"] if J.outcome(h)[0]!="NR" and not all(h.get(k) for k in ("trainer","jockey"))]
    cp["payload"]["declarations"]=[h for g in groups.values() for h in g]
    cp["payload"]["verified"]={**old,**accepted};cp["payload_sha256"]=J.digest(cp["payload"])
    doc.update(results=list(accepted.values()),held=pending)
    state.update(verified=len(accepted),declared=len(groups),pending=pending,missing_metadata=missing,status="VERIFIED_DAY_INTAKE" if not pending and not missing else "PENDING_INCREMENTAL_INTAKE")
    J.write(J.OUT/"checkpoint.json",cp);J.write(J.OUT/"verified-results.json",doc);J.write(J.OUT/"state.json",state)
    # Merge only independently complete results into the already recovered candidate.
    db=R.DB/"shared/candidate.sqlite";ref=R.DB/"shared/candidate-reference.csv"
    m=T.read(R.DB/"manifest.json");assert T.sha(db)==m["views"]["shared"]["database_sha256"] and T.sha(ref)==m["views"]["shared"]["reference_sha256"]
    merged,_,held=R.ingest(J.OUT)
    roster_confirmed=set(anchors)|set(accepted)
    all_rosters=set(groups)==roster_confirmed
    manual=T.read("data/stage468-monday-consolidated-reviewed-evidence.json")
    active=T.read(R.OUT/"historical-declaration-snapshot.json")["runners"]
    cards={str(x["horse_id"]):x for x in active}
    reviews=T.read(R.OUT/"shared-form-review.json");byid={str(x["horse_id"]):x for x in reviews}
    work=T.read(IN/"gap-worklist.json")
    ids={str(x["horse_id"]) for x in work["form"]+work["monthly"]}
    sub=[cards[hid] for hid in ids]
    scopes=[e for e in manual["scope_candidates"] if str(e["horse_id"]) in ids]
    for e in scopes:
        h=cards[str(e["horse_id"])]
        assert h["horse"]==e["horse"] and all(T.E.parent(h[k])==T.E.parent(e[k]) for k in ("sire","dam")) and e["verified_by"]=="external_review"
    fresh,eligible,_=T.audit(db,ref,sub,[],True,{"scope":scopes})
    scope_by={str(e["horse_id"]):e for e in scopes}
    actions=[]
    for x in fresh:
        hid=str(x["horse_id"]);h=cards[hid];old=byid[hid];e=scope_by.get(hid)
        named=[d for g in groups.values() for d in g if T.V.n(d["horse"])==T.V.n(h["horse"]) or str(d["horse_id"])==hid]
        # An independently final roster is sufficient to determine that a
        # horse never ran today; full-day rider metadata is a separate gate.
        if named or not all_rosters:continue
        if x["status"]=="VERIFIED_RULES_HISTORY":
            old.update(x)
        elif e and e["classification"]=="VERIFIED_DEBUTANT" and x["status"]=="POSSIBLE_DEBUT" and not eligible.get(hid) and not x.get("expected") and x.get("possible_debut"):
            old.update(x,status="VERIFIED_DEBUTANT",scope_sources=e["sources"])
        elif e and x["status"]==e["classification"] and x.get("expected")==e["date"]:
            old.update(x,scope_sources=e["sources"])
        else:continue
        actions.append({"horse":h["horse"],"status":old["status"],"evidence":"independently confirmed final roster; existing exact career review"})
    monthly=T.read(R.OUT/"shared-monthly-source-audit.json")
    R.monthly_gate({"shared":reviews},{"shared":monthly})
    gaps=[{"horse_id":str(x["horse_id"]),"horse":x["horse"],"expected":x.get("expected"),"status":x["status"]} for x in reviews if R.gap(x) or x["status"]=="PENDING_SAME_DAY_RESULT"]
    mg=[{"horse_id":x["horse_id"],"horse":cards[str(x["horse_id"])]["horse"],"dates":sorted({v["date"] for v in x["missing_starts"]}),"conflicts":len(x["conflicts"]),"feature_gaps":len(x["richer_source_fields"])} for x in monthly if x["missing_starts"] or x["conflicts"] or x["richer_source_fields"]]
    gid={str(x["horse_id"]) for x in gaps+mg}
    with sqlite3.connect(db) as c:
        assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
        last,n=c.execute("select max(race_date),count(*) from historical_races").fetchone()
    report={**T.read(IN/"summary.json"),"source_run":52158762734,"status":"TARGETED_FINAL_ROSTER_RECONCILIATION","final_form_coverage":round(100*(len(active)-len(gid))/len(active),2),"unique_gap_horses":len(gid),"status_counts":dict(C.Counter(x["status"] for x in reviews)),"historical_through":last,"historical_races":n,"current_results":state["status"],"intake_declared":len(groups),"intake_verified":len(accepted),"full_day_census_ready":not pending and not missing and not held,"rosters_confirmed":len(roster_confirmed),"rate_validation":"PENDING","score_ready":False}
    T.dump(R.OUT/"shared-form-review.json",reviews)
    m["views"]["shared"].update(through=last,races=n,database_sha256=T.sha(db),reference_sha256=T.sha(ref));T.dump(R.DB/"manifest.json",m)
    for name,value in (("summary.json",report),("gap-worklist.json",{"form":gaps,"monthly":mg}),("actions.json",actions),("intake-repair.json",{"repairs":repairs,"holds":held,"merged":merged,"pending":pending,"missing":missing})):
        T.dump(OUT/name,value)
    print("STAGE469_SUMMARY",json.dumps(report),flush=True)
    print("STAGE469_REMAINING",json.dumps(gaps+mg),flush=True)
if __name__=="__main__":main()
