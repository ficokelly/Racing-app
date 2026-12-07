"""Shared finite worklist logic for Stage249: derive dispatch scope from real gaps.

The monthly gate mutates status labels for reporting; those labels must never
be used to infer missing historical dates from a horse's latest known start.
"""
from collections import defaultdict


def impact_dates(reviews, monthly, cutoff, is_gap):
    impact=defaultdict(set)
    for rows in reviews.values():
        for r in rows:
            d=r.get("expected")
            if is_gap(r) and d and d<cutoff:
                impact[d].add(str(r["horse_id"]))
    for rows in monthly.values():
        for r in rows:
            for x in r.get("missing_starts",[]):
                d=x.get("date")
                if d and d<cutoff:
                    impact[d].add(str(r["horse_id"]))
    return dict(impact)


def eligible_dates(impact, attempts, reviewed, evidence_attempted):
    untouched={d for d in impact if not attempts.get(d,0)}
    fresh={d for d in impact if d in reviewed and attempts.get(d,0)>0
           and evidence_attempted.get(d)!=reviewed[d]}
    return untouched,fresh


def decision(remaining, actions):
    if not remaining:
        return "FORM_CENSUS_CLEAR"
    if actions.get("queue_schema")!="stage249-finite-v2":
        return "QUEUE_MIGRATION_REQUIRED"
    if actions.get("remaining_eligible_dates"):
        return "CONTINUE_BOUNDED_REPAIR"
    return "EXTERNAL_EVIDENCE_OR_DEBUT_REVIEW_REQUIRED"


def selftest():
    cutoff="2026-12-06"
    old="2026-10-15";latest="2026-11-18";other="2026-11-02"
    gap=lambda r:r["status"]=="MISSING_FORM"
    raw={"shared":[{"horse_id":"a","expected":latest,"status":"VERIFIED_RULES_HISTORY"}]}
    monthly={"shared":[{"horse_id":"a","missing_starts":[{"date":old}]}]}
    i=impact_dates(raw,monthly,cutoff,gap)
    assert i=={old:{"a"}} and latest not in i
    u,f=eligible_dates(i,{old:1},{},{})
    assert not u and not f
    assert decision(18,{"queue_schema":"stage249-finite-v2","dates":[],"remaining_eligible_dates":[]})=="EXTERNAL_EVIDENCE_OR_DEBUT_REVIEW_REQUIRED"
    u,f=eligible_dates({**i,other:{"b"}},{old:1},{},{})
    assert u=={other} and not f
    assert decision(18,{"queue_schema":"stage249-finite-v2","dates":[old],"remaining_eligible_dates":[other]})=="CONTINUE_BOUNDED_REPAIR"
    u,f=eligible_dates(i,{old:1},{old:"new"},{old:"old"})
    assert not u and f=={old}
    u,f=eligible_dates(i,{old:2},{old:"new"},{old:"new"})
    assert not u and not f
    assert decision(18,{"dates":[],"remaining_eligible_dates":[latest]})=="QUEUE_MIGRATION_REQUIRED"
    assert decision(0,{"queue_schema":"stage249-finite-v2"})=="FORM_CENSUS_CLEAR"
    print("Stage249 finite queue regression tests passed")


if __name__=="__main__":
    selftest()
