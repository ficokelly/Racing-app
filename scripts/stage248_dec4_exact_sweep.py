#!/usr/bin/env python3
"""Dec 4 exact horse/date recovery sweep: one restored encrypted checkpoint.
Do not score, promote HPR, certify missing evidence, or write production feeds."""
from scripts import stage248_form_hpr as R
import collections as C
import datetime as D
import json, os, sqlite3, subprocess, time
T=R.T
W,DB,OUT,DATA=R.W,R.DB,R.OUT,R.DATA
TARGET,PREV=R.TARGET,R.PREV
assert TARGET=="2026-12-04"
# Recovery-only provider synonym: RR/RTR are refused to race, not a non-runner.
T.S.M.TERMINAL.update({"rr":"REF","rtr":"REF","refusedtorace":"REF"})
assert T.S.state({"position":"RR"}) == ("REF",None)


def monday_public_repairs(doc,active,remaining):
    """Port Monday Stage246E: verified result + pinned pre-off identity, direct merge.
    Use no generic source repair, no full Kaggle scan, and never guess identities."""
    import hashlib
    from zoneinfo import ZoneInfo
    V,E,A,S,I=T.V,T.E,T.A,T.S,T.I
    wanted={(str(x["horse_id"]),x["expected"]) for rows in remaining.values() for x in rows}
    cards={str(x["horse_id"]):x for x in active}
    actions=[];held=[];snapshots={};commit_lists={}
    repo=os.environ["GITHUB_REPOSITORY"]
    def gh(args):
        return json.loads(subprocess.check_output(["gh","api",*args],text=True,timeout=60))
    for evidence in doc["fields"]:
        day=evidence["date"];res=T.external_field(evidence);course=res["course"]
        rr={V.n(h["horse"]):h for h in res["runners"]}
        st=T.states(res["runners"])
        focus=[cards[hid] for hid,d in wanted if d==day and hid in cards and V.n(cards[hid]["horse"]) in st]
        if not focus:continue
        detail={"date":day,"course":course,"off":res["race_time"],"horses":[{"horse_id":h["horse_id"],"horse":h["horse"]} for h in focus],"sources":evidence["sources"]}
        try:
            assert T.rank_complete(st) and T.source_urls(evidence)
            clock=T.off(res);assert clock is not None
            cutoff=D.datetime.combine(D.date.fromisoformat(day),D.time(clock//60,clock%60),ZoneInfo("Europe/Dublin"))
            archive=T.read(DATA/"racing-results"/(day+".json"),{}).get("results",[])
            pin=evidence.get("pinned_archive")
            if pin:
                # The public result was checked against BOTH the current
                # repository archive and Stage178 settlement before queueing.
                # Independently re-read the immutable archive and exact
                # declaration/settlement here. No name-only or ambiguous merge.
                assert pin["path"]=="data/racing-results/"+day+".json"
                assert len(pin["commit"])==40
                def unique_outcomes(rows):
                    out={}
                    for h in rows:
                        k=V.n(h["horse"]);v=S.state(h)
                        if v[0]=="NR":continue
                        if k in out:
                            assert pin.get("allow_exact_duplicate_rows") and out[k]==v,"DUPLICATE_ARCHIVE_OUTCOME_CONFLICT"
                        out[k]=v
                    return out
                def exact_archive(rows):
                    out=[]
                    for x in rows:
                        if x.get("status")!="final" or A.keycourse(x.get("course"))!=A.keycourse(course) or T.off(x)!=clock:continue
                        if pin.get("race_id") and x.get("race_id")!=pin["race_id"]:continue
                        if unique_outcomes(x["runners"])==st:out.append(x)
                    assert len(out)==1,"NO_UNIQUE_PINNED_FULL_ARCHIVE"
                    return out[0]
                pinned=gh(["-H","Accept: application/vnd.github.raw+json","repos/"+repo+"/contents/"+pin["path"]+"?ref="+pin["commit"]])
                actual=exact_archive(archive)
                assert V.digest(actual)==V.digest(exact_archive(pinned["results"])),"PINNED_ARCHIVE_FIELD_CHANGED"
                identity=evidence["pinned_identity"]
                ledger=T.read(DATA/"stage178-history-evidence"/(day+".json"),{})
                ee=[x for x in ledger.get("races",[]) if x.get("source_commit")==identity["commit"] and x.get("source_asof")==identity["source_asof"] and x.get("key")==[day,A.keycourse(course),res["race_time"]] and all(h.get("race_id")==identity["race_id"] for h in x.get("declared_field",[]))]
                assert len(ee)==1 and T.states(ee[0]["settlement"]["starters"])==st,"PINNED_SETTLEMENT_MISMATCH"
                oldst=unique_outcomes(actual["runners"])
            else:
                matches=[x for x in archive if T.S.trusted(x) and A.keycourse(x.get("course"))==A.keycourse(course) and T.off(x)==clock and set(T.states(x["runners"]))==set(st)]
                assert len(matches)==1,"NO_UNIQUE_ARCHIVED_FINAL_FIELD"
                actual=matches[0];oldst=T.states(actual["runners"])
            reviewed_unknown={V.n(n) for n in evidence.get("archive_unknown_finish_verified",[])}
            from urllib.parse import urlparse
            if reviewed_unknown:
                assert len({urlparse(u).hostname.removeprefix("www.").removeprefix("m.") for u in evidence["sources"]})>=2,"TWO_SOURCES_REQUIRED_FOR_MISSING_FINISH"
            assert all(v==st[k] or (v[0]=="UNKNOWN" and (st[k][1] is None or k in reviewed_unknown)) for k,v in oldst.items()),"ARCHIVED_OUTCOME_CONFLICT"
            options=[]
            def consider(field,stamp,proof):
                try:
                    if D.datetime.fromisoformat(str(stamp).replace("Z","+00:00"))>=cutoff:return
                except (TypeError,ValueError):return
                by={V.n(h["horse"]):h for h in field if V.n(h["horse"]) in st}
                if len(by)!=sum(V.n(h["horse"]) in st for h in field) or set(by)!=set(st):return
                if not all(h.get("horse_id") and h.get("sire") and h.get("dam") and h.get("race_id") for h in by.values()):return
                if len({h["horse_id"] for h in by.values()})!=len(by) or len({h["race_id"] for h in by.values()})!=1:return
                if any(not E.exact(card,by[V.n(card["horse"])]) or card["horse_id"]!=by[V.n(card["horse"])]["horse_id"] or E.parent(card["sire"])!=E.parent(by[V.n(card["horse"])]["sire"]) or E.parent(card["dam"])!=E.parent(by[V.n(card["horse"])]["dam"]) for card in focus):return
                options.append((by,proof))
            def from_snapshot(doc,proof):
                by=C.defaultdict(list)
                for h in doc.get("runners",[]):
                    if h.get("date")==day and A.keycourse(h.get("course"))==A.keycourse(course) and T.off(h)==clock:by[h.get("race_id")].append(h)
                for field in by.values():consider(field,doc.get("collected_at"),{**proof,"source_sha256":V.digest(field)})
            local=T.read(DATA/"stage178-history-evidence"/(day+".json"),{})
            for e in local.get("races",[]):
                k=e.get("key",[])
                if len(k)==3 and k[0]==day and A.keycourse(k[1])==A.keycourse(course) and T.off({"race_time":k[2]})==clock and e.get("source_commit"):
                    consider(e.get("declared_field",[]),e.get("source_asof"),{"type":"pinned_stage178","commit":e["source_commit"],"source_sha256":V.digest(e)})
            # Only these independently reviewed historical final fields may
            # supply identities when their pre-off snapshots are unavailable.
            # Their immutable archived results precede today's target; no
            # current-race outcome or guessed identity is admitted.
            if not options and evidence.get("pinned_final_identity"):
                pin=evidence["pinned_final_identity"]
                assert (day,pin["race_id"]) in {("2026-10-13","rac_32300865194"),("2026-10-11","rac_32300594014")}
                assert day<TARGET and len(pin["commit"])==40
                assert len({urlparse(u).hostname.removeprefix("www.") for u in evidence["sources"]})>=2
                pdoc=gh(["-H","Accept: application/vnd.github.raw+json","repos/"+repo+"/contents/data/racing-results/"+day+".json?ref="+pin["commit"]])
                records=[x for x in pdoc["results"] if x.get("race_id")==pin["race_id"] and T.S.trusted(x) and T.off(x)==clock and T.venue(x["course"])==T.venue(course)]
                assert len(records)==1 and V.digest(records[0])==V.digest(actual),"PINNED_FINAL_FIELD_CHANGED"
                archived=records[0]
                field=[dict(h,race_id=pin["race_id"]) for h in archived["runners"] if S.state(h)[0]!="NR"]
                assert T.states(field)==st and len(field)==len(st),"FINAL_FIELD_OUTCOME_CONFLICT"
                by={V.n(h["horse"]):h for h in field}
                assert len(by)==len(st) and all(h.get("horse_id") and h.get("sire") and h.get("dam") for h in field)
                assert len({h["horse_id"] for h in field})==len(field)
                index=T.read(DB/"stage248-monthly-source-index.json",{})
                assert index.get("version")==135 and index.get("cutoff")==PREV
                for card in focus:
                    h=by[V.n(card["horse"])]
                    assert E.exact(card,h) and not V.conflict(card,h) and card["horse_id"]==h["horse_id"]
                    assert all(E.parent(card[k])==E.parent(h[k]) for k in ("sire","dam"))
                    facts=[f for variants in index["events"].get(card["horse_id"],{}).values() if len(variants)==1 for f in variants.values() if f["date"]==day and T.venue(f["course"])==T.venue(course)]
                    assert len(facts)==1 and facts[0]["outcome"]==list(st[V.n(card["horse"])]),"MONTHLY_SLOT_OR_OUTCOME_CONFLICT"
                options.append((by,{"type":"pinned_final_archive_exact_identity","commit":pin["commit"],"source_sha256":V.digest(archived)}))
            if not options:
                key=cutoff.isoformat()
                if key not in commit_lists:
                    commit_lists[key]=gh(["--method","GET","repos/"+repo+"/commits","-f","path=data/racecards.json","-f","until="+cutoff.isoformat(),"-f","since="+(cutoff-D.timedelta(days=3)).isoformat(),"-F","per_page=100"])
                for c in commit_lists[key]:
                    sha=c["sha"]
                    if sha not in snapshots:
                        try:snapshots[sha]=gh(["-H","Accept: application/vnd.github.raw+json","repos/"+repo+"/contents/data/racecards.json?ref="+sha])
                        except (subprocess.SubprocessError,ValueError):continue
                    from_snapshot(snapshots[sha],{"type":"pinned_preoff_git","commit":sha})
                    if options:break
            assert options,"NO_EXACT_PREOFF_IDENTITY_FIELD"
            signatures={V.digest(sorted((k,h["horse_id"],E.parent(h["sire"]),E.parent(h["dam"])) for k,h in by.items())) for by,_ in options}
            assert len(signatures)==1,"AMBIGUOUS_IDENTITY_FIELDS"
            by,proof=options[0];raw=next(iter(by.values()))["race_id"]
            rid="stage248-dec4-public:"+day+":"+hashlib.sha256(raw.encode()).hexdigest()[:24]
            # Monday used publicly confirmed final fields, not guessed declaration values.
            runs=[]
            for name,(status,pos) in st.items():
                h=by[name];p=rr[name];hid=h["horse_id"]
                assert all(p.get(k) for k in ("trainer","jockey","lbs","sp")),"MISSING_PUBLIC_RUNNER_METADATA"
                price=S.M.sp_decimal(p["sp"]);assert price is not None
                runs.append([rid,"id:"+hid,hid,h["horse"],I.normname(h["horse"]),h.get("country"),None,pos,status,p["trainer"],p["jockey"],p.get("ofr"),p["lbs"],price,p.get("draw"),I.number(h.get("age")),h.get("sex"),h["sire"],h["dam"],None,None,None,None])
            race=[rid,day,course,res["type"],res["surface"],res["distance_f"],res["going"],res.get("class"),"STAGE248_PUBLIC_CORROBORATED"]
            data=(race,sorted(runs,key=lambda x:x[1]),res["race_name"],raw)
            assert T.valid_field(data),"INVALID_RECONSTRUCTED_FIELD"
            for v in T.VIEWS:
                db=DB/v/"candidate.sqlite";ref=DB/v/"candidate-reference.csv"
                if doc.get("batch_method")=="existing_exact_reference":
                    status=existing_reference_repair(db,ref,data,detail,evidence)
                else:
                    status=T.merge_field(db,ref,data)
                actions.append({**detail,"view":v,"route":"MONDAY_STAGE246E_DIRECT_PUBLIC_FIELD","race_id":rid,"source_race_id":raw,"status":status,"archive_sha256":V.digest(actual),"identity_proof":proof,"candidate_sha256":V.digest(data)})
            print("STAGE248_MONDAY_DIRECT_FIELD",json.dumps(actions[-len(T.VIEWS):],default=str),flush=True)
        except (AssertionError,KeyError,TypeError,ValueError,OSError,RuntimeError,subprocess.SubprocessError) as e:
            held.append({**detail,"reason":str(e)[:250],"error":type(e).__name__})
            print("STAGE248_MONDAY_DIRECT_HELD",json.dumps(held[-1]),flush=True)
    return actions,held



def existing_reference_repair(db,ref,data,detail,evidence):
    # Monday B/C: exact full existing field, never insert a duplicate or overwrite
    # a nonempty contradictory outcome. Repair missing/unclassified Rules reference
    # only if independently confirmed as a Rules race and identity is exact.
    import csv
    race,runs,title,raw=data
    wanted={T.V.n(x[3]):x for x in runs}
    states={k:T.V.st(x) for k,x in wanted.items()}
    with sqlite3.connect(db) as c:
        matches=[]
        for rid,course in c.execute("select id,course from historical_races where race_date=?",(race[1],)):
            if T.venue(course)!=T.venue(race[2]):continue
            rr,uu=T.get_full(c,rid)
            by={T.V.n(x[3]):x for x in uu if T.V.st(x)[0]!="NR"}
            if len(by)!=sum(T.V.st(x)[0]!="NR" for x in uu) or set(by)!=set(wanted):continue
            if any(T.V.st(x)!=states[k] or not T.E.exact(T.V.aid(x),T.V.aid(wanted[k])) or T.V.conflict(T.V.aid(x),T.V.aid(wanted[k])) for k,x in by.items()):continue
            matches.append((rid,rr,by))
        if len(matches)!=1:
            print("STAGE248_EXACT_EXISTING_MATCH_HELD",json.dumps({"view":db.parent.name,"count":len(matches),"detail":detail}),flush=True)
            return "HELD_NO_UNIQUE_EXACT_EXISTING_FIELD"
        rid,old,by=matches[0]
        oldref=T.refmap(ref).get(rid)
        diff={str(i):{"old":old[i],"verified":race[i]} for i in range(3,8) if str(old[i])!=str(race[i])}
        print("STAGE248_EXISTING_FIELD_DIFFERENCES",json.dumps({"view":db.parent.name,"race_id":rid,"differences":diff,"reference":oldref},default=str),flush=True)
        if T.V.n(old[3]).lower()!=T.V.n(race[3]).lower() or T.R.region(old[2])!="GB":
            return "HELD_EXISTING_RACE_TYPE_OR_REGION_CONFLICT"
        if oldref and (oldref.get("date") not in ("",None,race[1]) or (oldref.get("course") and T.venue(oldref["course"])!=T.venue(race[2])) or "pointtopoint" in T.V.n(oldref.get("race_name")).lower() or oldref.get("region_scope","").upper() not in ("","GB","UNKNOWN","UNCLASSIFIED")):
            return "HELD_EXISTING_REFERENCE_CONFLICT"
        # Preserve nonblank historical metadata; differing representation of the
        # verified conditions does not prevent adding the missing Rules reference.
        if oldref and T.eligible_ref(oldref):return "HELD_REFERENCE_ALREADY_ELIGIBLE_REVIEW_METADATA"
        entry={"stage2_race_id":rid,"date":race[1],"course":old[2],"race_type":old[3],"race_name":title,"region_scope":"GB","source_race_id":raw}
        if not oldref:
            fields,_=T.V.refs(ref);T.V.write_refs(ref,fields,[entry])
        else:
            tmp=ref.with_suffix(".tmp")
            with ref.open(encoding="utf-8-sig",newline="") as f,tmp.open("w",encoding="utf8",newline="") as o:
                rd=csv.DictReader(f);wr=csv.DictWriter(o,fieldnames=rd.fieldnames);wr.writeheader()
                for row in rd:
                    if row["stage2_race_id"]==rid:
                        row["region_scope"]="GB"
                        for k in ("race_name","source_race_id"):
                            if not row.get(k):row[k]=entry[k]
                    wr.writerow(row)
            tmp.replace(ref)
        assert T.eligible_ref(T.refmap(ref)[rid])
        assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
        return "VERIFIED_EXISTING_RULES_REFERENCE"

def sweep(m,ev,active,ov):
    doc=T.read(DATA/("stage248-evidence-"+TARGET+".json"),{})
    assert doc["target"]==TARGET and doc["repair_method"]=="stage246e_public_full_field_preoff_identity"
    progress=T.read(DB/"stage248-dec4-sweep-progress.json",{})
    completed=set(progress.get("completed_queue_ids",[]))
    queue=doc.get("queue",[])
    assert len({q["id"] for q in queue})==len(queue),"DUPLICATE_QUEUE_ID"
    batch=next((q for q in queue if q["id"] not in completed),None)
    assert batch,"NO_NEW_VERIFIED_BATCH"
    doc["batch_method"]=batch["method"]
    pairs={tuple(x) for x in batch["pairs"]}
    doc["verified_pairs"]=batch["pairs"]
    print("STAGE248_VERIFIED_QUEUE_BATCH",json.dumps(batch),flush=True)
    assert pairs,"EMPTY_BATCH"
    invalid=[{"date":e.get("date"),"course":e.get("result",{}).get("course"),"sources":e.get("sources",[])} for e in doc["fields"] if not T.source_urls(e) or e.get("verified_by")!="external_review"]
    assert not invalid,("INVALID_EVIDENCE_SOURCE",invalid)
    cards=[h for h in active if str(h["horse_id"]) in {hid for hid,d in pairs}]
    index=T.read(DB/"stage248-monthly-source-index.json",{})
    assert index.get("version")==135 and index.get("cutoff")==PREV
    def audit(review_ev=ev):
        rr=R.reviews(cards,[o for o in ov if str(o["horse_id"]) in {str(h["horse_id"]) for h in cards}],review_ev)
        mm=R.monthly_compare(cards,index)
        pending={v:[] for v in T.VIEWS}
        for v in T.VIEWS:
            byid={str(x["horse_id"]):x for x in rr[v]}
            seen=set()
            for x in R.monthly_tasks(rr,mm)[v]:
                k=(str(x["horse_id"]),x.get("expected"))
                if k in pairs and R.gap(x) and k not in seen:
                    pending[v].append(x);seen.add(k)
        return pending,rr,mm
    scope_case=batch["method"]=="scope_review"
    before_ev={**ev,"scope":[x for x in ev.get("scope",[]) if (str(x["horse_id"]),x.get("date")) not in pairs]} if scope_case else ev
    debut_case=batch["method"]=="debut_review"
    if debut_case:
        before_ev={**ev,"scope":[x for x in ev.get("scope",[]) if (str(x["horse_id"]),None) not in pairs or x.get("classification")!="VERIFIED_DEBUTANT"]}
    slot_case=batch["method"]=="scope_and_exact_slot_mirror"
    if slot_case:
        before_ev={**ev,"scope":[x for x in ev.get("scope",[]) if (str(x["horse_id"]),x.get("date")) not in pairs]}
    rules_case=batch["method"]=="rules_and_mirror"
    if rules_case:
        # Measure pre-correction coverage using the previous policy, then reinstate exact reviewed exceptions.
        old_rules=R.FRIDAY_RULES_REVIEW.copy()
        try:
            R.FRIDAY_RULES_REVIEW.clear()
            before,rr,mm=audit(before_ev)
        finally:R.FRIDAY_RULES_REVIEW.update(old_rules)
    else:
        before,rr,mm=audit(before_ev)
    T.dump(OUT/"targeted-before.json",before)
    print("STAGE248_TARGETED_BEFORE",json.dumps({v:len(x) for v,x in before.items()}),flush=True)
    key=T.digest({"method":doc["repair_method"],"fields":doc["fields"],"pairs":sorted(pairs)})
    # A changed implementation permits one new attempt; later identical evidence cannot loop.
    progress=T.read(DB/"stage248-dec4-sweep-progress.json",{})
    key=T.digest({"evidence":key,"batch_id":batch["id"],"batch_method":batch["method"],"implementation":"monday-lightweight-v2"})
    if progress.get("last_lightweight_repair_key")==key:
        actions=[];held=[{"reason":"UNCHANGED_EVIDENCE_PREVIOUSLY_ATTEMPTED"}]
    else:
        if batch["method"]=="aw_final_exact_records":
            import re,csv
            actions=[];held=[];quarantine=[]
            card_by={str(h["horse_id"]):h for h in cards}
            def name(x):
                return T.V.n(re.sub(r"\s*(?:\((?:GB|IRE|FR|USA|GER|AUS|NZ|IT|ITY|JPN|BRZ|SAF|CAN|GR)\)|\s+(?:GB|IRE|FR|USA|GER|AUS|NZ|IT|ITY|JPN|BRZ|SAF|CAN|GR))\s*$","",str(x or ""),flags=re.I))
            for v in T.VIEWS:
                db=DB/v/"candidate.sqlite";ref=DB/v/"candidate-reference.csv";refs=T.refmap(ref)
                p=batch["no_release"];h=card_by.get(p["horse_id"])
                if h:
                    try:
                        with sqlite3.connect(db) as c:
                            full=T.get_full(c,p["race_id"])
                            assert full is not None,"NO_RELEASE_FIELD_ABSENT"
                            print("FRIDAY_NO_RELEASE_FIELD",json.dumps({"view":v,"race":full[0],"reference":refs.get(p["race_id"]),"rows":[{"identity":T.V.aid(u),"state":T.V.st(u),"trainer":u[9],"jockey":u[10]} for u in full[1]]},default=str),flush=True)
                            assert full[0][1]==p["date"] and T.venue(full[0][2])==T.venue("Stratford") and T.eligible_ref(refs.get(p["race_id"])),"NO_RELEASE_FIELD_SCOPE"
                            expected={name(x):("FINISHED",i) for i,x in enumerate(["Africa Charm","Stardrop","No Release","Battle Stride"],1)}
                            expected.update({name(x):("PU",None) for x in ("Pistrucci","Jet Packer")})
                            assert {name(u[3]):T.V.st(u) for u in full[1] if T.V.st(u)[0]!="NR"}==expected,"NO_RELEASE_FIELD_OUTCOME_CONFLICT"
                            hit=[u for u in full[1] if name(u[3])==name(h["horse"])]
                            assert len(hit)==1,"NO_RELEASE_ROW_NOT_UNIQUE"
                            u=hit[0]
                            assert all(name(h[k])==name(p[k]) for k in ("sire","dam")) and T.source_urls(p),"NO_RELEASE_PEDIGREE_EVIDENCE"
                            assert name(u[10])==name("Kielan Woods"),"NO_RELEASE_JOCKEY_CONFLICT"
                            assert all(not u[i] or name(u[i])==name(h[k]) for i,k in ((17,"sire"),(18,"dam"))),"NO_RELEASE_SUBSTANTIVE_PEDIGREE"
                            assert not u[2] or u[2]==h["horse_id"],"NO_RELEASE_ID_CONFLICT"
                            assert not any(x[1]!=u[1] and x[2]==h["horse_id"] for x in full[1])
                            c.execute("update historical_runs set horse_name=?,horse_name_norm=?,sire=?,dam=?,horse_source_id=? where race_id=? and runner_key=?",(h["horse"],T.I.normname(h["horse"]),h["sire"],h["dam"],h["horse_id"],p["race_id"],u[1]))
                            assert c.execute("pragma quick_check").fetchone()==("ok",)
                        actions.append({"view":v,"date":p["date"],"horses":[{"horse_id":h["horse_id"],"horse":h["horse"]}],"status":"EXACT_EXISTING_IDENTITY_REPAIRED","sources":p["sources"]})
                    except (AssertionError,KeyError,ValueError,TypeError,OSError) as exc:held.append({"view":v,"horse_id":p["horse_id"],"reason":str(exc) or type(exc).__name__})
                for p in batch["bellewstown"]:
                    h=card_by.get(p["horse_id"])
                    if not h:continue
                    try:
                        expected={name(x):("FINISHED",i) for i,x in enumerate(p["order"],1)}
                        declared=set(expected)|{name(x) for x in p["nonrunners"]}|{name(x) for x in p.get("extra",[])}
                        assert T.source_urls(p) and name(h["horse"]) in expected
                        facts=[f for variants in index["events"].get(h["horse_id"],{}).values() if len(variants)==1 for f in variants.values() if f["date"]=="2026-09-30" and str(f["slot"][2])==p["slot"]]
                        assert len(facts)==1 and facts[0]["outcome"]==list(expected[name(h["horse"])]),"MONTHLY_SLOT_OR_OUTCOME_CONFLICT"
                        with sqlite3.connect(db) as c:
                            c.execute("pragma foreign_keys=ON")
                            candidates=[]
                            for rid,co in c.execute("select id,course from historical_races where race_date=?",("2026-09-30",)):
                                if T.venue(co)!=T.venue("Bellewstown") or not T.eligible_ref(refs.get(rid)):continue
                                full=T.get_full(c,rid)
                                if any(T.E.exact(h,T.V.aid(u)) for u in full[1]):candidates.append(full)
                            print("FRIDAY_BELLEWSTOWN_FIELDS",json.dumps({"view":v,"horse":h["horse"],"fields":[{"race":race,"reference":refs.get(race[0]),"states":[[u[3],T.V.st(u)] for u in runs]} for race,runs in candidates]},default=str),flush=True)
                            good=[(race,runs) for race,runs in candidates if {name(u[3]):T.V.st(u) for u in runs if T.V.st(u)[0]!="NR"}==expected]
                            assert len(good)==1,"NO_UNIQUE_COMPLETE_PUBLIC_RESULT"
                            gr,gu=good[0];gref=refs[gr[0]]
                            assert len({name(u[3]) for u in gu})==len(gu)
                            others=[(race,runs) for race,runs in candidates if race[0]!=gr[0]]
                            assert others,"NO_DUPLICATE_CANDIDATE"
                            # A duplicate is only removed from the candidate
                            # database if it has no actual outcomes at all,
                            # the exact same title, and only known starters/NRs.
                            # Full rows are retained inside the encrypted checkpoint.
                            for race,runs in others:
                                rid=race[0];refrow=refs[rid]
                                if p.get("duplicate_slot"):
                                    assert str(refrow.get("source_race_id"))==p["duplicate_slot"],"UNEXPECTED_DECLARATION_SOURCE_ID"
                                    assert {name(u[3]) for u in runs}==declared,"PUBLIC_DECLARATION_FIELD_MISMATCH"
                                assert name(refrow.get("race_name"))==name(gref.get("race_name")) and refrow.get("race_name"),"DUPLICATE_TITLE_CONFLICT"
                                assert all(T.V.st(u)[0] in ("UNKNOWN","NR") for u in runs),"DUPLICATE_HAS_ACTUAL_OUTCOME"
                                assert {name(u[3]) for u in runs}<=declared,"DUPLICATE_FIELD_NAMES_CONFLICT"
                                assert sum(name(u[3]) in expected for u in runs)>=2,"INSUFFICIENT_DUPLICATE_OVERLAP"
                                # Cross-check identities for each actual starter
                                # that appears in the unresulted declaration.
                                gb={name(u[3]):u for u in gu}
                                assert all(T.E.exact(T.V.aid(u),T.V.aid(gb[name(u[3])])) for u in runs if name(u[3]) in expected),"DUPLICATE_PEDIGREE_CONFLICT"
                            for race,runs in others:
                                rid=race[0]
                                quarantine.append({"view":v,"race":race,"runners":runs,"reference":refs[rid],"kept":gr[0],"sources":p["sources"]})
                                c.execute("delete from historical_runs where race_id=?",(rid,))
                                c.execute("delete from historical_races where id=?",(rid,))
                            assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
                        # Remove only references whose unresulted duplicate
                        # rows were quarantined, preserving all settled fields.
                        removed={q["race"][0] for q in quarantine if q["view"]==v}
                        with ref.open(newline="",encoding="utf-8-sig") as f:
                            rd=csv.DictReader(f);columns=rd.fieldnames;rows=list(rd)
                        assert "stage2_race_id" in columns
                        with ref.open("w",newline="",encoding="utf-8") as f:
                            wr=csv.DictWriter(f,fieldnames=columns);wr.writeheader();wr.writerows(x for x in rows if x["stage2_race_id"] not in removed)
                        actions.append({"view":v,"date":"2026-09-30","horses":[{"horse_id":h["horse_id"],"horse":h["horse"]}],"status":"UNRESULTED_DUPLICATE_QUARANTINED","kept":gr[0],"sources":p["sources"]})
                    except (AssertionError,KeyError,ValueError,TypeError,OSError,sqlite3.Error) as exc:held.append({"view":v,"horse_id":p["horse_id"],"reason":str(exc) or type(exc).__name__})
            T.dump(DB/"stage248-aw-quarantined-duplicates.json",quarantine)
            print("FRIDAY_AW_FINAL_EXACT",json.dumps({"actions":actions,"held":held,"quarantined":len(quarantine)}),flush=True)
        elif batch["method"]=="aw_short_archive":
            import re,hashlib
            actions=[];held=[]
            card_by={str(h["horse_id"]):h for h in cards}
            def parent(x):
                return T.V.n(re.sub(r"\s*(?:\((?:GB|IRE|FR|USA|GER|AUS|NZ|IT|ITY|JPN|BRZ|SAF|CAN|GR)\)|\s+(?:GB|IRE|FR|USA|GER|AUS|NZ|IT|ITY|JPN|BRZ|SAF|CAN|GR))\s*$","",str(x or ""),flags=re.I))
            for p in batch["archive_fields"]:
                day=p["date"];slot=p["slot"];hid=p["horse_id"];h=card_by.get(hid)
                if not h:continue
                try:
                    raw=(DATA/"racing-results"/(day+".json")).read_bytes()
                    assert hashlib.sha1(("blob "+str(len(raw))+"\0").encode()+raw).hexdigest()==p["blob"],"ARCHIVE_BLOB_CHANGED"
                    rr=[r for r in json.loads(raw)["results"] if r["race_id"]==p["race_id"] and T.venue(r["course"])==T.venue(p["course"])]
                    assert len(rr)==1 and day<TARGET and T.source_urls(p)
                    ar=rr[0];field=[x for x in ar["runners"] if T.S.state(x)[0]!="NR"]
                    st=T.states(field)
                    expected={T.V.n(name):("FINISHED",i) for i,name in enumerate(p["order"],1)}
                    assert st==expected and len(field)==len(st),"ARCHIVE_PUBLIC_ORDER_MISMATCH"
                    by={T.V.n(x["horse"]):x for x in field}
                    old=by[T.V.n(h["horse"])]
                    assert old["horse_id"]==hid and all(parent(h[k])==parent(old[k]) for k in ("sire","dam"))
                    facts=[f for variants in index["events"].get(hid,{}).values() if len(variants)==1 for f in variants.values() if f["date"]==day and str(f["slot"][2])==slot]
                    assert len(facts)==1 and facts[0]["outcome"]==list(st[T.V.n(h["horse"])]),"MONTHLY_SLOT_OR_OUTCOME_CONFLICT"
                    rid="stage248-aw-public:"+day+":"+slot
                    runs=[]
                    for i,name in enumerate(p["order"]):
                        x=by[T.V.n(name)];xid=x["horse_id"]
                        assert all(x.get(k) for k in ("horse_id","trainer","jockey","sire","dam","weight_lbs"))
                        sp=T.S.M.sp_decimal(p["sp"][i]);assert sp is not None
                        sire,dam=(h["sire"],h["dam"]) if xid==hid else (x["sire"],x["dam"])
                        runs.append([rid,"id:"+xid,xid,x["horse"],T.I.normname(x["horse"]),None,None,i+1,"FINISHED",x["trainer"],x["jockey"],T.V.num(x.get("or")),T.V.num(x["weight_lbs"]),sp,T.V.num(x.get("draw")),T.V.num(x.get("age")),x.get("sex"),sire,dam,None,None,None,None])
                    race=[rid,day,ar["course"],ar["type"],ar["surface"],p["distance"],ar["going"],ar.get("class"),"STAGE248_PUBLIC_CORROBORATED"]
                    data=(race,sorted(runs,key=lambda x:x[1]),ar["race_name"],slot)
                    assert T.valid_field(data),"INVALID_RECONSTRUCTED_FIELD"
                    for v in T.VIEWS:
                        if not any(str(x["horse_id"])==hid and any(str(z["source_race_id"])==slot and z["date"]==day for z in x["missing_starts"]) for x in mm[v]):continue
                        # Preserve richer existing data if the normal exact-field
                        # merge detects a previously integrated field.
                        status=T.merge_field(DB/v/"candidate.sqlite",DB/v/"candidate-reference.csv",data)
                        rec={"view":v,"date":day,"source_race_id":slot,"status":status,"horses":[{"horse_id":hid,"horse":h["horse"]}],"sources":p["sources"]}
                        actions.append(rec)
                        if status.startswith(("HELD","OVERLAP")):held.append(rec)
                except (AssertionError,KeyError,ValueError,TypeError,OSError) as exc:
                    held.append({"date":day,"source_race_id":slot,"reason":str(exc) or type(exc).__name__})
            p=batch["no_release"];h=card_by.get(p["horse_id"])
            if h:
                for v in T.VIEWS:
                    status="HELD_IDENTITY_OR_OUTCOME"
                    try:
                        assert all(parent(h[k])==parent(p[k]) for k in ("sire","dam")) and T.source_urls(p)
                        db=DB/v/"candidate.sqlite";refs=T.refmap(DB/v/"candidate-reference.csv");rid=p["race_id"]
                        with sqlite3.connect(db) as c:
                            full=T.get_full(c,rid)
                            assert full and full[0][1]==p["date"] and T.venue(full[0][2])==T.venue("Stratford") and T.eligible_ref(refs.get(rid))
                            matches=[u for u in full[1] if T.V.n(u[3])==T.V.n(h["horse"])]
                            assert len(matches)==1
                            u=matches[0]
                            print("FRIDAY_NO_RELEASE_EXISTING",json.dumps({"view":v,"identity":T.V.aid(u),"outcome":T.V.st(u),"trainer":u[9],"jockey":u[10]}),flush=True)
                            assert T.V.st(u)==("FINISHED",3) and T.V.n(u[10])==T.V.n("Kielan Woods")
                            assert T.V.n(u[9]) in (T.V.n("David Killahena & Graeme McPherson"),T.V.n("D Killahena & G McPherson"),T.V.n("Graeme McPherson"),T.V.n("G McPherson"))
                            assert all(not u[i] or parent(u[i])==parent(h[k]) for i,k in ((17,"sire"),(18,"dam")))
                            assert not any(x[1]!=u[1] and x[2]==h["horse_id"] for x in full[1])
                            c.execute("update historical_runs set sire=?,dam=?,horse_source_id=? where race_id=? and runner_key=?",(h["sire"],h["dam"],h["horse_id"],rid,u[1]))
                            assert c.execute("pragma quick_check").fetchone()==("ok",)
                            status="EXACT_EXISTING_IDENTITY_REPAIRED"
                    except (AssertionError,KeyError,ValueError,TypeError,OSError) as exc:
                        held.append({"view":v,"horse_id":p["horse_id"],"reason":str(exc) or type(exc).__name__})
                    actions.append({"view":v,"date":p["date"],"horses":[{"horse_id":p["horse_id"],"horse":h["horse"]}],"status":status})
            print("FRIDAY_AW_SHORT_ARCHIVE",json.dumps({"actions":actions,"held":held}),flush=True)
        elif batch["method"]=="aw_archive_identity":
            import re,hashlib
            actions=[];held=[]
            card_by={str(h["horse_id"]):h for h in cards}
            plan=batch["archive_fields"]
            keys={(x["date"],T.venue(x["course"]),x["slot"]) for x in plan}
            assert len(keys)==7
            source=R.retained_kaggle_source()
            assert (W/"retained-kaggle"/"verified").read_text().endswith("/135")
            groups,meta=R.jumps_source_fields(source,keys)
            # Strip only explicit country suffixes for comparison. No fuzzy
            # matching of a substantive pedigree disagreement.
            def parent(x):
                return T.V.n(re.sub(r"\s*(?:\((?:GB|IRE|FR|USA|GER|AUS|NZ|IT|JPN|BRZ|SAF|CAN)\)|\s+(?:GB|IRE|FR|USA|GER|AUS|NZ|IT|JPN|BRZ|SAF|CAN))\s*$","",str(x or ""),flags=re.I))
            for p in plan:
                day=p["date"];slot=p["slot"];course=T.venue(p["course"])
                wanted={v:{str(x["horse_id"]) for x in mm[v] if any(str(z["source_race_id"])==slot and z["date"]==day for z in x["missing_starts"])} for v in T.VIEWS}
                if not any(wanted.values()):continue
                try:
                    path=DATA/"racing-results"/(day+".json")
                    raw=path.read_bytes()
                    assert hashlib.sha1(("blob "+str(len(raw))+"\0").encode()+raw).hexdigest()==p["blob"],"ARCHIVE_BLOB_CHANGED"
                    rr=[r for r in json.loads(raw)["results"] if r["race_id"]==p["race_id"] and T.venue(r["course"])==course]
                    assert len(rr)==1 and day<TARGET and T.source_urls(p)
                    ar=rr[0]
                    field=[h for h in ar["runners"] if T.S.state(h)[0]!="NR"]
                    by={T.V.n(h["horse"]):h for h in field}
                    ast=T.states(field)
                    assert len(by)==len(field)==len(ast) and T.rank_complete(ast)
                    assert all(h.get("horse_id") and h.get("sire") and h.get("dam") for h in field) and len({h["horse_id"] for h in field})==len(field)
                    ids=[rid for rid,rows in meta.items() if (rows[0][1],T.venue(rows[0][2]),str(rows[0][10]))==(day,course,slot)]
                    assert len(ids)==1,"NONUNIQUE_V135_SLOT"
                    rid=ids[0];race,md=T.V.merge_values(meta[rid]);assert not md,"SOURCE_RACE_CONFLICT"
                    names={};runs=[]
                    for variants in groups[rid].values():
                        row,conflicts=T.V.merge_values(variants)
                        assert not conflicts,"SOURCE_ROW_CONFLICT"
                        if T.V.st(row)[0]=="NR":continue
                        name=T.V.n(row[3]);assert name not in names and name in by
                        h=by[name];assert T.V.st(row)==ast[name],"OUTCOME_CONFLICT"
                        assert all(parent(row[i])==parent(h[k]) and parent(row[i]) for i,k in ((17,"sire"),(18,"dam"))),"SUBSTANTIVE_PEDIGREE_CONFLICT"
                        assert not row[2] or str(row[2])==str(h["horse_id"]),"SOURCE_ID_CONFLICT"
                        names[name]=T.V.st(row)
                        row[1]="id:"+h["horse_id"];row[2]=h["horse_id"]
                        # Prefer existing Kaggle metrics, use the exact archive
                        # for canonical identity. Current declarations are
                        # allowed only for identity, never historical outcomes.
                        card=card_by.get(h["horse_id"])
                        if card:
                            assert T.V.n(card["horse"])==name and all(parent(card[k])==parent(h[k]) for k in ("sire","dam"))
                            row[17]=card["sire"];row[18]=card["dam"]
                        else:row[17]=h["sire"];row[18]=h["dam"]
                        runs.append(row)
                    assert names==ast,"FULL_FIELD_MISMATCH"
                    assert not race[4] or T.V.n(race[4])==T.V.n(ar["surface"]),"SURFACE_CONFLICT"
                    race[4]=ar["surface"]
                    if not race[9]:race[9]=ar["race_name"]
                    data=(race[:9],sorted(runs,key=lambda x:x[1]),race[9],slot)
                    assert T.valid_field(data),"INVALID_RECONSTRUCTED_FIELD"
                    for v in T.VIEWS:
                        if not wanted[v]:continue
                        for hid in wanted[v]:
                            h=card_by[hid]
                            facts=[f for variants in index["events"].get(hid,{}).values() if len(variants)==1 for f in variants.values() if f["date"]==day and str(f["slot"][2])==slot]
                            assert len(facts)==1 and facts[0]["outcome"]==list(ast[T.V.n(h["horse"])])
                            assert sum(T.E.exact(h,T.V.aid(u)) for u in runs)==1
                        status=T.merge_field(DB/v/"candidate.sqlite",DB/v/"candidate-reference.csv",data)
                        rec={"view":v,"date":day,"source_race_id":slot,"status":status,"horses":[{"horse_id":hid,"horse":card_by[hid]["horse"]} for hid in sorted(wanted[v])],"sources":p["sources"]}
                        actions.append(rec)
                        if status.startswith("HELD"):held.append(rec)
                except (AssertionError,KeyError,ValueError,TypeError,OSError) as exc:
                    held.append({"date":day,"source_race_id":slot,"reason":str(exc) or type(exc).__name__})
            print("FRIDAY_AW_ARCHIVE_IDENTITY",json.dumps({"actions":actions,"held":held}),flush=True)
        elif batch["method"]=="aw_exact_monthly_fields":
            assert all(h.get("course") in ("Newcastle (AW)","Dundalk (AW)") for h in cards)
            slots=set(batch["slots"])
            # Target only the seven identified historical fields. The existing
            # validated full-field merger verifies identities, outcomes and
            # metadata before any insert, and retains unresolved conflicts.
            scoped={v:[{**x,"missing_starts":[z for z in x["missing_starts"] if str(z["source_race_id"]) in slots and (str(x["horse_id"]),z["date"]) in pairs],"richer_source_fields":[]} for x in rows] for v,rows in mm.items()}
            actions=[];held=[]
            if any(x["missing_starts"] for rows in scoped.values() for x in rows):
                source=R.retained_kaggle_source()
                actions=R.jumps_monthly_merge(cards,scoped,source,135,allowed_courses={"Newcastle (AW)","Dundalk (AW)"})
                held=[x for x in actions if str(x.get("status","")).startswith(("HELD","OVERLAP"))]
            print("FRIDAY_AW_EXACT_MONTHLY",json.dumps(actions,default=str),flush=True)
        elif batch["method"]=="sandown_identity_void":
            actions=[];held=[]
            # Public result and pedigree independently checked on Irishracing
            # and Sporting Life. Only repair the exact existing PU row; never
            # overwrite a conflicting nonblank pedigree or insert a duplicate.
            h=next((x for x in cards if x["horse_id"]=="hrs_19877732"),None)
            sources=["https://www.irishracing.com/horse/Dreaming-Blue-GB/594185","https://www.irishracing.com/punchestown/raceresults/Sat-3rd-May-2025/1505","https://www.sportinglife.com/racing/profiles/horse/949474"]
            if h and T.V.n(h["horse"])==T.V.n("Dreaming Blue") and T.E.parent(h["sire"])==T.E.parent("Showcasing") and T.E.parent(h["dam"])==T.E.parent("Got To Dream"):
                for v in T.VIEWS:
                    db=DB/v/"candidate.sqlite";refs=T.refmap(DB/v/"candidate-reference.csv")
                    rid="kaggle-deltaromeo-ukie:2025-05-03:punchestown_ire:894510"
                    status="HELD_IDENTITY_OR_OUTCOME_CONFLICT"
                    with sqlite3.connect(db) as c:
                        full=T.get_full(c,rid)
                        if full and T.eligible_ref(refs.get(rid)) and full[0][1]=="2025-05-03" and T.venue(full[0][2])==T.venue("Punchestown"):
                            rows=[u for u in full[1] if T.V.n(u[3])==T.V.n(h["horse"])]
                            if len(rows)==1:
                                u=rows[0];old=T.V.aid(u)
                                print("FRIDAY_DREAMING_BLUE_IDENTITY",json.dumps({"view":v,"identity":old,"outcome":T.V.st(u),"trainer":u[9],"jockey":u[10]},default=str),flush=True)
                                # Name, date, exact field, trainer, jockey and
                                # outcome are independently corroborated.
                                # A missing parent can be restored; different
                                # existing nonblank parents must be reviewed.
                                compatible=all(not old.get(k) or T.E.parent(old[k])==T.E.parent(h[k]) or (k=="dam" and old[k]=="Got To Dream GB" and h[k]=="Got To Dream") for k in ("sire","dam"))
                                metadata=T.V.n(u[9]) in ("anthonyhoneyball","ajhoneyball","ahoneyball") and T.V.n(u[10])==T.V.n("Rex Dingle")
                                if compatible and metadata and T.V.st(u) in (("PU",None),("UNKNOWN",None)) and not any(x[1]!=u[1] and x[2]==h["horse_id"] for x in full[1]):
                                    c.execute("update historical_runs set sire=?,dam=?,horse_source_id=?,outcome=? where race_id=? and runner_key=?",(h["sire"],h["dam"],h["horse_id"],"PU",rid,u[1]))
                                    status="EXACT_EXISTING_IDENTITY_REPAIRED"
                                    assert c.execute("pragma quick_check").fetchone()==("ok",)
                    actions.append({"view":v,"date":"2025-05-03","horses":[{"horse_id":h["horse_id"],"horse":h["horse"]}],"status":status,"sources":sources})
                    if status.startswith("HELD"):held.append(actions[-1])
            else:held.append({"horse_id":"hrs_19877732","reason":"CURRENT_IDENTITY_MISMATCH"})
            print("FRIDAY_SANDOWN_REPAIRS",json.dumps(actions),flush=True)
        elif debut_case:
            actions=[];held=[]
            card_by={str(h["horse_id"]):h for h in cards}
            for hid,day in sorted(pairs):
                h=card_by.get(hid)
                es=[x for x in doc["scope"] if x.get("horse_id")==hid and x.get("classification")=="VERIFIED_DEBUTANT" and x.get("date")==TARGET]
                if not h or day is not None or len(es)!=1 or not T.source_urls(es[0]) or es[0].get("verified_by")!="external_review" or T.V.n(h["horse"])!=T.V.n(es[0]["horse"]) or any(not h.get(k) or T.E.parent(h[k])!=T.E.parent(es[0][k]) for k in ("sire","dam")) or h.get("form") not in ("",None,"-") or h.get("last_run") not in ("",None):
                    held.append({"horse_id":hid,"reason":"DEBUT_IDENTITY_OR_CARD_CONFLICT"})
                    continue
                actions.append({"horse_id":hid,"horses":[{"horse_id":hid,"horse":h["horse"]}],"status":"VERIFIED_DEBUT_EVIDENCE","sources":es[0]["sources"]})
            assert not held,("DEBUT_SCOPE_HELD",held)
            # Read-only exact checks for Kloth's two earlier eligible starts; do not auto-exclude.
            from pathlib import Path
            kdoc=T.read(DATA/"friday-debut-scope-review-2026-12-04.json",{})
            for e in kdoc.get("scope",[]):
                h=next((x for x in active if x["horse_id"]==e["horse_id"]),None)
                if not h:continue
                for v in T.VIEWS:
                    refs=T.refmap(DB/v/"candidate-reference.csv")
                    with sqlite3.connect((DB/v/"candidate.sqlite").resolve().as_uri()+"?mode=ro",uri=True) as c:
                        for day,course,pos in e["earlier_eligible_runs"]:
                            found=[]
                            for rid, in c.execute("select distinct u.race_id from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and (u.horse_source_id=? or u.horse_name_norm=?)",(day,h["horse_id"],T.I.normname(h["horse"]))):
                                race,runs=T.get_full(c,rid)
                                if T.venue(race[2])==T.venue(course) and T.eligible_ref(refs.get(rid)) and sum(T.E.exact(h,T.V.aid(u)) and not T.V.conflict(h,T.V.aid(u)) and T.V.st(u)==("FINISHED",pos) for u in runs)==1:found.append(rid)
                            print("FRIDAY_KLOTH_EARLIER",json.dumps({"view":v,"date":day,"course":course,"matching_fields":found}),flush=True)
        elif slot_case:
            actions=[];held=[]
            card_by={str(h["horse_id"]):h for h in cards}
            kloth=[x for x in doc["scope"] if x.get("horse_id")=="hrs_40312384" and x.get("date")=="2026-03-22"]
            assert len(kloth)==1 and T.source_urls(kloth[0]) and kloth[0]["earlier_rules_reviewed"] and kloth[0]["verified_by"]=="external_review"
            h=card_by[kloth[0]["horse_id"]]
            assert T.V.n(h["horse"])==T.V.n(kloth[0]["horse"]) and all(h.get(k) and T.E.parent(h[k])==T.E.parent(kloth[0][k]) for k in ("sire","dam"))
            for v in T.VIEWS:
                refs=T.refmap(DB/v/"candidate-reference.csv")
                with sqlite3.connect((DB/v/"candidate.sqlite").resolve().as_uri()+"?mode=ro",uri=True) as c:
                    for date,course,pos in [("2025-01-15","Newbury",6),("2024-11-23","Ascot",3)]:
                        ids=[]
                        for rid, in c.execute("select distinct u.race_id from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and (u.horse_source_id=? or u.horse_name_norm=?)",(date,h["horse_id"],T.I.normname(h["horse"]))):
                            race,runs=T.get_full(c,rid)
                            if T.venue(race[2])==T.venue(course) and T.eligible_ref(refs.get(rid)) and sum(T.E.exact(h,T.V.aid(u)) and not T.V.conflict(h,T.V.aid(u)) and T.V.st(u)==("FINISHED",pos) for u in runs)==1:ids.append(rid)
                        assert len(ids)==1,("KLOTH_EARLIER_START_NOT_UNIQUE",v,date,ids)
                actions.append({"view":v,"date":kloth[0]["date"],"horses":[{"horse_id":h["horse_id"],"horse":h["horse"]}],"status":"VERIFIED_FRENCH_SCOPE_EARLIER_GB_PRESERVED"})
            # Find the already verified Shared field by the exact v135 monthly slot,
            # horse identity and outcome, even when its provider reference ID differs.
            sv,dv="shared","g5-stage167"; sd=DB/sv/"candidate.sqlite"; sr=T.refmap(DB/sv/"candidate-reference.csv")
            seen={}
            with sqlite3.connect(sd.resolve().as_uri()+"?mode=ro",uri=True) as c:
                for e in batch["mirror"]:
                    hid=e["horse_id"]; day=e["date"]; h=card_by.get(hid)
                    facts=[f for variants in index["events"].get(hid,{}).values() if len(variants)==1 for f in variants.values() if f["date"]==day and str(f["slot"][2])==e["source_race_id"]]
                    status="HELD_NO_UNIQUE_MONTHLY_SOURCE_SLOT";matches=[]
                    if h and len(facts)==1:
                        fact=facts[0]
                        status="HELD_NO_UNIQUE_COMPLETE_SHARED_FIELD"
                        for rid, in c.execute("select distinct u.race_id from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and (u.horse_source_id=? or u.horse_name_norm=?)",(day,hid,T.I.normname(h["horse"]))):
                            mref=sr.get(rid)
                            if not T.eligible_ref(mref):continue
                            race,runs=T.get_full(c,rid)
                            if T.venue(race[2])!=fact["slot"][1]:continue
                            rr=[u for u in runs if T.V.st(u)[0]!="NR"]
                            hit=[u for u in rr if T.E.exact(h,T.V.aid(u)) and not T.V.conflict(h,T.V.aid(u))]
                            if len(hit)!=1 or list(T.V.st(hit[0]))!=fact["outcome"]:continue
                            data=(race,rr,mref.get("race_name"),mref.get("source_race_id"))
                            matches.append((rid,data))
                        if len(matches)==1:
                            rid,data=matches[0]
                            if not T.valid_field(data):
                                status="HELD_SHARED_FIELD_INCOMPLETE"
                            elif rid in seen:status=seen[rid]
                            else:
                                status=T.merge_field(DB/dv/"candidate.sqlite",DB/dv/"candidate-reference.csv",data);seen[rid]=status
                    action={"view":dv,"date":day,"horses":[{"horse_id":hid,"horse":h.get("horse") if h else None}],"status":status,"monthly_source_race_id":e["source_race_id"],"shared_candidates":[x[0] for x in matches]}
                    actions.append(action)
                    if status.startswith("HELD"):held.append(action)
            print("FRIDAY_EXACT_SLOT_ACTIONS",json.dumps(actions),flush=True)
        elif rules_case:
            actions=[];held=[]
            card_by={str(h["horse_id"]):h for h in cards}
            # Verify each exact reference and horse identity in the restored field.
            for e in batch["rules"]:
                hid=e["horse_id"]
                for v in T.VIEWS:
                    db=DB/v/"candidate.sqlite";ref=DB/v/"candidate-reference.csv";refs=T.refmap(ref)
                    ids=[rid for rid,x in refs.items() if str(x.get("source_race_id"))==e["source_race_id"] and x.get("date")==e["date"] and x.get("course")==e["course"]]
                    status="HELD_EXACT_RULES_IDENTITY"
                    if len(ids)==1 and hid in card_by and T.source_urls(e) and T.eligible_ref(refs[ids[0]]):
                        with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as c:
                            full=T.get_full(c,ids[0])
                            if full and sum(T.E.exact(card_by[hid],T.V.aid(u)) and not T.V.conflict(card_by[hid],T.V.aid(u)) for u in full[1])==1:
                                status="VERIFIED_RULES_ELIGIBILITY_CORRECTION"
                    actions.append({"view":v,"date":e["date"],"horses":[{"horse_id":hid,"horse":card_by.get(hid,{}).get("horse")}],"status":status,"source_race_id":e["source_race_id"]})
                    if status.startswith("HELD"):held.append({"view":v,"horse_id":hid,"reason":status})
            # Exact Shared->G5 transfers only, no source rescan or name-only merge.
            sv,dv="shared","g5-stage167"
            sd=DB/sv/"candidate.sqlite";sr=T.refmap(DB/sv/"candidate-reference.csv")
            seen=set()
            with sqlite3.connect(sd.resolve().as_uri()+"?mode=ro",uri=True) as c:
                for e in batch["mirror"]:
                    hid=e["horse_id"]
                    ids=[rid for rid,x in sr.items() if str(x.get("source_race_id"))==e["source_race_id"] and x.get("date")==e["date"] and T.eligible_ref(x)]
                    status="HELD_NO_UNIQUE_VERIFIED_SHARED_FIELD"
                    if len(ids)==1 and hid in card_by:
                        rid=ids[0];full=T.get_full(c,rid)
                        if full:
                            race,runs=full;data=(race,[u for u in runs if T.V.st(u)[0]!="NR"],sr[rid].get("race_name"),sr[rid].get("source_race_id"))
                            if T.valid_field(data) and sum(T.E.exact(card_by[hid],T.V.aid(u)) and not T.V.conflict(card_by[hid],T.V.aid(u)) for u in data[1])==1:
                                if rid in seen:status="ALREADY_TRANSFERRED_THIS_BATCH"
                                else:
                                    status=T.merge_field(DB/dv/"candidate.sqlite",DB/dv/"candidate-reference.csv",data);seen.add(rid)
                    actions.append({"view":dv,"date":e["date"],"horses":[{"horse_id":hid,"horse":card_by.get(hid,{}).get("horse")}],"status":status,"source_race_id":e["source_race_id"]})
            print("FRIDAY_RULES_AND_MIRROR_ACTIONS",json.dumps(actions),flush=True)
        elif scope_case:
            actions=[];held=[]
            for h in cards:
                es=[x for x in doc["scope"] if (str(x["horse_id"]),x["date"]) in pairs and x["horse_id"]==h["horse_id"]]
                if len(es)!=1 or not T.source_urls(es[0]) or es[0].get("verified_by")!="external_review" or not es[0].get("earlier_rules_reviewed") or T.V.n(es[0]["horse"])!=T.V.n(h["horse"]) or any(not h.get(k) or T.E.parent(h[k])!=T.E.parent(es[0][k]) for k in ("sire","dam")):
                    held.append({"horse_id":h["horse_id"],"reason":"SCOPE_IDENTITY_OR_EVIDENCE_CONFLICT"})
                else:
                    actions.append({"horse_id":h["horse_id"],"status":"VERIFIED_SCOPE_EVIDENCE","classification":es[0]["classification"],"date":es[0]["date"],"sources":es[0]["sources"]})
            assert not held,"SCOPE_IDENTITY_CONFLICT"
        else:
            actions,held=monday_public_repairs(doc,cards,before)
        progress["last_lightweight_repair_key"]=key
    after,rr2,mm2=audit()
    if batch["method"] in ("aw_exact_monthly_fields","aw_archive_identity","aw_short_archive","aw_final_exact_records"):
        aw=[h for h in active if h.get("course") in ("Newcastle (AW)","Dundalk (AW)")]
        awids={str(h["horse_id"]) for h in aw}
        ar=R.reviews(aw,[o for o in ov if str(o["horse_id"]) in awids],ev)
        am=R.monthly_compare(aw,index)
        at=R.monthly_tasks(R.monthly_gate(ar,am),am)
        summary={v:{"runners":len(aw),"gap_horses":len({x["horse_id"] for x in at[v] if R.gap(x)}),"gaps":[{"horse":x["horse"],"horse_id":x["horse_id"],"date":x.get("expected"),"status":x["status"]} for x in at[v] if R.gap(x)],"source_unresolved_horses":sum(bool(x.get("unresolved_identity_or_scope_rows")) for x in am[v])} for v in T.VIEWS}
        T.dump(OUT/"aw-final-readback.json",summary)
        print("FRIDAY_AW_READBACK",json.dumps(summary),flush=True)
    # Full jumps-only readback in the same restored checkpoint; no AW,
    # HPR or scoring changes. Apply monthly gate before counting horses.
    if batch["id"]=="friday-dreaming-blue-exact-suffix-v2":
        jumps=[h for h in active if h.get("course") in ("Exeter","Sandown","Uttoxeter")]
        jids={str(h["horse_id"]) for h in jumps}
        jr=R.reviews(jumps,[o for o in ov if str(o["horse_id"]) in jids],ev)
        jm=R.monthly_compare(jumps,index)
        gate=R.monthly_gate(jr,jm)
        jtasks=R.monthly_tasks(gate,jm)
        jreport={v:{"runners":len(jumps),"races":len({h["race_id"] for h in jumps}),"gap_horses":len({x["horse_id"] for x in jtasks[v] if R.gap(x)}),"gaps":[{"horse":x["horse"],"horse_id":x["horse_id"],"date":x.get("expected"),"status":x["status"]} for x in jtasks[v] if R.gap(x)],"source_unresolved_horses":sum(bool(x.get("unresolved_identity_or_scope_rows")) for x in jm[v])} for v in T.VIEWS}
        T.dump(OUT/"jumps-final-readback.json",jreport)
        print("FRIDAY_JUMPS_FINAL_READBACK",json.dumps(jreport),flush=True)
    report={}
    for v in T.VIEWS:
        b={(str(x["horse_id"]),x["expected"]) for x in before[v]}
        a={(str(x["horse_id"]),x["expected"]) for x in after[v]}
        report[v]={"before":len(b),"after":len(a),"cleared":sorted(b-a),"remaining":sorted(a)}
        with sqlite3.connect(DB/v/"candidate.sqlite") as c:
            assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
    T.dump(OUT/"targeted-after.json",after)
    T.dump(OUT/"monday-direct-repair.json",{"actions":actions,"held":held,"targeted":report})
    progress.setdefault("batch_results",{})[batch["id"]]={"method":batch["method"],"targeted":report,"held":held,"actions":[{"date":x.get("date"),"view":x.get("view"),"status":x.get("status"),"horses":x.get("horses")} for x in actions],"not_active":sorted({hid for hid,d in pairs}-{str(h["horse_id"]) for h in cards})}
    completed.add(batch["id"])
    progress["completed_queue_ids"]=sorted(completed)
    T.dump(DB/"stage248-dec4-sweep-progress.json",progress)
    print("STAGE248_TARGETED_RESULT",json.dumps({"targeted":report,"actions":actions,"held":held},default=str),flush=True)
    views={}
    for v in T.VIEWS:
        db=DB/v/"candidate.sqlite";ref=DB/v/"candidate-reference.csv"
        with sqlite3.connect(db) as c:
            d,n=c.execute("select max(race_date),count(*) from historical_races").fetchone()
            nr=c.execute("select count(*) from historical_runs").fetchone()[0]
            assert d<TARGET
        views[v]={"through":d,"races":n,"runners":nr,"database_sha256":T.sha(db),"reference_sha256":T.sha(ref)}
    new={**m,"target_exclusive":TARGET,"views":views,"candidate_hpr_sha256":T.sha(R.CAND) if R.CAND.is_file() else None,"monday_census_sha256":None,"monday_final_sha256":None,"production_changed":False}
    T.dump(DB/"manifest.json",new);T.dump(OUT/"checkpoint-manifest.json",new)
    state={"target":TARGET,"result_day":PREV,"status":"TARGETED_PUBLIC_FIELD_REPAIR_CANDIDATE","scope":"TARGETED_ONLY_FULL_CENSUS_REQUIRED","targeted":report,"form_gaps_current":False,"score_ready":False,"production_changed":False,"queue_batch":batch["id"],"chain_next":any(q["id"] not in completed for q in queue),"remaining_queue":[q["id"] for q in queue if q["id"] not in completed],"hpr":{"status":"BLOCKED_PENDING_FULL_FORM_AND_INTAKE_AUDIT"}}
    T.dump(OUT/"state.json",state);T.dump(DB/"stage248-state.json",state)

if __name__=="__main__":
    R.tomorrow_targeted_batch=sweep
    R.main()
