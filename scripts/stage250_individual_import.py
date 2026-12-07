"""Per-run repair from the authenticated V135 career staging table.

Only exact horse and race anchors authorize updates to existing records.
Complete outcome fields remain mandatory for new fields; no partial fields
are promoted to the historical table. No network result calls.
"""
import collections as C
import json
import math
import sqlite3

def run(R,active,index):
    from scripts.stage249_monday_reviewed_repair import normalized_parent
    T=R.T
    assert index["version"]==135 and index["cutoff"]==R.PREV
    cards={str(x["horse_id"]):x for x in active}
    before=R.monthly_compare(active,index)
    def parent(value):return normalized_parent(T,value)
    def parents(h):return tuple(parent(h.get(k)) for k in ("sire","dam"))
    def identity(a,b):
        if T.V.n(a.get("horse"))!=T.V.n(b.get("horse")):return False
        pa,pb=parents(a),parents(b)
        if any(x and y and x!=y for x,y in zip(pa,pb)):return False
        ida,idb=str(a.get("horse_id") or ""),str(b.get("horse_id") or "")
        if ida and idb and ida.startswith("hrs_") and idb.startswith("hrs_") and ida!=idb:return False
        return bool((ida and ida==idb) or (all(pa) and pa==pb))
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
                    rows=c.execute("select payload_json from kaggle_career_source where version=135 and target=? and horse_id=? and race_date=? and venue=? and source_race_id=?",(R.TARGET,hid,day,course,raw)).fetchall()
                    if not rows:action["status"]="NO_STAGED_EXACT_SOURCE";continue
                    payloads=[json.loads(x[0]) for x in rows]
                    vv=[x["runner"] for x in payloads];meta=[m for x in payloads for m in x["race"]]
                    source,diffs=T.V.merge_values(vv);race,md=T.V.merge_values(meta)
                    if set(md)&{0,1,2,3,9,10} or set(diffs)&{0,2,3,4,7,8,17,18} or not all(identity(card,T.V.aid(x)) for x in vv) or len({T.V.st(x) for x in vv})!=1 or T.V.st(source)[0] in ("UNKNOWN","NR"):
                        action["status"]="SOURCE_IDENTITY_OR_OUTCOME_CONFLICT";continue
                    if race[1]!=day or T.venue(race[2])!=course or rawid(race[10])!=raw or not race[9] or "pointtopoint" in T.V.n(str(race[9])+" "+str(race[3])) or T.R.region(race[2]) not in ("GB","IRELAND"):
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
                        if refraw.isdigit() and refraw!=raw:continue
                        if anchors and old[0] not in anchors:continue
                        candidates.append(old)
                    if len(candidates)!=1 or len(anchors)>1:
                        action["status"]="HELD_NONUNIQUE_OR_ABSENT_EXISTING_RUN"
                        action["anchor_count"]=len(anchors);action["exact_existing_rows"]=len(candidates);continue
                    old=candidates[0];changed=[]
                    # Existing verified result remains unchanged. Individual
                    # optional feature conflicts do not block other columns.
                    for i in (5,6,9,10,11,12,13,14,15,16,19,20,21,22):
                        value=clean(source[i])
                        if i not in diffs and T.blank(old[i]) and not T.blank(value):
                            c.execute("update historical_runs set "+cols[i]+"=? where race_id=? and runner_key=?",(value,old[0],old[1]));changed.append(cols[i])
                    # Normalize explicit country suffix variants only when
                    # both parents corroborate the declaration. Preserve
                    # nonblank IDs and never rewrite contradictory parents.
                    if all(parents(card)) and parents(card)==parents(T.V.aid(old))==parents(T.V.aid(source)):
                        for i,k in ((17,"sire"),(18,"dam")):
                            if T.E.parent(old[i])!=T.E.parent(card[k]):
                                c.execute("update historical_runs set "+cols[i]+"=? where race_id=? and runner_key=?",(card[k],old[0],old[1]));changed.append(cols[i])
                        if T.blank(old[2]) and not c.execute("select 1 from historical_runs where race_id=? and horse_source_id=? and runner_key<>?",(old[0],hid,old[1])).fetchone():
                            c.execute("update historical_runs set horse_source_id=? where race_id=? and runner_key=?",(hid,old[0],old[1]));changed.append("horse_source_id")
                        key=str(source[2] or "pedigree:"+T.digest([T.V.n(card["horse"]),*parents(card)]))
                        other=c.execute("select canonical_horse_id from kaggle_verified_identity_map where version=135 and source_horse_key=?",(key,)).fetchall()
                        if not other or all(x[0]==hid for x in other):
                            c.execute("insert or ignore into kaggle_verified_identity_map values(135,?,?,?,?,?)",(key,hid,card["horse"],*parents(card)))
                    action.update(status="ENRICHED_EXISTING_RUN" if changed else "ALREADY_PRESENT",fields=changed)
            assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
    after=R.monthly_compare(active,index)
    receipt={"status":"INDIVIDUAL_RUN_RECONCILIATION_READBACK","target":R.TARGET,"source_index":index["key"],"before":{v:R.Monthly.summary(rr) for v,rr in before.items()},"after":{v:R.Monthly.summary(rr) for v,rr in after.items()},"actions":dict(C.Counter(x["view"]+":"+x["status"] for x in actions)),"fields":dict(C.Counter(k for x in actions for k in x.get("fields",[]))),"new_partial_fields":0,"production_changed":False,"score_ready":False}
    T.dump(R.OUT/"individual-import-actions.json",actions)
    T.dump(R.DB/"individual-import-receipt.json",receipt)
    T.dump(R.OUT/"individual-import-receipt.json",receipt)
    print("KAGGLE_INDIVIDUAL_IMPORT_READBACK",json.dumps(receipt),flush=True)
    return after,receipt
