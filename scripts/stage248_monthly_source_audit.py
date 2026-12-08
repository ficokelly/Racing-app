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

def verified_amendments(T,cutoff):
    from scripts import recovery_validation_worklist as W
    out=C.defaultdict(list)
    for p in sorted(T.DATA.glob("stage*-evidence-????-??-??.json")):
        doc=T.read(p,{})
        if doc.get("schema")!="stage239-evidence-v1":continue
        for e in doc.get("fields",[]):
            correction=e.get("monthly_official_amendment")
            if not isinstance(correction,dict) or not W.complete_field(e) or e.get("date","")>=cutoff:continue
            if correction.get("source_race_id")!=str(e.get("source_race_id")):continue
            if correction.get("authority") not in W.sources(e):continue
            try:r=T.external_field(e)
            except (AssertionError,ValueError,TypeError,KeyError):continue
            exp=T.states(r["runners"])
            original=correction.get("original_outcomes",{})
            old={T.V.n(n):tuple(v) for n,v in original.items() if isinstance(v,list) and len(v)==2}
            if set(old)!=set(exp) or not T.rank_complete(old) or old==exp:continue
            # This route requires the full original and amended field, not
            # simply a claimed replacement finishing position.
            key=(e["date"],T.venue(r["course"]),str(e["source_race_id"]))
            out[key].append((e,r,old,exp))
    return out

def verified_amended_match(T,db,refs,a,fact,row,amendments):
    key=(fact["date"],T.venue(fact["course"]),str(fact["slot"][2]))
    if key not in amendments:return None
    n=T.V.n(a["horse"])
    rid,outcome,_=row
    proofs=[]
    for e,r,old,exp in amendments[key]:
        published=[h for h in r["runners"] if T.V.n(h["horse"])==n]
        if len(published)!=1 or not Identity.pedigree_key(published[0]) or not Identity.exact(a,published[0]):continue
        if tuple(fact["outcome"])!=old.get(n) or tuple(outcome)!=exp.get(n):continue
        if not T.eligible_ref(refs.get(rid)):continue
        with sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro",uri=True) as c:
            full=T.get_full(c,rid)
            if not full:continue
            race,runs=full
            if race[1]!=key[0] or T.venue(race[2])!=key[1]:continue
            starters=[x for x in runs if T.V.st(x)[0]!="NR"]
            if len(starters)!=len(exp) or {T.V.n(x[3]):T.V.st(x) for x in starters}!=exp:continue
            if not any(T.V.n(x[3])==n and Identity.exact(a,T.V.aid(x)) for x in starters):continue
        proofs.append({"date":fact["date"],"course":fact["course"],"source_race_id":key[2],"original_outcome":fact["outcome"],"official_outcome":outcome,"evidence_sha256":T.digest(e),"race_id":rid})
    # Multiple documents are fine only when the reviewed official result is identical.
    if not proofs:return None
    if len({(tuple(p["original_outcome"]),tuple(p["official_outcome"]),p["race_id"]) for p in proofs})!=1:return None
    return proofs[0]

