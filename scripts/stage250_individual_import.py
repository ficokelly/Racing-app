"""Per-run repair from the authenticated retained career staging table.

Only exact horse and race anchors authorize updates to existing records.
Complete outcome fields remain mandatory for new fields; no partial fields
are promoted to the historical table. No network result calls.
"""
import collections as C
import json
import math
import sqlite3


def canonicalize_verified_runs(R,active):
    """Align existing verified scoring-input rows to current declared identities.

    Keep original values privately, leave outcomes/race metadata untouched, and
    do not rewrite stored HPR ledger keys. Only exact, unique eligible starts
    with complete non-conflicting pedigrees may be normalized.
    """
    from scripts import horse_identity_policy as Identity
    T=R.T
    cards={str(x["horse_id"]):x for x in active}
    results=[]
    for view in T.VIEWS:
        db=R.DB/view/"candidate.sqlite";refs=T.refmap(R.DB/view/"candidate-reference.csv")
        hits,_=T.E.scan(db,active,R.PREV)
        with sqlite3.connect(db) as c:
            c.execute("pragma foreign_keys=ON")
            c.execute("create table if not exists verified_identity_normalization (race_id text not null, runner_key text not null, policy_version text not null, original_json text not null, canonical_json text not null, primary key(race_id,runner_key,policy_version))")
            for hid,rows in hits.items():
                card=cards[str(hid)]
                if not Identity.pedigree_key(card):continue
                eligible=[r for r in rows if T.eligible_ref(refs.get(r["race_id"]))]
                counts=C.Counter((r["date"],T.venue(r["course"])) for r in eligible)
                for r in eligible:
                    if counts[(r["date"],T.venue(r["course"]))]!=1:continue
                    if not Identity.exact(card,r) or Identity.pedigree_key(r)!=Identity.pedigree_key(card):continue
                    if not all(r.get(k) and card.get(k) for k in ("horse","sire","dam")):continue
                    old_id=str(r.get("horse_id") or "")
                    # A different source namespace may match by full pedigree,
                    # but its existing ID is not overwritten.
                    new_id=old_id or str(hid)
                    if c.execute("select 1 from historical_runs where race_id=? and runner_key<>? and (horse_source_id=? or horse_name_norm=?)",(r["race_id"],r["runner_key"],new_id,T.I.normname(card["horse"]))).fetchone():continue
                    before={k:r.get(k) for k in ("horse","horse_id","sire","dam")}
                    after={k:card.get(k) for k in ("horse","sire","dam")};after["horse_id"]=new_id
                    if before==after:continue
                    c.execute("insert or ignore into verified_identity_normalization values(?,?,?,?,?)",(r["race_id"],r["runner_key"],Identity.POLICY_VERSION,json.dumps(before,sort_keys=True),json.dumps(after,sort_keys=True)))
                    c.execute("update historical_runs set horse_name=?,horse_name_norm=?,horse_source_id=?,sire=?,dam=? where race_id=? and runner_key=?",(after["horse"],T.I.normname(after["horse"]),new_id,after["sire"],after["dam"],r["race_id"],r["runner_key"]))
                    results.append({"view":view,"horse_id":str(hid),"race_id":r["race_id"],"status":"NORMALIZED_VERIFIED_SCORING_INPUT"})
            assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
    print("VERIFIED_IDENTITY_NORMALIZATION",json.dumps({"policy":Identity.POLICY_VERSION,"horses_in_scope":len(cards),"updates":dict(C.Counter(r["view"] for r in results)),"ledger_keys_changed":False}),flush=True)
    return results

