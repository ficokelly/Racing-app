"""Shared conservative Rules-vs-point-to-point scope policy.

A title mention is not a racing discipline. Ambiguous P2P-labelled fields
require review; do not silently count them as excluded or eligible.
"""
import re
POLICY_VERSION="rules-scope-v1"
RULES="RULES"; P2P="POINT_TO_POINT"; REVIEW="SCOPE_REVIEW"
def norm(x):return re.sub(r"[^a-z0-9]","",str(x or "").casefold())
def classify(race_type,title,region):
    k,t=norm(race_type),norm(title)
    if str(region or "").upper() not in ("GB","IRELAND"):return REVIEW
    if k in {"pointtopoint","p2p","pointtopointrace","pointtopointchase","pointtopointflat"}:return P2P
    if not t:return REVIEW
    mention="pointtopoint" in t or "p2p" in t
    if not mention:return RULES
    # Positive Rules evidence must agree with the source discipline.
    if k in {"nhflat","nationalhuntflat","nationalhuntflatrace","nhf","bumper","flat"} and any(x in t for x in ("inhflat","nationalhuntflat","pointtopointflatrace","pointtopointbumper")):return RULES
    if k in {"hurdle","hurdles"} and "hurdle" in t:return RULES
    if k in {"chase","steeplechase","hunterchase"} and ("hunterchase" in t or ("pointtopointrecruits" in t and "chase" in t)):return RULES
    if t in {"pointtopoint","pointtopointrace","p2p","p2prace"} and not k:return P2P
    return REVIEW

def selftest():
    cases=[
        ("NH Flat","Point-to-Point INH Flat Race","IRELAND",RULES),
        ("NH Flat","Millennium Surveys (C & G) Point-To-Point Flat Race","IRELAND",RULES),
        ("Flat","Point-to-Point Bumper","GB",RULES),
        ("Hurdle","Point-to-Point Recruits Handicap Hurdle","GB",RULES),
        ("Chase","Point-to-Point Hunter Chase","GB",RULES),
        ("Point-to-Point","Point-to-Point INH Flat Race","IRELAND",P2P),
        ("P2P","Open Maiden","GB",P2P),
        ("Chase","Point-to-Point Open Maiden","GB",REVIEW),
        ("","Point-to-Point INH Flat Race","IRELAND",REVIEW),
        ("","Point-to-Point","GB",P2P),
        ("NH Flat","Point-to-Point INH Flat Race","FRANCE",REVIEW),
        ("Flat","Ordinary Handicap","GB",RULES),
        ("Hurdle","","GB",REVIEW),
    ]
    for kind,title,region,want in cases:
        got=classify(kind,title,region)
        assert got==want,(kind,title,region,got,want)
    print("RULES_RACE_SCOPE_REGRESSION_OK",len(cases),POLICY_VERSION,flush=True)
if __name__=="__main__":selftest()
