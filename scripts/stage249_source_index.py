"""Strict v135 diagnostic index; reviewed Rules exceptions and explicit ambiguity."""
import collections as C
import csv
from pathlib import Path

def source_index(T,source,active,cutoff,version,cache,reviewed_rules):
    # Index all declared horses, not just the previous gap list. Cache private
    # derived facts by source manifest, date cutoff and exact identity census.
    manifest=Path(source).parent/"sealed/source-manifest.json"
    key=T.digest({"source_manifest":T.sha(manifest),"version":version,"cutoff":cutoff,
        "audit_schema":249,"rules":reviewed_rules,"identities":sorted((str(r["horse_id"]),str(r.get("horse")),str(r.get("sire")),str(r.get("dam"))) for r in active)})
    prior=T.read(cache,{})
    if prior.get("key")==key:return prior
    wanted=C.defaultdict(list)
    for r in active:wanted[T.V.n(r["horse"])].append(r)
    events=C.defaultdict(dict); uncertain=C.Counter();uncertain_events=C.defaultdict(dict);excluded=C.Counter();scanned=0;recognized=0;latest=None
    for filename,opener in T.I.source_iter(source):
        with opener() as f:
            rd=csv.DictReader(f);m=T.I.mapping(rd.fieldnames or [])
            if not all(m.get(k) for k in ("race_date","race_id","course","horse","finish")):continue
            recognized+=1
            titles=[k for k in rd.fieldnames if T.I.normhead(k) in ("race_name","race_title","race_description","title")]
            for row in rd:
                scanned+=1
                def v(k):return T.I.value(row,m,k)
                d=v("race_date")[:10]
                if not d or len(d)!=10 or d>=cutoff:continue
                co=v("course")
                if T.R.region(co) not in ("GB","IRELAND"):continue
                latest=max(latest or d,d)
                h=v("horse");n=T.V.n(h)
                if n not in wanted:continue
                identity={"horse":h,"horse_id":v("horse_id"),"sire":v("sire"),"dam":v("dam")}
                title=next((str(row.get(k) or "").strip() for k in titles if str(row.get(k) or "").strip()),"")
                scope=T.V.n(title+" "+v("race_type"))
                pos,st=T.I.intpos(v("finish"))
                outcome=T.S.state({"position":pos,"status":st})
                for a in wanted[n]:
                    hid=str(a["horse_id"])
                    if not T.E.exact(a,identity):
                        uncertain[hid]+=1
                        item={"date":d,"course":co,"source_race_id":v("race_id"),"reason":"UNRESOLVED_SOURCE_IDENTITY"}
                        uncertain_events[hid][T.digest(item)]=item
                        continue
                    if outcome[0]=="NR":excluded[hid]+=1;continue
                    if "pointtopoint" in scope:
                        rule=reviewed_rules.get(str(v("race_id")))
                        if not (rule and d==rule[0] and T.venue(co)==T.venue(rule[1]) and T.R.region(co)==rule[2]):
                            # Ambiguous sponsored titles are not silently excluded.
                            kind=T.V.n(v("race_type")).lower()
                            if kind in ("hurdle","chase","steeplechase","nhflat","nationalhuntflat","nhf","flat"):
                                item={"date":d,"course":co,"source_race_id":v("race_id"),"reason":"UNRESOLVED_RULES_SCOPE"}
                                uncertain_events[hid][T.digest(item)]=item;uncertain[hid]+=1
                            else:excluded[hid]+=1
                            continue
                    if outcome[0]=="UNKNOWN" or not v("race_id") or not title:
                        uncertain[hid]+=1
                        item={"date":d,"course":co,"source_race_id":v("race_id"),"reason":"INCOMPLETE_SOURCE_EVENT"}
                        uncertain_events[hid][T.digest(item)]=item
                        continue
                    slot=(d,T.venue(co),v("race_id"))
                    fact={"date":d,"course":co,"slot":list(slot),"outcome":list(outcome),
                          "features":{k:bool(v(k)) for k in ("comment","rpr","ts","beaten")}}
                    sig=T.digest(fact)
                    events[hid].setdefault("|".join(slot),{})[sig]=fact
    assert recognized and scanned and latest,"MONTHLY_SOURCE_SCHEMA_NOT_RECOGNIZED"
    result={"key":key,"version":version,"cutoff":cutoff,"source_latest_eligible_date":latest,"source_rows_scanned":scanned,
            "recognized_files":recognized,"events":dict(events),"uncertain":dict(uncertain),"excluded":dict(excluded),"uncertain_events":{h:list(v.values()) for h,v in uncertain_events.items()}}
    T.dump(cache,result)
    return result
