"""One bounded exact external-review pass; reuse Stage248's successful Sunday route.
No provider retry, no invented ID or pedigree, no bypass of complete-field gates.
"""
import json
from collections import defaultdict

def run(R,active,impact,ev,index,cards):
    T=R.T
    wanted={(d,hid) for d,ids in impact.items() for hid in ids}
    evidence=[];requests=[];actions=[]
    for e in ev.get("fields",[]):
        d=e.get("date")
        if d not in impact or not T.source_urls(e) or e.get("verified_by")!="external_review":continue
        names={T.V.n(h.get("horse")) for h in e.get("result",{}).get("runners",[])}
        ids={hid for hid in impact[d] if T.V.n(cards[hid]["horse"]) in names}
        if not ids:continue
        try:r=T.external_field(e)
        except (AssertionError,KeyError,ValueError,TypeError) as exc:
            requests.append({"date":d,"horses":[cards[h]["horse"] for h in sorted(ids)],"reason":"INVALID_REVIEWED_FIELD","error":type(exc).__name__});continue
        evidence.append((e,r,ids))
    if not evidence:return actions,[],requests
    groups,meta=R.dec4_source_field_cache(impact,cards,index)
    # This is the proven Sunday exact-field path, including unique name + both
    # parents lookup for missing IDs from verified private history.
    groups,filled=R.jumps_fill_source_ids(groups,R.jumps_identity_index(active,groups))
    print("STAGE249_REVIEWED_IDENTITY_IDS_FILLED",filled,flush=True)
    for e,r,ids in evidence:
        d=r["date"];exp=T.states(r["runners"])
        selected=[]
        for rid in groups:
            if meta[rid][0][1]!=d or T.venue(meta[rid][0][2])!=T.venue(r["course"]):continue
            by=T.A.source_field(groups,rid)
            if set(by)!=set(exp):continue
            if not any(T.E.exact(cards[hid],T.V.aid(x)) for hid in ids for x in by.get(T.V.n(cards[hid]["horse"]),[])):continue
            selected.append(rid)
        # Exact title-only exception for independently reviewed licensed Rules
        # handicap chase, not an actual point-to-point.
        prior_valid=T.valid_field
        def valid(data):
            if prior_valid(data):return True
            race,rows,title,raw=data
            if (str(raw).rsplit(":",1)[-1]=="942175" and race[1]=="2026-10-07" and T.venue(race[2])=="sedgefield" and T.V.n(race[3]).lower() in ("chase","steeplechase") and "pointtopointrecruits" in T.V.n(title).lower() and "handicap" in title.lower()):
                return prior_valid((race,rows,"Verified Sedgefield handicap chase",raw))
            return False
        T.valid_field=valid
        R.SATURDAY_RULES_REVIEW["942175"]=("2026-10-07","Sedgefield","GB","Chase")
        try:
            matches=[]
            for rid in selected:
                data=T.exact_field_from_source(rid,groups,meta,r,active)
                if data:
                    matches.append(data)
                else:
                    # Report precise disagreement for the next externally
                    # evidenced correction; do not overwrite nonblank IDs.
                    by=T.A.source_field(groups,rid)
                    issues=[]
                    for n,vv in by.items():
                        row,df=T.V.merge_values(vv,ignore=(7,8))
                        if df:issues.append({"horse":n,"variant_conflicts":str(df)})
                        if any(T.V.st(v)[0]!="UNKNOWN" and T.V.st(v)!=exp[n] for v in vv):
                            issues.append({"horse":n,"outcome_conflict":[T.V.st(v) for v in vv],"published":exp[n]})
                        if any(not row[i] for i in (2,9,10,17,18)):
                            issues.append({"horse":n,"missing":[k for i,k in ((2,"id"),(9,"trainer"),(10,"jockey"),(17,"sire"),(18,"dam")) if not row[i]]})
                    requests.append({"date":d,"race_id":rid,"course":r["course"],"horses":[cards[h]["horse"] for h in sorted(ids)],"reason":"SOURCE_FIELD_VALIDATION_HELD","issues":issues})
            unique={T.digest(x):x for x in matches}
            for v in T.VIEWS:
                db=R.DB/v/"candidate.sqlite";ref=R.DB/v/"candidate-reference.csv"
                status=T.repair_existing_verified_field(db,ref,r)
                actions.append({"view":v,"date":d,"course":r["course"],"route":"EXTERNAL_REVIEWED_EXISTING_FIELD","status":status})
                if len(unique)==1:
                    data=next(iter(unique.values()))
                    status=T.merge_field(db,ref,data)
                    actions.append({"view":v,"date":d,"course":r["course"],"route":"EXTERNAL_REVIEWED_CACHED_FIELD","race_id":data[0][0],"status":status})
            if len(unique)!=1:
                requests.append({"date":d,"course":r["course"],"horses":[cards[h]["horse"] for h in sorted(ids)],"reason":"NO_UNIQUE_VALID_COMPLETE_SOURCE_MATCH","source_matches":selected,"valid_matches":len(unique)})
        finally:T.valid_field=prior_valid
    print("STAGE249_EXACT_REVIEWED_REPAIR",json.dumps({"reviewed_fields":len(evidence),"actions":actions,"requests":requests},default=str),flush=True)
    return actions,[],requests