def run(R,active,index):
    from scripts import horse_identity_policy as Identity
    T=R.T
    version=int(index["version"])
    assert version==R.retained_source_version() and index["cutoff"]==R.PREV
    cards={str(x["horse_id"]):x for x in active}
    before=R.monthly_compare(active,index)
    def parents(h):return tuple(Identity.key(h.get(k)) for k in ("sire","dam"))
    identity=Identity.exact
    def clean(x):
        return None if isinstance(x,float) and not math.isfinite(x) else x
    def rawid(x):return str(x or "").rsplit(":",1)[-1]
    actions=[]
    for view in T.VIEWS:
        db=R.DB/view/"candidate.sqlite";ref=R.DB/view/"candidate-reference.csv"
        refs=T.refmap(ref)
        with sqlite3.connect(db) as c:
            c.execute("pragma foreign_keys=ON")
            cols=[x[1] for x in c.execute("pragma table_info(historical_runs)")]
            assert cols[19:23]==["rpr","topspeed","race_comment","beaten"]
            c.execute("create table if not exists kaggle_verified_identity_map (version integer not null, source_horse_key text not null, canonical_horse_id text not null, horse_name text not null, sire_key text not null, dam_key text not null, primary key(version,source_horse_key,canonical_horse_id))")
            for h in before[view]:
                hid=str(h["horse_id"]);card=cards[hid]
                wanted={(x["date"],T.venue(x["course"]),str(x["source_race_id"])) for x in h["missing_starts"]+h["richer_source_fields"]+h["conflicts"]}
                for day,course,raw in sorted(wanted):
                    action={"view":view,"horse_id":hid,"date":day,"source_race_id":raw,"status":"HELD"}
                    actions.append(action)
                    rows=c.execute("select payload_json from kaggle_career_source where version=? and target=? and horse_id=? and race_date=? and venue=? and source_race_id=?",(version,R.TARGET,hid,day,course,raw)).fetchall()
                    if not rows:action["status"]="NO_STAGED_EXACT_SOURCE";continue
                    payloads=[json.loads(x[0]) for x in rows]
                    vv=[x["runner"] for x in payloads];meta=[m for x in payloads for m in x["race"]]
                    source,diffs=T.V.merge_values(vv);race,md=T.V.merge_values(meta)
                    if set(md)&{0,1,2,3,9,10} or set(diffs)&{0,2,3,4,7,8,17,18} or not all(identity(card,T.V.aid(x)) for x in vv) or len({T.V.st(x) for x in vv})!=1 or T.V.st(source)[0] in ("UNKNOWN","NR"):
                        action["status"]="SOURCE_IDENTITY_OR_OUTCOME_CONFLICT";continue
                    if race[1]!=day or T.venue(race[2])!=course or rawid(race[10])!=raw or R.rules_scope(race[1],race[2],race[3],race[9],race[10])!="RULES":
                        action["status"]="SOURCE_SCOPE_CONFLICT";continue
                    # Exact source race ID or verified reference to that ID,
                    # not a date-and-name guess. Search all same-day candidates.
                    anchors=[]
                    for rid,co in c.execute("select id,course from historical_races where race_date=?",(day,)):
                        if T.venue(co)!=course:continue
                        rr=refs.get(rid)
                        if (rid==race[0] or (rr and rawid(rr.get("source_race_id"))==raw)) and T.eligible_ref(rr):
                            anchors.append(rid)
                    # If the historic reference lacks the source ID, exact
                    # same-horse, same-day, same-course, same-outcome can
                    # identify a unique already verified existing run. Never
                    # use this fallback to add a runner or register a new race.
                    candidates=[]
                    for x in c.execute("select u.*,r.course from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and (u.horse_name_norm=? or u.horse_source_id=?)",(day,T.I.normname(card["horse"]),hid)):
                        old=list(x[:23])
                        if T.venue(x[23])!=course or not T.eligible_ref(refs.get(old[0])) or not identity(card,T.V.aid(old)) or not identity(T.V.aid(source),T.V.aid(old)) or T.V.st(source)!=T.V.st(old):continue
                        rr=refs[old[0]]
                        # If an explicit numeric Kaggle race reference exists,
                        # it must agree. Non-Kaggle archive IDs are not assumed
                        # to share the source numbering scheme.
                        refraw=rawid(rr.get("source_race_id"))
                        if refraw.isdigit() and refraw!=raw:
                            # Exact independently reviewed cross-provider reference:
                            # SL 947680 and RP 930550, Carlisle 15:02, 9 Nov.
                            # Only the existing Disco Annie row may receive blank
                            # staged optional features; verify the entire field.
                            # A cross-provider reference is authorized only for an
                            # independently reviewed full finishing order and exact focal horse.
                            alias=(hid,day,raw,refraw,T.venue(x[23]))
                            approved={
                                ("hrs_29409814","2026-11-09","947680","930550",T.venue("Carlisle")):(
                                    ["Kientzheim","Harmony Heights","Oh Clare","Just An Artist","Oh Janey","Redeeming Love","Disco Annie"],
                                    ["https://www.sportinglife.com/racing/results/2026-11-09/carlisle/947680/great-gable-mares-handicap-chase-gbb-race","https://www.racingpost.com/results/8/carlisle/2026-11-09/930550/"]),
                                ("hrs_17392002789","2026-11-04","946936","930683",T.venue("Nottingham")):(
                                    ["Indhaar","The Resdev Tyke","Secret Squirrel","Corallience","Velardo","Marquetry","Temple","Salver","Train In Vain","Ace Artist"],
                                    ["https://www.sportinglife.com/racing/results/2026-11-04/nottingham/946936/experience-hospitality-at-nottingham-racecourse-novice-stakes-gbb-gbbplus-race","https://www.racingpost.com/results/40/nottingham/2026-11-04/930683/"]),
                            }
                            if alias not in approved:continue
                            order,sources=approved[alias]
                            expected={T.V.n(n):p for p,n in enumerate(order,1)}
                            field=c.execute("select horse_name,"+cols[7]+" from historical_runs where race_id=?",(old[0],)).fetchall()
                            try:actual={T.V.n(name):int(pos) for name,pos in field}
                            except (ValueError,TypeError):continue
                            if len(field)!=len(order) or actual!=expected:continue
                            action["reviewed_reference_alias"]={"sporting_life":raw,"racing_post":refraw,"sources":sources}
                        if anchors and old[0] not in anchors:continue
                        candidates.append(old)
                    if len(candidates)!=1 or len(anchors)>1:
                        action["status"]="HELD_NONUNIQUE_OR_ABSENT_EXISTING_RUN"
                        action["anchor_count"]=len(anchors);action["exact_existing_rows"]=len(candidates);continue
                    old=candidates[0];changed=[]
                    # Existing verified result remains unchanged. Individual
                    # optional feature conflicts do not block other columns.
                    for i in ((21,22) if action.get("reviewed_reference_alias") else (5,6,9,10,11,12,13,14,15,16,19,20,21,22)):
                        value=clean(source[i])
                        if i not in diffs and T.blank(old[i]) and not T.blank(value):
                            c.execute("update historical_runs set "+cols[i]+"=? where race_id=? and runner_key=?",(value,old[0],old[1]));changed.append(cols[i])
                    # Normalize explicit country suffix variants only when
                    # both parents corroborate the declaration. Preserve
                    # nonblank IDs and never rewrite contradictory parents.
                    if not action.get("reviewed_reference_alias") and all(parents(card)) and parents(card)==parents(T.V.aid(old))==parents(T.V.aid(source)):
                        for i,k in ((17,"sire"),(18,"dam")):
                            if str(old[i] or "")!=str(card[k] or "") and not Identity.conflict_value(old[i],card[k]):
                                c.execute("update historical_runs set "+cols[i]+"=? where race_id=? and runner_key=?",(card[k],old[0],old[1]));changed.append(cols[i])
                        if T.blank(old[2]) and not c.execute("select 1 from historical_runs where race_id=? and horse_source_id=? and runner_key<>?",(old[0],hid,old[1])).fetchone():
                            c.execute("update historical_runs set horse_source_id=? where race_id=? and runner_key=?",(hid,old[0],old[1]));changed.append("horse_source_id")
                        key=str(source[2] or "pedigree:"+T.digest([T.V.n(card["horse"]),*parents(card)]))
                        other=c.execute("select canonical_horse_id from kaggle_verified_identity_map where version=? and source_horse_key=?",(version,key)).fetchall()
                        if not other or all(x[0]==hid for x in other):
                            c.execute("insert or ignore into kaggle_verified_identity_map values(?,?,?,?,?,?)",(version,key,hid,card["horse"],*parents(card)))
                    action.update(status="ENRICHED_EXISTING_RUN" if changed else "ALREADY_PRESENT",fields=changed)
            assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
    after=R.monthly_compare(active,index)
    receipt={"status":"INDIVIDUAL_RUN_RECONCILIATION_READBACK","version":version,"target":R.TARGET,"source_index":index["key"],"before":{v:R.Monthly.summary(rr) for v,rr in before.items()},"after":{v:R.Monthly.summary(rr) for v,rr in after.items()},"actions":dict(C.Counter(x["view"]+":"+x["status"] for x in actions)),"fields":dict(C.Counter(k for x in actions for k in x.get("fields",[]))),"new_partial_fields":0,"production_changed":False,"score_ready":False}
    T.dump(R.OUT/"individual-import-actions.json",actions)
    T.dump(R.DB/"individual-import-receipt.json",receipt)
    T.dump(R.OUT/"individual-import-receipt.json",receipt)
    print("KAGGLE_INDIVIDUAL_IMPORT_READBACK",json.dumps(receipt),flush=True)
    return after,receipt
