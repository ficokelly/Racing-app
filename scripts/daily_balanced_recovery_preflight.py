#!/usr/bin/env python3
"""Early worklist for the existing form-first recovery workflow, read only.

Run at declaration intake (routes only), repeat when a candidate DB and
form-review exist, before rebuilding trainer/jockey rates. The same shared
policy is repeated by the mandatory daily scoring preflight.
"""
from __future__ import annotations
import argparse,collections as C,json,pathlib as P
from scripts import daily_balanced_preflight as PF
from scripts.rhp_runner_eligibility import active_runner

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--target",required=True)
    a.add_argument("--cards",required=True)
    a.add_argument("--db")
    a.add_argument("--review")
    a.add_argument("--out",required=True)
    a.add_argument("--strict",action="store_true",help="Exit nonzero on any real hold")
    args=a.parse_args()
    if bool(args.db)!=bool(args.review):a.error("--db and --review must be supplied together")
    def read(p):return json.loads(P.Path(p).read_text(encoding="utf-8"))
    fields=C.defaultdict(list)
    for h in read(args.cards)["runners"]:
        if h.get("date")==args.target and active_runner(h):fields[str(h["race_id"])].append(h)
    assert fields,"No active target fields"
    meta,routes,route_holds=PF.audit_routes(fields,PF.registry())
    seen=C.defaultdict(list)
    for rid,rr in fields.items():
        h=rr[0];seen[(PF.course_key(h["course"]),h["race_time"])].append(rid)
    for key,ids in seen.items():
        if len(ids)>1:route_holds.append({"course_time":key,"race_ids":ids,"reason":"DUPLICATE_MEETING_TIME"})
    identity_holds=[];warnings=[];stats={};excluded=[]
    if args.db:
        review=read(args.review)
        _,stats,identity_holds,warnings,excluded=PF.audit_identities(P.Path(args.db),fields,review,args.target)
        # Exact source-match census, for external reconciliation of true conflicts.
        # It is documentary evidence; never alter a historical key here.
        if identity_holds:
            import stage116_verified_form_live as V
            focus={str(x["horse_id"]) for x in identity_holds}
            cards=[h for rr in fields.values() for h in rr if str(h["horse_id"]) in focus]
            by=V.historical_candidates_flexible(P.Path(args.db),cards,args.target)
            for x in identity_holds:
                card=next(h for h in cards if str(h["horse_id"])==x["horse_id"])
                matches=[]
                for h in by.get(V.canonical(card["horse"]),[]):
                    if V.A.eligible_pedigree_row(card,h) and V.S.valid_run(h):
                        matches.append({"date":h["date"],"course":h["course"],"race_id":h["race_id"],"horse_name":h["horse_name"],"source_id":h["source_id"],"sire":h["sire"],"dam":h["dam"],"D_key":V.A.historical_D_key(h),"C_key":V.A.historical_C_key(h)})
                x["exact_candidate_rows"]=matches
    out={"target":args.target,"declared_races":len(fields),"declared_horses":sum(map(len,fields.values())),"routed_races":len(meta),"routing_holds":route_holds,"identity_check":"PERFORMED" if args.db else "AWAITING_RECOVERY_DB","identity_holds":identity_holds,"identity_warnings":warnings,"identity_audit":stats,"excluded_scope_horses":len(excluded),"routes":[{**m,"model":routes[m["category"]]["model"],"routing_basis":routes[m["category"]]["routing_basis"]} for m in meta.values()],"ready_for_next_stage":not route_holds and not identity_holds and len(meta)==len(fields),"production_changed":False}
    p=P.Path(args.out);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(out,indent=2,default=str)+"\n")
    print("BALANCED_EARLY_RECOVERY_PREFLIGHT",json.dumps(out,default=str),flush=True)
    if args.strict and not out["ready_for_next_stage"]:raise SystemExit(2)

if __name__=="__main__":main()
