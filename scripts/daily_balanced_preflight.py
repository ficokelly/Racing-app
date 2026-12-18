"""Shared pre-off Balanced routing, scoring identity gate, and release comparison.
Registry is frozen pre-target evidence; preserve existing approved routes, and use
labelled broad fallbacks only for a recognised in-scope Rules discipline.
"""
from __future__ import annotations

import collections as C
import json
import math
import pathlib as P
import re
import unicodedata
from scripts import horse_identity_policy as I

ROOT=P.Path(__file__).resolve().parents[1]
REGISTRY=ROOT/"data/december-balanced-route-registry.json"
CODES={"AW","CHASE","HURDLE","NH_FLAT"}
IRISH_COURSES=set("ballinrobe|bellewstown|clonmel|cork|curragh|the curragh|down royal|downpatrick|dundalk|fairyhouse|galway|gowran park|kilbeggan|killarney|leopardstown|limerick|listowel|naas|navan|punchestown|roscommon|sligo|thurles|tipperary|tramore|wexford".split("|"))
APPROVED_MODELS={"LEGACY_A_NATIVE_HISTORICAL","LEGACY_C_V2_NATIVE_HISTORICAL","STAGE148_B2_NATIVE_A_FEATURE_REPLAY","STAGE99_E_BALANCED_NH_REPLAY","ABC:STAGE30_C-021-gap14","D2:D2_ENHANCED_DISCIPLINE","D2_ENHANCED_BOTH_DISCIPLINE","D2_ENHANCED_RANK2_SUBTYPE","D2_STAGE52_TRENDS_BOTH_DISCIPLINE","STAGE35:STAGE35_FROZEN_HIERARCHICAL"}
VERIFIED_STATUSES={"VERIFIED_RULES_HISTORY","VERIFIED_DEBUTANT","POINT_TO_POINT_EXCLUDED","FRENCH_FORM_EXCLUDED"}
EXCLUDED_STATUSES={"POINT_TO_POINT_EXCLUDED","FRENCH_FORM_EXCLUDED"}
COURSE_ALIASES={"catterickbr":"catterick","catterickbridge":"catterick","sandownpark":"sandown","epsomdowns":"epsom","thecurragh":"curragh"}

def registry(path=REGISTRY):
    with open(path,encoding="utf-8") as f:r=json.load(f)
    assert r["version"]=="december-balanced-routes-v2"
    assert set(r["fallbacks"])==CODES
    for route in [*r["routes"].values(),*r["fallbacks"].values()]:
        assert route["model"] in APPROVED_MODELS,route
        assert route["n"]>=30 and 0<=route["wins"]<=route["n"],route
        assert abs(100*route["wins"]/route["n"]-route["sr_pct"])<1e-6,route
        assert math.isfinite(route["roi_pct"]) and route["routing_basis"],route
    return r

def region_for(track):
    return "IRELAND" if str(track).strip().lower() in IRISH_COURSES else "GB"

def category_for(code, experience, card):
    """Add explicit title/age evidence without changing established handicap,
    novice, maiden, nursery etc categories or historic model feature taxonomy."""
    if code not in CODES:raise ValueError("Unsupported discipline: "+str(code))
    title=str(card.get("race_name") or card.get("name") or "")
    age=str(card.get("age_band") or card.get("age_restriction") or "")
    junior=bool(re.search(r"\b(?:3\s*[- ]?y(?:o|ear[- ]?old)s?|three[- ]year[- ]olds?)\b",age,re.I))
    # A Junior NH hurdle is an explicitly juvenile race, not a jumps flat race.
    if code=="HURDLE" and re.search(r"\bjunior\b.*\bhurdle\b",title,re.I):
        junior=True
    if code=="HURDLE" and experience=="MAIDEN" and junior:
        experience="JUVENILE_MAIDEN_HURDLE"
    elif code=="HURDLE" and experience=="UNKNOWN" and junior:
        experience="JUVENILE_HURDLE"
    elif experience=="UNKNOWN":
        if re.search(r"\blisted(?:\s+race|\s+stakes)?\b",title,re.I):
            experience="LISTED"
        elif re.search(r"\b(?:grade|group)\s*[123]\b",title,re.I):
            experience="GRADED_OR_GROUP"
    return code+"_"+experience

