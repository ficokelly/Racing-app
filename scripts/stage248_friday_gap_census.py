#!/usr/bin/env python3
"""Read-only Friday gap census from last verified sealed checkpoint; no scoring or history mutation."""
from scripts import stage248_form_hpr as R
import json, sqlite3, collections
T=R.T
def census(m,ev,active,ov):
    index=T.read(R.DB/"stage248-monthly-source-index.json",{})
    assert index.get("version")==135 and index.get("cutoff")==R.PREV
    rr=R.reviews(active,ov,ev)
    mm=R.monthly_compare(active,index)
    tasks=R.monthly_tasks(rr,mm)
    gate=R.monthly_gate(rr,mm)
    cards={str(x["horse_id"]):x for x in active}
    outstanding={}
    counts={}
    for v in T.VIEWS:
        refs=T.refmap(R.DB/v/"candidate-reference.csv")
        rows=[x for x in tasks[v] if R.gap(x)]
        grouped={}
        for x in rows:
            hid=str(x["horse_id"]); day=x.get("expected"); k=(hid,day)
            grouped[k]={"horse_id":hid,"horse":cards[hid]["horse"],"date":day,"status":x["status"],"course_today":cards[hid].get("course"),"time_today":cards[hid].get("race_time")}
        monthly_by={str(x["horse_id"]):x for x in mm[v]}
        with sqlite3.connect((R.DB/v/"candidate.sqlite").resolve().as_uri()+"?mode=ro",uri=True) as c:
            for (hid,day),x in grouped.items():
                mx=monthly_by[hid]
                x["monthly_missing"]=[z for z in mx["missing_starts"] if z["date"]==day]
                x["monthly_conflicts"]=mx["conflicts"]
                existing=[]
                if day:
                    for rid, in c.execute("select distinct u.race_id from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and (u.horse_source_id=? or u.horse_name_norm=?)",(day,hid,T.I.normname(cards[hid]["horse"]))):
                        full=T.get_full(c,rid)
                        if not full: continue
                        race,runs=full; matches=[u for u in runs if T.E.exact(cards[hid],T.V.aid(u)) and not T.V.conflict(cards[hid],T.V.aid(u))]
                        ref=refs.get(rid)
                        existing.append({"race_id":rid,"course":race[2],"type":race[3],"starters":sum(T.V.st(u)[0]!="NR" for u in runs),"exact_identity":len(matches)==1,"eligible_reference":T.eligible_ref(ref),"reference":ref,"outcome":T.V.st(matches[0]) if len(matches)==1 else None})
                x["existing_fields"]=existing
                print("FRIDAY_GAP",json.dumps({"view":v,**x},default=str),flush=True)
        outstanding[v]=list(grouped.values())
        counts[v]={"active":len(active),"gap_horses":sum(R.gap(x) for x in gate[v]),"gap_pairs":len(grouped),"monthly_conflict_horses":sum(bool(x["conflicts"]) for x in mm[v]),"unresolved_source_horses":sum(bool(x.get("unresolved_identity_or_scope_rows")) for x in mm[v])}
        T.dump(R.OUT/(v+"-monthly-source-audit.json"),mm[v])
        T.dump(R.OUT/(v+"-form-review.json"),gate[v])
    summary={"target":R.TARGET,"source_run":47297716955,"counts":counts,"unique_gap_horses":len({x["horse_id"] for rows in outstanding.values() for x in rows}),"unique_gap_pairs":len({(x["horse_id"],x["date"]) for rows in outstanding.values() for x in rows}),"overlap":ov,"score_ready":False,"read_only":True}
    T.dump(R.OUT/"gap-worklist.json",outstanding);T.dump(R.OUT/"summary.json",summary)
    print("FRIDAY_CENSUS",json.dumps(summary,default=str),flush=True)
if __name__=="__main__":
    R.tomorrow_targeted_batch=census
    R.main()
