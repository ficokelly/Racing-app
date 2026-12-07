"""Full declared-runner career comparison against the retained monthly source.
No raw source comments are emitted. Candidate gaps are not automatic approvals.
"""
import collections as C
import csv, json, sqlite3, math
from pathlib import Path
from scripts import rules_race_scope as Scope, horse_identity_policy as Identity

def present_numeric(T,value):
    x=T.I.number(value)
    return x is not None and math.isfinite(x)

def source_index(T,source,active,cutoff,version,cache):
    # Index all declared horses, not just the previous gap list. Cache private
    # derived facts by source manifest, date cutoff and exact identity census.
    manifest=Path(source).parent/"sealed/source-manifest.json"
    key=T.digest({"source_manifest":T.sha(manifest),"version":version,"cutoff":cutoff,"feature_schema":"typed-v2","scope_policy":Scope.POLICY_VERSION,"identity_policy":Identity.POLICY_VERSION,
        "identities":sorted((str(r["horse_id"]),str(r.get("horse")),str(r.get("sire")),str(r.get("dam"))) for r in active)})
    prior=T.read(cache,{})
    if prior.get("key")==key:return prior
    wanted=C.defaultdict(list)
    for r in active:wanted[Identity.key(r["horse"])].append(r)
    events=C.defaultdict(dict); uncertain=C.Counter();excluded=C.Counter();scanned=0;recognized=0;latest=None;earliest=None;invalid_numeric=C.Counter()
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
                latest=max(latest or d,d);earliest=min(earliest or d,d)
                h=v("horse");n=Identity.key(h)
                if n not in wanted:continue
                identity={"horse":h,"horse_id":v("horse_id"),"sire":v("sire"),"dam":v("dam")}
                title=next((str(row.get(k) or "").strip() for k in titles if str(row.get(k) or "").strip()),"")
                scope=Scope.classify(v("race_type"),title,T.R.region(co))
                pos,st=T.I.intpos(v("finish"))
                outcome=T.S.state({"position":pos,"status":st})
                for a in wanted[n]:
                    hid=str(a["horse_id"])
                    if not T.E.exact(a,identity):uncertain[hid]+=1;continue
                    if scope==Scope.P2P or outcome[0]=="NR":excluded[hid]+=1;continue
                    if scope==Scope.REVIEW:uncertain[hid]+=1;continue
                    if outcome[0]=="UNKNOWN" or not v("race_id") or not title:
                        uncertain[hid]+=1;continue
                    slot=(d,T.venue(co),v("race_id"))
                    numeric={k:present_numeric(T,v(k)) for k in ("rpr","ts")}
                    for k,ok in numeric.items():
                        if v(k) and not ok:invalid_numeric[k]+=1
                    fact={"date":d,"course":co,"slot":list(slot),"outcome":list(outcome),
                          "features":{"comment":bool(v("comment")),"beaten":bool(v("beaten")),**numeric}}
                    sig=T.digest(fact)
                    events[hid].setdefault("|".join(slot),{})[sig]=fact
    assert recognized and scanned and latest,"MONTHLY_SOURCE_SCHEMA_NOT_RECOGNIZED"
    result={"key":key,"version":version,"cutoff":cutoff,"source_latest_eligible_date":latest,"source_rows_scanned":scanned,
            "recognized_files":recognized,"source_earliest_eligible_date":earliest,"feature_schema":"typed-v2","scope_policy":Scope.POLICY_VERSION,"non_numeric_nonblank_rating_rows":dict(invalid_numeric),"events":dict(events),"uncertain":dict(uncertain),"excluded":dict(excluded)}
    T.dump(cache,result)
    return result

def compare(T,index,active,db,ref,cutoff):
    wanted=C.defaultdict(list)
    for a in active:wanted[Identity.key(a["horse"])].append(a)
    refs=T.refmap(ref);matches=C.defaultdict(lambda:C.defaultdict(list))
    with sqlite3.connect(db) as c:
        c.create_function("wanted",1,lambda s:int(Identity.key(s) in wanted),deterministic=True)
        for d,rid,n,hid,sire,dam,co,p,st,comment,rpr,ts,beaten in c.execute(
            """select r.race_date,r.id,u.horse_name,u.horse_source_id,u.sire,u.dam,r.course,
            u.finish_pos,u.outcome,u.race_comment,u.rpr,u.topspeed,u.beaten
            from historical_runs u join historical_races r on r.id=u.race_id
            where r.race_date<? and wanted(u.horse_name)=1""",(cutoff,)):
            if not T.eligible_ref(refs.get(rid)):continue
            for a in wanted[Identity.key(n)]:
                if T.E.exact(a,{"horse":n,"horse_id":hid,"sire":sire,"dam":dam}):
                    matches[str(a["horse_id"])][(d,T.venue(co))].append(
                        (rid,list(T.S.state({"position":p,"status":st})),
                        {"comment":bool(comment),"rpr":rpr is not None,"ts":ts is not None,"beaten":bool(beaten)}))
    report=[]
    for a in active:
        hid=str(a["horse_id"]);missing=[];conflicts=[];rich=[];matched=0
        source=index["events"].get(hid,{})
        counts=C.Counter(tuple(next(iter(v.values()))["slot"][:2]) for v in source.values())
        for variants in source.values():
            fact=next(iter(variants.values()));slot=tuple(fact["slot"][:2])
            info={"date":fact["date"],"course":fact["course"],"source_race_id":fact["slot"][2]}
            if len(variants)!=1 or counts[slot]!=1:
                conflicts.append({**info,"reason":"AMBIGUOUS_MONTHLY_SOURCE_SLOT"});continue
            rows=matches[hid].get(slot,[])
            if not rows:
                missing.append(info);continue
            if len(rows)!=1 or rows[0][1]!=fact["outcome"]:
                conflicts.append({**info,"reason":"EXISTING_FIELD_OR_OUTCOME_CONFLICT"});continue
            matched+=1
            fields=[k for k,v in fact["features"].items() if v and not rows[0][2][k]]
            if fields:rich.append({**info,"fields":fields})
        report.append({"horse":a["horse"],"horse_id":hid,"race_id":a["race_id"],
            "source_starts":len(source),"matched_starts":matched,"missing_starts":missing,"conflicts":conflicts,
            "richer_source_fields":rich,"unresolved_identity_or_scope_rows":index["uncertain"].get(hid,0),
            "excluded_source_rows":index["excluded"].get(hid,0)})
    assert len(report)==len(active)
    return report

def summary(report):
    return {"runners_audited":len(report),"source_matched_horses":sum(bool(r["source_starts"]) for r in report),
        "horses_with_missing_starts":sum(bool(r["missing_starts"]) for r in report),
        "missing_starts":sum(len(r["missing_starts"]) for r in report),
        "horses_with_conflicts":sum(bool(r["conflicts"]) for r in report),
        "horses_with_rich_feature_gaps":sum(bool(r["richer_source_fields"]) for r in report),
        "horses_with_unresolved_source_rows":sum(bool(r["unresolved_identity_or_scope_rows"]) for r in report)}