def route_for(category, code, r):
    assert code in CODES and category.startswith(code+"_"),(code,category)
    if category in r["routes"]:
        return dict(r["routes"][category])
    # Explicitly record the evidence level for previously unseen valid Rules types.
    return {**r["fallbacks"][code],"unseen_category":category,
            "routing_basis":r["fallbacks"][code]["routing_basis"]+"_UNSEEN_SUBTYPE"}

def parse_card(card):
    import stage30_gap_aware_abcd as D
    import stage38_model_dz_live as L
    import stage136_race_type_strength as T
    import race_strength_lookup as R
    from scripts.rules_race_scope import classify,RULES
    course=card.get("course");track=D.track(course)
    region=region_for(track)
    # Scope is checked BEFORE a fallback route can be assigned.
    if track not in D.TRACKS:raise ValueError("UNSUPPORTED_OR_FOREIGN_COURSE")
    rt=card.get("race_type") or card.get("type");title=card.get("race_name")
    if classify(rt,title,region)!=RULES:raise ValueError("UNSUPPORTED_OR_UNRESOLVED_RULES_SCOPE")
    surface=card.get("surface") or ""
    if "(AW)" in str(course) or D.style(L.live_row(card,card["date"],card["race_id"]))=="aw":surface="AW"
    code=R.discipline(rt,title,surface)
    # Irish Rules flat races on turf at jumps meetings are NH Flat bumpers.
    if region=="IRELAND" and str(surface).upper()!="AW" and re.search(r"\bflat race\b",title or "",re.I) and not re.search(r"hurdle|chase",title or "",re.I):
        if str(rt or "").lower() in ("flat","nh flat","national hunt flat","nhf","bumper"):
            code="NH_FLAT"
    if code not in CODES:raise ValueError("UNSUPPORTED_DISCIPLINE")
    exp=T.parse_experience({"race_type":rt,"race_name":title,"surface":surface,"jurisdiction":region})["race_experience_type"]
    if code=="NH_FLAT" and not exp.startswith("BUMPER_"):exp="BUMPER_OPEN"
    return code,region,category_for(code,exp,card)

def audit_routes(fields,r):
    meta={};holds=[];routes={}
    for rid,rr in fields.items():
        h=rr[0]
        try:
            code,region,cat=parse_card(h)
            if len(rr)<2 or len({str(x.get("horse_id") or "") for x in rr})!=len(rr) or not all(x.get("horse") and x.get("horse_id") for x in rr):
                raise ValueError("INCOMPLETE_OR_DUPLICATE_FIELD")
            route=route_for(cat,code,r)
            assert route["model"] in APPROVED_MODELS
        except (ValueError,KeyError) as e:
            holds.append({"race_id":rid,"course":h.get("course"),"time":h.get("race_time"),"reason":str(e)})
            continue
        meta[rid]={"race_id":rid,"date":h["date"],"course":h["course"],"race_time":h["race_time"],"race_name":h["race_name"],"category":cat,"field_size":len(rr),"region":region,"code":code}
        routes[cat]=route
    return meta,routes,holds

def audit_identities(db,fields,review,day):
    """Use exactly the scorer's resolver, before expensive model-state builds.
    An archive key conflict is a worklist item; never guess or suppress it."""
    import stage116_verified_form_live as V
    V.S.VALID_OUTCOME=set(V.S.VALID_OUTCOME)|{"dq"}
    proofs={str(x["horse_id"]):x for x in review}
    aliases,stats=V.resolve_verified(db,[h for rr in fields.values() for h in rr],day)
    holds=[];excluded=[];warnings=[]
    for rid,rr in fields.items():
        for h in rr:
            hid=str(h["horse_id"]);p=proofs.get(hid,{})
            status=p.get("status")
            k=(V.canonical(h["horse"]),hid)
            if status not in VERIFIED_STATUSES:
                reason="FORM_REVIEW_NOT_VERIFIED"
            elif status in EXCLUDED_STATUSES:
                excluded.append({"race_id":rid,"horse_id":hid,"status":status})
                if k in aliases:warnings.append({"race_id":rid,"horse_id":hid,"horse":h["horse"],"reason":"REVIEW_SCOPE_ALIAS_PRESENT"})
                continue
            elif status=="VERIFIED_RULES_HISTORY" and k not in aliases:
                reason="RECOVERY_SCORER_IDENTITY_MISMATCH"
            elif k not in aliases and re.search(r"[0-9PFRU]",str(h.get("form") or "").upper()):
                reason="CLAIMED_PRIOR_FORM_WITHOUT_VERIFIED_ARCHIVE_IDENTITY"
            else:continue
            holds.append({"race_id":rid,"horse_id":hid,"horse":h["horse"],"course":h.get("course"),"time":h.get("race_time"),"review_status":status,"reason":reason})
    return aliases,stats,holds,warnings,excluded