def verified_declaration_shadow(T,db,refs,a,fact,rows,evidence):
    """Distinguish a retained pre-race declaration from a real career start.

    The raw rows remain intact for provenance. Only the exact reviewed
    duplicate reference, whose runner has no result, can be excluded from
    the career comparison after proving the independent complete final field.
    No completed outcome, unknown field, or distinct race is suppressed.
    """
    if len(rows)!=2:return None
    key=(fact["date"],T.venue(fact["course"]),str(fact["slot"][2]))
    n=T.V.n(a["horse"])
    for e,r,shadow in evidence:
        if (e["date"],T.venue(r["course"]),str(e.get("source_race_id")))!=key:continue
        if str(shadow.get("horse_id"))!=str(a["horse_id"]) or not Identity.pedigree_key(shadow) or not Identity.exact(a,shadow):continue
        exp=T.states(r["runners"])
        if tuple(fact["outcome"])!=exp.get(n):continue
        final=[x for x in rows if str(refs.get(x[0],{}).get("source_race_id"))==key[2] and tuple(x[1])==exp[n]]
        stale=[x for x in rows if str(refs.get(x[0],{}).get("source_race_id"))==str(shadow["declaration_source_race_id"]) and tuple(x[1])==("UNKNOWN",None)]
        if len(final)!=1 or len(stale)!=1 or final[0][0]==stale[0][0]:continue
        fref,sref=refs[final[0][0]],refs[stale[0][0]]
        if not T.eligible_ref(fref) or not T.eligible_ref(sref):continue
        if T.V.n(fref.get("race_name"))!=T.V.n(sref.get("race_name")):continue
        with sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro",uri=True) as c:
            fr=T.get_full(c,final[0][0]);sr=T.get_full(c,stale[0][0])
        if not fr or not sr:continue
        race,rr=fr;oldrace,old=sr
        if any(x[1]!=key[0] or T.venue(x[2])!=key[1] for x in (race,oldrace)):continue
        starters=[x for x in rr if T.V.st(x)[0]!="NR"]
        if len(starters)!=len(exp) or {T.V.n(x[3]):T.V.st(x) for x in starters}!=exp:continue
        if not T.valid_field((race,starters,fref["race_name"],key[2])):continue
        if sum(Identity.exact(a,T.V.aid(x)) for x in starters)!=1:continue
        placeholder=[x for x in old if Identity.exact(a,T.V.aid(x))]
        if len(placeholder)!=1 or T.V.st(placeholder[0])!=("UNKNOWN",None) or placeholder[0][7] is not None or not T.blank(placeholder[0][2]):continue
        if str(placeholder[0][8] or "").strip() not in ("","-"):continue
        proof={"date":key[0],"course":fact["course"],"horse":a["horse"],"horse_id":str(a["horse_id"]),"final_race_id":final[0][0],"retained_declaration_race_id":stale[0][0],"evidence_sha256":T.digest(e),"status":"VERIFIED_NON_RESULT_DECLARATION_SHADOW"}
        print("MONTHLY_DECLARATION_SHADOW_VERIFIED",json.dumps(proof),flush=True)
        return final[0],proof
    return None

def reviewed_declaration_shadows(T,cutoff):
    from scripts import recovery_validation_worklist as W
    out=[]
    for p in sorted(T.DATA.glob("stage*-evidence-????-??-??.json")):
        doc=T.read(p,{})
        if doc.get("schema")!="stage239-evidence-v1":continue
        for e in doc.get("fields",[]):
            shadow=e.get("reviewed_declaration_shadow")
            if not isinstance(shadow,dict) or not shadow.get("declaration_source_race_id") or not e.get("source_race_id") or e.get("date","")>=cutoff or not W.complete_field(e):continue
            if str(shadow["declaration_source_race_id"])==str(e["source_race_id"]):continue
            try:r=T.external_field(e)
            except (AssertionError,ValueError,TypeError,KeyError):continue
            out.append((e,r,shadow))
    return out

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
    report=[];amendments=None;shadow_evidence=None
    for a in active:
        hid=str(a["horse_id"]);missing=[];conflicts=[];rich=[];matched=0;official_amendments=[];verified_shadows=[]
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
            if len(rows)!=1:
                if shadow_evidence is None:shadow_evidence=reviewed_declaration_shadows(T,cutoff)
                resolved=verified_declaration_shadow(T,db,refs,a,fact,rows,shadow_evidence)
                if resolved:
                    chosen,proof=resolved;rows=[chosen];verified_shadows.append(proof)
                else:
                    conflicts.append({**info,"reason":"EXISTING_FIELD_OR_OUTCOME_CONFLICT"});continue
            if rows[0][1]!=fact["outcome"]:
                if amendments is None:amendments=verified_amendments(T,cutoff)
                proof=verified_amended_match(T,db,refs,a,fact,rows[0],amendments)
                if not proof:
                    conflicts.append({**info,"reason":"EXISTING_FIELD_OR_OUTCOME_CONFLICT"});continue
                official_amendments.append(proof)
                print("MONTHLY_OFFICIAL_AMENDMENT_VERIFIED",json.dumps({"horse":a["horse"],**proof}),flush=True)
            matched+=1
            fields=[k for k,v in fact["features"].items() if v and not rows[0][2][k]]
            if fields:rich.append({**info,"fields":fields})
        report.append({"horse":a["horse"],"horse_id":hid,"race_id":a["race_id"],
            "source_starts":len(source),"matched_starts":matched,"missing_starts":missing,"conflicts":conflicts,
            "richer_source_fields":rich,"verified_official_amendments":official_amendments,"verified_declaration_shadows":verified_shadows,"unresolved_identity_or_scope_rows":index["uncertain"].get(hid,0),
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
