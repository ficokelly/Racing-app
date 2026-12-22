"""One-off Tuesday 22 December evidence binding and conservative canonical repair."""
import sqlite3
from urllib.parse import urlparse
from scripts import horse_identity_policy as Identity

def names(T, x):
    return Identity.key(x)

def bind(T, cards, work, e, *, repair=False):
    candidates=[(hid,h) for hid,h in cards.items() if not Identity.conflict_value(h["horse"],e["horse"]) and Identity.key(h["horse"])==Identity.key(e["horse"])]
    assert len(candidates)==1, ("REVIEWED_IDENTITY_NOT_UNIQUE",e["horse"])
    hid,h=candidates[0]
    assert hid in work and h.get("sire") and h.get("dam")
    assert not Identity.conflict_value(h["sire"],e["sire"]) and Identity.key(h["sire"])==Identity.key(e["sire"])
    allowed=e.get("dam_aliases",[e["dam"]]) if repair else [e["dam"]]
    assert any(Identity.key(h["dam"])==Identity.key(d) and not Identity.conflict_value(h["dam"],d) for d in allowed)
    assert e["verified_by"]=="external_review" and T.source_urls(e) and len({urlparse(u).hostname for u in e["sources"]})>=2 and len(e["detail"])>=30
    g=work[hid]
    if repair or e["classification"]!="VERIFIED_DEBUTANT":
        assert g["status"] in ("MISSING_FORM","MISSING_EARLIER_FORM") and g["expected"]==e["date"]
    else:
        assert g["status"]=="POSSIBLE_DEBUT" and not g["expected"] and e["date"]==T.TARGET
    return hid,h

def existing_field(T, db, ref, h, hid, e):
    """Match EVERY actual starter and outcome from both reports, then amend
    only the focal missing identity/result or explicitly documented dam alias.
    No invented runners, metadata, or new fields. Other outcomes immutable."""
    wanted={Identity.key(n):("FINISHED",v) if isinstance(v,int) else (v,None) for n,v in e["starters"].items()}
    assert len(wanted)==len(e["starters"]) and T.rank_complete(wanted)
    key=Identity.key(h["horse"]); assert key in wanted
    refs=T.refmap(ref); options=[]; seen=[]
    with sqlite3.connect(db) as c:
        c.execute("pragma foreign_keys=ON")
        for rid,course in c.execute("select id,course from historical_races where race_date=?",(e["date"],)).fetchall():
            if T.venue(course)!=T.venue(e["course"]):continue
            race,rows=T.get_full(c,rid)
            starters=[u for u in rows if T.V.st(u)[0]!="NR"]
            by={Identity.key(u[3]):u for u in starters}
            if key not in by:continue
            x=by[key]
            observation={"race_id":rid,"reference":refs.get(rid,{}),"starters":{u[3]:list(T.V.st(u)) for u in starters},"focal":x,"race_metadata":race,"missing_people":[{"horse":u[3],"trainer_missing":not bool(u[9]),"jockey_missing":not bool(u[10])} for u in starters if not u[9] or not u[10]],"reject_reasons":[]}
            seen.append(observation)
            reasons=observation["reject_reasons"]
            if len(by)!=len(starters):reasons.append("DUPLICATE_STARTER_KEYS")
            if set(by)!=set(wanted):reasons.append("STARTER_CENSUS_MISMATCH")
            if not T.eligible_ref(refs.get(rid)):reasons.append("INELIGIBLE_RACE_REFERENCE")
            if Identity.key(race[3])!=Identity.key(e["discipline"]):reasons.append("DISCIPLINE_MISMATCH")
            if any(T.V.st(u)!=wanted[n] for n,u in by.items() if n!=key and n in wanted):reasons.append("OTHER_STARTER_OUTCOME_MISMATCH")
            if T.V.st(x) not in (wanted[key],("UNKNOWN",None)):reasons.append("FOCAL_OUTCOME_MISMATCH")
            if Identity.conflict_value(x[3],h["horse"]):reasons.append("FOCAL_NAME_CONFLICT")
            if x[2] and str(x[2]).startswith("hrs_") and str(x[2])!=hid:reasons.append("FOCAL_CANONICAL_ID_CONFLICT")
            if x[17] and Identity.conflict_value(x[17],h["sire"]):reasons.append("SIRE_CONFLICT")
            if not x[17] and str(x[2])!=hid:reasons.append("SIRE_MISSING_WITHOUT_EXACT_ID")
            if x[18] and not any(Identity.key(x[18])==Identity.key(d) and not Identity.conflict_value(x[18],d) for d in e.get("dam_aliases",[e["dam"]])):reasons.append("DAM_CONFLICT")
            if not x[18] and str(x[2])!=hid:reasons.append("DAM_MISSING_WITHOUT_EXACT_ID")
            if observation["missing_people"]:reasons.append("FIELD_TRAINER_OR_JOCKEY_MISSING")
            if not all(race[i] for i in (3,4,5,6)):reasons.append("RACE_METADATA_MISSING")
            if reasons:continue
            options.append((rid,x))
        if len(options)!=1:
            return {"horse":h["horse"],"state":"HOLD_NO_UNIQUE_VERIFIED_EXISTING_FIELD","matches":len(options),"observations":seen}
        rid,x=options[0]; revised=list(x); edits={}
        if not x[2]:edits["horse_source_id"]=hid;revised[2]=hid
        if not x[17]:edits["sire"]=h["sire"];revised[17]=h["sire"]
        if not x[18] or Identity.conflict_value(x[18],h["dam"]):
            edits["dam"]=h["dam"];revised[18]=h["dam"]
        if T.V.st(x)==("UNKNOWN",None):
            state,position=wanted[key]
            edits.update(finish_pos=position,outcome=None if state=="FINISHED" else state)
            revised[7]=position;revised[8]=edits["outcome"]
        assert T.E.exact(h,T.V.aid(revised)) and T.V.st(revised)==wanted[key]
        assert not c.execute("select 1 from historical_runs where race_id=? and runner_key<>? and horse_source_id=?",(rid,x[1],hid)).fetchone()
        if edits:
            c.execute("update historical_runs set "+",".join(k+"=?" for k in edits)+" where race_id=? and runner_key=?",(*edits.values(),rid,x[1]))
            _,rows=T.get_full(c,rid)
            matches=[u for u in rows if u[1]==x[1]]
            assert len(matches)==1 and T.E.exact(h,T.V.aid(matches[0])) and T.V.st(matches[0])==wanted[key]
            c.commit()
        return {"horse":h["horse"],"state":"EXACT_EXISTING_FIELD_READBACK","race_id":rid,"starter_count":len(wanted),"edits":edits,"sources":e["sources"]}

def apply(T, db, ref, cards, work, manual, early_run, initial):
    assert manual["target"]==T.TARGET=="2026-12-22" and manual["early_run"]==int(early_run)
    proofs={str(p["horse_id"]):p for p in initial}
    done=set(); actions=[]
    for e in manual["scope_proofs"]:
        hid,h=bind(T,cards,work,e)
        assert hid not in done;done.add(hid)
        proof={**e,"horse_id":hid,"horse":h["horse"],"sire":h["sire"],"dam":h["dam"]}
        if hid in proofs:
            assert proofs[hid]["classification"]==proof["classification"] and proofs[hid]["date"]==proof["date"]
        proofs[hid]=proof
    for e in manual["existing_field_repairs"]:
        hid,h=bind(T,cards,work,e,repair=True)
        assert hid not in done;done.add(hid)
        actions.append(existing_field(T,db,ref,h,hid,e))
    assert done==set(work)
    return list(proofs.values()),actions