def identity_repair_plan(db,card,day):
    """Plan a formatting-only repair on the disposable scorer view, never on
    canonical recovery. Every affected archived row must prove the same horse;
    a real country, pedigree, source-ID or duplicate-race conflict stays held."""
    import sqlite3
    import stage116_verified_form_live as V
    from stage30_gap_aware_abcd import normal
    rows=V.historical_candidates_flexible(db,[card],day).get(V.canonical(card["horse"]),[])
    matching=[h for h in rows if V.A.eligible_pedigree_row(card,h) and V.S.valid_run(h)]
    detail={"horse":card["horse"],"horse_id":str(card["horse_id"]),"candidate_rows":len(rows),
            "verified_rows":len(matching),"archive_keys":[list(k) for k in sorted({(h["horse_name_norm"],h["horse_name"],h["country"]) for h in matching})]}
    def reject(reason):
        return None,{**detail,"decision":reason}
    if not matching:return reject("NO_SCORER_VERIFIED_HISTORY")
    names=sorted({h["horse_name_norm"] for h in matching})
    query=("SELECT u.horse_name_norm,u.horse_name,u.horse_country,u.horse_source_id,"
           "u.sire,u.dam,u.race_id FROM historical_runs u JOIN historical_races r ON r.id=u.race_id "
           "WHERE u.horse_name_norm IN ("+",".join("?" for _ in names)+") AND r.race_date<?")
    with sqlite3.connect(P.Path(db).resolve().as_uri()+"?mode=ro",uri=True) as cx:
        affected=cx.execute(query,[*names,day]).fetchall()
    # Check every row on the keys, not just rows the old resolver accepted.
    # This prevents merging a same-name but different horse.
    if not affected:return reject("NO_AFFECTED_ROWS")
    if len({r[6] for r in affected})!=len(affected):return reject("DUPLICATE_ARCHIVED_RACE")
    countries=set()
    for n,h,c,sid,sire,dam,rid in affected:
        if V.canonical(h)!=V.canonical(card["horse"]) or not I.exact(card,{"horse":h,"horse_id":sid,"sire":sire,"dam":dam}):
            return reject("UNPROVEN_OR_CONFLICTING_ARCHIVE_ROW")
        suffix=I.split(h)[1]
        if suffix:countries.add(suffix)
        if str(c or "").strip():countries.add(str(c).strip().upper())
    for c in (I.split(card["horse"])[1],card.get("horse_country")):
        if str(c or "").strip():countries.add(str(c).strip().upper())
    countries={"ITY" if c=="IT" else "SUI" if c=="SWI" else c for c in countries}
    if len(countries)>1:return reject("CONFLICTING_EXPLICIT_COUNTRIES")
    # Keep a real, existing archive name representation. Only equivalent name
    # keys and missing/format-variant country keys are harmonised.
    freq=C.Counter((h["horse_name_norm"],h["horse_name"],h["country"]) for h in matching)
    chosen=min(freq,key=lambda k:(-freq[k],not bool(k[2]),k))
    country=next(iter(countries),chosen[2])
    if not country:country=chosen[2]
    target=(chosen[0],chosen[1],country)
    # Assert chosen lookup key remains visible through the original resolver.
    from stage30_gap_aware_abcd import normal
    name=card["horse"]
    if chosen[0] not in {V.canonical(name),normal(name),normal(name).upper()}:
        return reject("TARGET_KEY_NOT_VISIBLE_TO_SCORER")
    if len({(normal(h["horse_name_norm"]),normal(h["country"])) for h in matching})<=1 and len({(normal(h["horse_name"]),normal(h["country"])) for h in matching})<=1:
        return reject("NOT_A_MULTIPLE_KEY_FORMAT_VARIANT")
    plan={"names":names,"target":list(target),"affected_rows":len(affected),"horse":card["horse"],"horse_id":str(card["horse_id"])}
    return plan,{**detail,"decision":"EXACT_IDENTITY_KEY_HARMONISATION","affected_rows":len(affected),"target_key":list(target)}

