"""Full declared-census source import into private candidate checkpoints.
Keep source records separate from scoring eligibility until exact reconciliation.
Never replace populated verified facts or silently promote incomplete fields.
"""
import collections as C
import json
import sqlite3

def run(R,active,source,index):
    T=R.T
    version=int(index["version"])
    assert version==R.retained_source_version() and index["cutoff"]==R.PREV
    assert index["feature_schema"]=="typed-v2"
    assert index["scope_policy"]==T.Scope.POLICY_VERSION
    cards={str(x["horse_id"]):x for x in active}
    assert len(cards)==len(active)
    keys=set()
    wanted=C.defaultdict(set)
    for hid,events in index["events"].items():
        assert hid in cards
        for variants in events.values():
            for fact in variants.values():
                slot=tuple(fact["slot"])
                keys.add(slot);wanted[slot].add(hid)
    groups,meta=R.jumps_source_fields(source,keys)
    bykey=C.defaultdict(list)
    for rid,rows in meta.items():
        row=rows[0];bykey[(row[1],T.venue(row[2]),str(row[10]))].append(rid)
    # Materialize every matching source variant, with all normalized fields
    # (including empty values), into an explicitly non-scoring staging table.
    # No public artifact contains raw source records.
    stage=[]
    for key,hids in sorted(wanted.items()):
        for rid in bykey.get(key,[]):
            field=T.A.source_field(groups,rid)
            for hid in sorted(hids):
                card=cards[hid]
                for row in field.get(T.V.n(card["horse"]),[]):
                    if T.E.exact(card,T.V.aid(row)) and T.V.st(row)[0] not in ("NR","UNKNOWN"):
                        payload=json.dumps({"race":meta[rid],"runner":row},sort_keys=True,default=str)
                        stage.append((index["version"],R.TARGET,hid,key[0],key[1],key[2],T.digest(payload),payload))
    stage=sorted(set(stage))
    assert stage and {x[2] for x in stage}==set(index["events"]),"INCOMPLETE_EXACT_SOURCE_IMPORT"
    for v in T.VIEWS:
        db=R.DB/v/"candidate.sqlite"
        with sqlite3.connect(db) as c:
            c.execute("create table if not exists kaggle_career_source (version integer not null, target text not null, horse_id text not null, race_date text not null, venue text not null, source_race_id text not null, variant_sha256 text not null, payload_json text not null, primary key(version,target,horse_id,race_date,venue,source_race_id,variant_sha256))")
            # Rebuild only this private, non-scoring staging partition from the
            # newly authenticated census and policy. Historical scoring rows
            # and all other dates/versions remain untouched.
            c.execute("delete from kaggle_career_source where version=? and target=?",(version,R.TARGET))
            c.executemany("insert into kaggle_career_source values(?,?,?,?,?,?,?,?)",stage)
            assert c.execute("select count(*) from kaggle_career_source where version=? and target=?",(version,R.TARGET)).fetchone()[0]==len(stage)
    before=R.monthly_compare(active,index)
    # Use the established complete-field insertion and verified-existing-run
    # enrichment routes, but reuse the full source extraction rather than
    # downloading or scanning the source again.
    orig=R.jumps_source_fields
    def cached(src,requested):
        assert set(requested)<=keys
        subset={rid:g for rid,g in groups.items() if (meta[rid][0][1],T.venue(meta[rid][0][2]),str(meta[rid][0][10])) in requested}
        return subset,{rid:meta[rid] for rid in subset}
    R.jumps_source_fields=cached
    try:
        actions=R.jumps_monthly_merge(active,before,source,version,bulk_index=index)
    finally:R.jumps_source_fields=orig
    after=R.monthly_compare(active,index)
    def feature_tasks(reports):
        return {(v,str(h["horse_id"]),x["date"],str(x["source_race_id"]),k) for v,rows in reports.items() for h in rows for x in h["richer_source_fields"] for k in x["fields"]}
    b,a=feature_tasks(before),feature_tasks(after)
    receipt={"status":"FULL_DECLARED_CAREER_SOURCE_IMPORTED_AND_REAUDITED","version":version,"target":R.TARGET,"source_index":index["key"],"scope_policy":index["scope_policy"],"declared_horses":len(active),"source_matched_horses":len({x[2] for x in stage}),"source_start_keys":len({x[2:6] for x in stage}),"source_variants_staged_per_db":len(stage),"source_rows_scanned":index["source_rows_scanned"],"source_earliest":index.get("source_earliest_eligible_date"),"source_latest":index["source_latest_eligible_date"],"non_numeric_nonblank_rating_rows":index.get("non_numeric_nonblank_rating_rows",{}),"before":{v:R.Monthly.summary(rr) for v,rr in before.items()},"after":{v:R.Monthly.summary(rr) for v,rr in after.items()},"before_unique_features":len({x[1:] for x in b}),"after_unique_features":len({x[1:] for x in a}),"new_feature_tasks":len(a-b),"actions":dict(C.Counter(r["view"]+":"+r["status"] for r in actions)),"source_staging_is_not_scoring_approval":True,"production_changed":False,"score_ready":False}
    T.dump(R.DB/"stage250-career-import-receipt.json",receipt)
    T.dump(R.OUT/"career-import-receipt.json",receipt)
    print("KAGGLE_FULL_CAREER_IMPORT_READBACK",json.dumps(receipt),flush=True)
    return after,receipt