def prepare_scoring_identity_view(db,fields,review,day,view):
    """Resolve verified cosmetic key variants before loading any scoring model.
    Both preflight and scoring still use the same original resolver. Never
    alter the authenticated recovery file, model weights, results or SPs."""
    import shutil,sqlite3
    db=P.Path(db);view=P.Path(view)
    audit=audit_identities(db,fields,review,day)
    aliases,stats,holds,warnings,excluded=audit
    if not holds:return db,audit,[]
    cards={str(h["horse_id"]):h for rr in fields.values() for h in rr}
    plans=[];details=[];seen=set()
    for h in holds:
        if h["reason"]!="RECOVERY_SCORER_IDENTITY_MISMATCH":continue
        plan,detail=identity_repair_plan(db,cards[h["horse_id"]],day)
        details.append(detail)
        if plan:
            if set(plan["names"])&seen:
                detail["decision"]="OVERLAPPING_ARCHIVE_KEYS"
                continue
            seen.update(plan["names"]);plans.append(plan)
    print("DAILY_BALANCED_IDENTITY_RECONCILIATION",json.dumps(details,default=str),flush=True)
    if not plans:return db,audit,details
    assert view!=db and not view.exists()
    shutil.copy2(db,view)
    with sqlite3.connect(view) as cx:
        cx.execute("BEGIN")
        for plan in plans:
            names=plan["names"]
            cur=cx.execute("UPDATE historical_runs SET horse_name_norm=?,horse_name=?,horse_country=? "
                           "WHERE horse_name_norm IN ("+",".join("?" for _ in names)+") "
                           "AND race_id IN (SELECT id FROM historical_races WHERE race_date<?)",[*plan["target"],*names,day])
            assert cur.rowcount==plan["affected_rows"],(plan["horse"],cur.rowcount,plan["affected_rows"])
        cx.commit()
    audit=audit_identities(view,fields,review,day)
    # Post-repair gate is mandatory; an unresolved hold still fails preflight.
    return view,audit,details


def course_key(v):
    s=re.sub(r"\s*\(AW\)\s*$","",str(v or ""),flags=re.I)
    key=re.sub("[^a-z0-9]","",s.lower())
    return COURSE_ALIASES.get(key,key)

def identity_equivalent(key,a,b):
    if str(a or "").strip()==str(b or "").strip():return True
    if key in {"horse","sire","dam"}:
        # Keep literal names intact before treating a bare trailing code as a
        # country. E.g. DEN in "Potters Den" is a name, not a Danish suffix.
        def literal(v):
            return re.sub("[^A-Z0-9]","",unicodedata.normalize("NFKD",str(v or "")).encode("ascii","ignore").decode().upper())
        def explicit(v):
            m=re.search(r"\([A-Za-z]{2,3}\)\s*$",str(v or ""))
            _,country=I.split(v) if m else ("","")
            return (literal(str(v)[:m.start()]),country) if m and country else (literal(v),"")
        na,ca=explicit(a);nb,cb=explicit(b)
        if na and na==nb:return not ca or not cb or ca==cb
        if ca and cb:return False
        if ca:
            n,c=I.split(b)
            return bool(n==na and c==ca)
        if cb:
            n,c=I.split(a)
            return bool(n==nb and c==cb)
        # Bare tags can occur in API spellings; only common unambiguous UK/IE
        # racing-country tags are stripped without an explicit counterpart.
        common={"IRE","GB","FR","USA","GER","AUS","NZ"}
        xa,ya=I.split(a);xb,yb=I.split(b)
        return bool((ya in common and xa==nb) or (yb in common and xb==na))
    if key=="course":return bool(course_key(a) and course_key(a)==course_key(b))
    # Never normalise changes to race time, distance, surface, or discipline.
    return False

def identity_changes(diff):
    identity={"horse","sire","dam","course","race_time","type","surface","distance_f"}
    return {k:x for k,x in diff.items() if k in identity and not identity_equivalent(k,x.get("scored"),x.get("current"))}

def selftest():
    r=registry()
    cases=[
      ("AW","NURSERY_HANDICAP","Nursery Handicap Stakes","","AW_NURSERY_HANDICAP"),
      ("AW","RESTRICTED_MAIDEN","EBF Restricted Maiden Stakes","","AW_RESTRICTED_MAIDEN"),
      ("HURDLE","ACADEMY_HURDLE","Irish Stallion Farms EBF Academy Hurdle","","HURDLE_ACADEMY_HURDLE"),
      ("HURDLE","AUCTION_MAIDEN","Auction & Median Maiden Hurdle","","HURDLE_AUCTION_MAIDEN"),
      ("HURDLE","UNKNOWN","Racing TV EBF Junior 'National Hunt' Hurdle Race (GBB Race)","","HURDLE_JUVENILE_HURDLE"),
      ("AW","UNKNOWN","Unibet Wild Flower Stakes (Listed Race)","","AW_LISTED"),
      ("AW","UNKNOWN","BAR 1 Casino Slots Games & Live Casino Race","","AW_UNKNOWN"),
      ("HURDLE","UNKNOWN","Doncaster Mansion House Mares' Hurdle Race (Listed Race)","","HURDLE_LISTED"),
      ("AW","OPEN_RATED","MCM Surfacing Rated Race","","AW_OPEN_RATED"),
      ("HURDLE","MAIDEN","Mares' Maiden Hurdle","3yo","HURDLE_JUVENILE_MAIDEN_HURDLE"),
      ("CHASE","RATED_NOVICE","Rated Novice Chase","","CHASE_RATED_NOVICE"),
    ]
    for code,exp,title,age,want in cases:
        got=category_for(code,exp,dict(race_name=title,age_band=age))
        assert got==want,(got,want)
        assert route_for(got,code,r)["model"] in APPROVED_MODELS
    assert route_for("AW_OPEN_RATED","AW",r)["exact_type_backtest"]["n"]==3
    assert route_for("CHASE_GRADED_OR_GROUP","CHASE",r)["unseen_category"]=="CHASE_GRADED_OR_GROUP"
    assert route_for("HURDLE_OPEN_HANDICAP","HURDLE",r)["model"]=="STAGE35:STAGE35_FROZEN_HIERARCHICAL"
    assert route_for("CHASE_OPEN_HANDICAP","CHASE",r)["model"]=="STAGE99_E_BALANCED_NH_REPLAY"
    assert route_for("AW_RESTRICTED_MAIDEN","AW",r)["model"]==route_for("AW_MAIDEN","AW",r)["model"]
    assert identity_equivalent("sire","Blue Bresil (FR)","Blue Bresil")
    assert identity_equivalent("dam","Potters Den (IRE)","Potters Den")
    assert identity_equivalent("course","Catterick Br","Catterick")
    assert not identity_equivalent("sire","Blue Bresil (FR)","Blue Bresil (GB)")
    assert not identity_equivalent("dam","Potters Den","Different Dam")
    assert not identity_equivalent("dam","Potters Den","Potters")
    assert identity_equivalent("sire","Sergei Prokofiev CAN","Sergei Prokofiev (CAN)")
    assert not identity_equivalent("sire","Blue Bresil FR","Blue Bresil (GB)")
    assert not identity_equivalent("race_time","12:21","12:22")
    assert not identity_equivalent("surface","AW","Turf")
    assert region_for("naas")=="IRELAND" and region_for("ascot")=="GB"
    print("BALANCED_PREFLIGHT_REGRESSION_OK",json.dumps({"registered_routes":len(r["routes"]),"historical_mapping_cases":len(cases),"identity_format_cases":10,"fallback_disciplines":sorted(CODES)}),flush=True)

if __name__=="__main__":selftest()
