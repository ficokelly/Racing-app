"""One bounded exact external-review pass; reuse Stage248's successful Sunday route.
No provider retry, no invented ID or pedigree, no bypass of complete-field gates.
"""
import json
from collections import defaultdict
from scripts import horse_identity_policy as Identity

# Reuse the pinned-declaration identity method from Stage248's successful
# 3 December recovery. These commits predate the relevant race off-times.
PINNED_CARDS={
 "2026-10-15":"2d15557f8e13ca9048799364b35ed7e840b8728f",
 "2026-10-22":"164d73a03f3554fb9e06bb41875cebe862e9f8fe",
 "2026-11-02":"77c6b4f598793e862d926e858a5653c32e1fbd31",
 "2026-11-04":"28dfa6aafdba19f04d62df01eb69d8a0b0efa491",
 "2026-11-07":"c480ca9b0c4f48332458e9b409215fb5b353b316",
 "2026-11-21":"b3dd9cbae6384096be4efe47b1e4dfcfc05ad908",
 "2026-11-22":"61d0aaf88d7ccc31b45f006ca2bee98206e12323",
 "2026-11-23":"465cfa457ba85e033cb9bf2a5540002d2c363e03",
}

def pinned_cards(R, evidence, groups, meta, known):
    import datetime as D, os, subprocess
    from zoneinfo import ZoneInfo
    T=R.T
    snapshots={};reports=[]
    for e,r,ids in evidence:
        d=r["date"];commit=PINNED_CARDS.get(d)
        commits=[commit] if commit else []
        # Tuesday opt-in: discover immutable pre-off snapshots for unfamiliar
        # dates using the repository's existing racecard history, never an
        # arbitrary current card. Known successful pins take precedence.
        if not commits and os.environ.get("STAGE250_DISCOVER_PINS")=="1":
            try:
                clock=D.datetime.fromisoformat(d+"T"+str(r["race_time"])[:5]).replace(tzinfo=ZoneInfo("Europe/London"))
                end=clock.astimezone(D.timezone.utc).isoformat()
                start=(clock-D.timedelta(days=2)).astimezone(D.timezone.utc).isoformat()
                raw=subprocess.check_output(["gh","api","--method","GET","repos/"+os.environ["GITHUB_REPOSITORY"]+"/commits",
                    "-f","path=data/racecards.json","-f","sha=main","-f","since="+start,"-f","until="+end,"-f","per_page=5"],text=True,timeout=45)
                commits=[x["sha"] for x in json.loads(raw) if x.get("sha")]
            except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
                reports.append({"date":d,"status":"SNAPSHOT_DISCOVERY_HELD","error":type(exc).__name__})
        exp=T.states(r["runners"]);matches=[]
        for commit in commits:
            if commit not in snapshots:
                try:
                    raw=subprocess.check_output(["gh","api","-H","Accept: application/vnd.github.raw+json",
                        "repos/"+os.environ["GITHUB_REPOSITORY"]+"/contents/data/racecards.json?ref="+commit],text=True,timeout=60)
                    snapshots[commit]=json.loads(raw)
                except (OSError,ValueError,subprocess.SubprocessError) as exc:
                    snapshots[commit]={}
                    reports.append({"date":d,"commit":commit,"status":"SNAPSHOT_UNAVAILABLE","error":type(exc).__name__})
            doc=snapshots[commit]
            if not doc:continue
            stamp=D.datetime.fromisoformat(doc["collected_at"].replace("Z","+00:00"))
            fields=defaultdict(list)
            for h in doc["runners"]:
                if h.get("date")!=d or T.venue(h.get("course"))!=T.venue(r["course"]) or not h.get("race_id"):continue
                off=D.datetime.fromisoformat(h["race_time"].replace("Z","+00:00"))
                clock=off.astimezone(ZoneInfo("Europe/London")).strftime("%H:%M")
                if clock==str(r["race_time"])[:5] and stamp<off:fields[h["race_id"]].append(h)
            matches=[]
            for field in fields.values():
                by={T.V.n(h["horse"]):h for h in field}
                if len(by)==len(field) and set(exp)<=set(by):matches.append(by)
            if len(matches)==1:break
        if not commits:
            reports.append({"date":d,"course":r["course"],"status":"NO_PREOFF_SNAPSHOT_FOUND"})
            continue
        # Exact source race: full starters and all already known outcomes
        # must agree with the independent published result.
        candidates=[]
        for rid in groups:
            if meta[rid][0][1]!=d or T.venue(meta[rid][0][2])!=T.venue(r["course"]):continue
            source=T.A.source_field(groups,rid)
            if set(source)!=set(exp):continue
            if any(T.V.st(x)[0]!="UNKNOWN" and T.V.st(x)!=exp[n] for n,vv in source.items() for x in vv):continue
            candidates.append(rid)
        if len(matches)!=1 or len(candidates)!=1:
            reports.append({"date":d,"course":r["course"],"off":r["race_time"],"commit":commit,"status":"HELD_NONUNIQUE_FIELD","declarations":len(matches),"source_fields":len(candidates)})
            continue
        by=matches[0];rid=candidates[0];source=T.A.source_field(groups,rid);updates=0;held=[]
        for n,vv in source.items():
            h=by[n];key=R.jumps_identity_key(h);hid=str(h.get("horse_id") or "")
            if not key or not hid or not all(R.jumps_identity_key(T.V.aid(x))==key and (T.blank(x[2]) or str(x[2])==hid) for x in vv):
                held.append(n);continue
            if not all(Identity.exact(h,T.V.aid(x)) for x in vv):
                held.append(n);continue
            if hasattr(known,"add_profile"):known.add_profile(h)
            else:known[key].add(hid)
            updates+=1
        reports.append({"date":d,"course":r["course"],"off":r["race_time"],"commit":commit,"status":"VERIFIED_PREOFF_IDENTITIES","matched":updates,"starters":len(exp),"held":held})
    print("STAGE249_PINNED_DECLARATIONS",json.dumps(reports),flush=True)
    T.dump(R.OUT/"pinned-declaration-identity-review.json",reports)
    return known

def normalized_parent(T,value):
    return Identity.key(value)

def archived_identity_key(T,h):
    return Identity.pedigree_key(h)

def reviewed_runner_profiles(R,evidence,groups,meta,known):
    """Fill blank source IDs only from independently reviewed exact pedigrees."""
    import re
    from urllib.parse import urlparse, parse_qs
    from scripts import recovery_validation_worklist as W
    T=R.T
    def profile_links(h):
        hid=str(h.get("horse_id",""))
        if not re.fullmatch(r"hrs_[0-9]+",hid):return False
        p=urlparse(h.get("profile_source",""))
        q=urlparse(h.get("canonical_id_source",""))
        if p.scheme!="https" or p.hostname!="paddocksense.com" or not p.path.rstrip("/").endswith("-"+hid[4:]):return False
        if q.scheme!="https":return False
        host=(q.hostname or "").removeprefix("www.")
        return ((host=="punterspartner.co.uk" and parse_qs(q.query).get("horse_id")==[hid])
                or (host=="portfoliosports.com" and q.path.rstrip("/")=="/horse-racing/horses/"+hid)
                or (host=="redlinestatistics.com" and q.path.rstrip("/")=="/horse/"+hid))
    for e,r,ids in evidence:
        profiles=e.get("reviewed_runner_identities",[])
        if not profiles:continue
        if not W.complete_field(e) or not any(urlparse(u).hostname in ("irishracing.com","www.irishracing.com") and "/raceresults/" in urlparse(u).path for u in e.get("sources",[])):continue
        exp=T.states(r["runners"]);raw=str(e.get("source_race_id",""))
        matches=[]
        for rid in groups:
            if meta[rid][0][1]!=r["date"] or T.venue(meta[rid][0][2])!=T.venue(r["course"]) or str(meta[rid][0][10])!=raw:continue
            by=T.A.source_field(groups,rid)
            if set(by)!=set(exp) or any(T.V.st(x)[0]!="UNKNOWN" and T.V.st(x)!=exp[n] for n,vv in by.items() for x in vv):continue
            matches.append(by)
        if len(matches)!=1:
            print("REVIEWED_RUNNER_PROFILE_FIELD_HELD",raw,len(matches),flush=True);continue
        by=matches[0];accepted=[];held=[]
        for h in profiles:
            hid=str(h.get("horse_id",""));key=Identity.pedigree_key(h)
            vv=by.get(T.V.n(h.get("horse")),[])
            if not profile_links(h) or not key or not vv or any(Identity.pedigree_key(T.V.aid(x))!=key or not Identity.exact(h,T.V.aid(x)) or (not T.blank(x[2]) and str(x[2])!=hid) for x in vv) or set(known.get(key,set()))-{hid} or any(not Identity.exact(h,p) for p in getattr(known,"profiles",{}).get(hid,[])):
                held.append(h.get("horse"));continue
            known.add_profile(h)
            accepted.append(h.get("horse"))
        print("REVIEWED_RUNNER_PROFILE_IDENTITIES",json.dumps({"source_race_id":raw,"accepted":accepted,"held":held}),flush=True)

def archive_identity_fields(R,evidence,groups,meta,known):
    """Use retained official result archives, independently checked against full published fields.
    No name-only joins and no live provider calls."""
    T=R.T
    # Regression: preserve pedigree identity while accepting both country suffix formats.
    assert normalized_parent(T,"Sergei Prokofiev (CAN)")==normalized_parent(T,"Sergei Prokofiev CAN")==normalized_parent(T,"Sergei Prokofiev")
    assert normalized_parent(T,"Tunis (POL)")==normalized_parent(T,"Tunis")
    assert normalized_parent(T,"Sergei Prokofiev (CAN)")!=normalized_parent(T,"Tunis (POL)")
    assert normalized_parent(T,"Fortune Told")!=normalized_parent(T,"Estournel")
    confirmed={}
    for e,r,ids in evidence:
        d=r["date"]
        # Date-independent lookup; new archives must pass the same trusted-result gate.
        previously_reviewed=d in ("2026-10-08","2026-10-15","2026-11-07")
        archived=T.read(R.DATA/"racing-results"/(d+".json"),{})
        exp=T.states(r["runners"])
        options=[]
        for a in archived.get("results",[]):
            if a.get("date")!=d or T.venue(a.get("course"))!=T.venue(r["course"]):continue
            if T.off(a)!=T.off(r):continue
            if not previously_reviewed and not T.S.trusted(a):continue
            rows=[h for h in a.get("runners",[]) if T.S.state(h)[0]!="NR"]
            by={T.V.n(h.get("horse")):h for h in rows}
            if len(by)!=len(rows) or T.states(rows)!=exp:continue
            if not all(R.jumps_identity_key(h) and h.get("horse_id") for h in rows):continue
            if len({h["horse_id"] for h in rows})!=len(rows):continue
            options.append(by)
        if len(options)!=1:
            print("FINAL_ARCHIVE_IDENTITY_HELD",d,r["course"],len(options),flush=True)
            continue
        by=options[0]
        # Corroborate the exact source field and outcomes; reject contradictory
        # nonblank IDs or parents. The archive is independent of Kaggle.
        candidates=[]
        for rid in groups:
            if meta[rid][0][1]!=d or T.venue(meta[rid][0][2])!=T.venue(r["course"]):continue
            source=T.A.source_field(groups,rid)
            if set(source)!=set(exp):continue
            if any(T.V.st(x)[0]!="UNKNOWN" and T.V.st(x)!=exp[n] for n,vv in source.items() for x in vv):continue
            # Select by unique complete starter field and independently corroborated
            # outcomes; assess each runner's identity separately. One unrelated
            # conflicting variant must not prevent learning other verified IDs.
            candidates.append(rid)
        if len(candidates)!=1:
            print("FINAL_ARCHIVE_SOURCE_MATCH_HELD",d,r["course"],len(candidates),flush=True)
            continue
        source=T.A.source_field(groups,candidates[0]);held=[];accepted=[]
        for n,vv in source.items():
            h=by[n];ak=archived_identity_key(T,h);hid=str(h["horse_id"])
            # No name-only match; both parents must agree after country suffix
            # normalization. Never overwrite an existing conflicting ID.
            if not ak or any(archived_identity_key(T,T.V.aid(x))!=ak or (not T.blank(x[2]) and str(x[2])!=hid) for x in vv):
                held.append({"horse":h["horse"],"archive_identity":ak,"source_identities":[archived_identity_key(T,T.V.aid(x)) for x in vv],"source_ids":[x[2] for x in vv]})
                continue
            for x in vv:
                rawkey=R.jumps_identity_key(T.V.aid(x))
                if rawkey and Identity.exact(h,T.V.aid(x)):
                    if hasattr(known,"add_profile"):known.add_profile(h)
                    else:known[rawkey].add(hid)
            accepted.append(h["horse"])
        if not held:confirmed[(d,T.venue(r["course"]),T.off(r))]=by
        print("FINAL_ARCHIVE_RUNNER_IDENTITY_REVIEW",json.dumps({"date":d,"course":r["course"],"accepted":accepted,"held":held},default=str),flush=True)
    return confirmed

def repair_final_existing(R,db,ref,r,ids,cards,archive):
    """Exact, narrowly scoped fixes for the two known existing-row blockers."""
    import sqlite3,re
    T=R.T
    d=r["date"];venue=T.venue(r["course"])
    if (d,venue) not in (("2025-02-17","wolverhamptonaw"),("2026-11-07","uttoxeter")) and not (d=="2025-02-17" and venue==T.venue("Wolverhampton (AW)")):return "NOT_APPLICABLE"
    target="Fast Society" if d=="2025-02-17" else "Minniemum"
    wanted=[cards[h] for h in ids if T.V.n(cards[h]["horse"])==T.V.n(target)]
    if len(wanted)!=1:return "NOT_APPLICABLE"
    card=wanted[0];name=T.V.n(target);exp=T.states(r["runners"])
    def parent(v):return normalized_parent(T,v)
    refs=T.refmap(ref);fields,refids=T.V.refs(ref)
    with sqlite3.connect(db) as c:
        candidates=[]
        for rid,co in c.execute("select id,course from historical_races where race_date=?",(d,)):
            if T.venue(co)!=venue:continue
            race,rows=T.get_full(c,rid)
            by={T.V.n(x[3]):x for x in rows if T.V.st(x)[0]!="NR"}
            if len(by)!=len(rows) or set(by)!=set(exp) or any(T.V.st(x)!=exp[n] for n,x in by.items()):continue
            candidates.append((rid,race,by))
        if len(candidates)!=1:return "HELD_FINAL_NONUNIQUE_EXISTING_FIELD"
        rid,race,by=candidates[0];x=by[name]
        if d=="2025-02-17":
            # Irish Racing independently confirms Fast Company / The Singing
            # Hills (GB), fifth in this exact complete result. Legacy row has
            # blank ID and an unparenthesized country suffix on the dam.
            if rid!="kaggle-deltaromeo-ukie:2025-02-17:wolverhampton_aw:886397" or not T.eligible_ref(refs.get(rid)):return "HELD_FAST_SOCIETY_SCOPE"
            if not all(parent(x[i]) and parent(x[i])==parent(card[k]) for i,k in ((17,"sire"),(18,"dam"))):return "HELD_FAST_SOCIETY_PEDIGREE"
            if T.E.parent(card["sire"])!=T.E.parent("Fast Company") or T.E.parent(card["dam"])!=T.E.parent("The Singing Hills"):return "HELD_FAST_SOCIETY_EXTERNAL_PEDIGREE"
            if not T.blank(x[2]) and str(x[2])!=str(card["horse_id"]):return "HELD_FAST_SOCIETY_ID_CONFLICT"
            if c.execute("select 1 from historical_runs where race_id=? and horse_source_id=? and runner_key<>?",(rid,card["horse_id"],x[1])).fetchone():return "HELD_FAST_SOCIETY_DUPLICATE"
            c.execute("update historical_runs set horse_source_id=?,sire=?,dam=? where race_id=? and runner_key=?",(card["horse_id"],card["sire"],card["dam"],rid,x[1]))
            status="REPAIRED_FAST_SOCIETY_VERIFIED_ID_AND_COUNTRY_SUFFIX"
        else:
            # Complete independent result, archived identities and known exact
            # Rules chase establish the missing reference for the existing race.
            if rid!="STAGE65L|2026-11-07|uttoxeter|1430" or not archive or not T.E.exact(card,T.V.aid(x)):return "HELD_MINNIEMUM_IDENTITY"
            if set(archive)!=set(by) or any(not T.E.exact(archive[n],T.V.aid(y)) or T.V.conflict(archive[n],T.V.aid(y)) for n,y in by.items()):return "HELD_MINNIEMUM_FIELD_IDENTITY"
            if rid in refids:return "MINNIEMUM_REFERENCE_ALREADY_PRESENT" if T.eligible_ref(refs.get(rid)) else "HELD_MINNIEMUM_REFERENCE_CONFLICT"
            if T.R.region(race[2])!="GB":return "HELD_MINNIEMUM_REGION"
            # Preserve the existing race and all outcomes; only register its
            # independently verified licensed race reference, avoiding duplicates.
            T.V.write_refs(ref,fields,[dict(stage2_race_id=rid,date=d,course=race[2],race_type="Chase",race_name=r["race_name"],region_scope="GB",source_race_id="947491")])
            status="REPAIRED_MINNIEMUM_MISSING_LICENSED_RACE_REFERENCE"
        assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
        c.commit()
    print("FINAL_EXISTING_FIELD",d,target,status,flush=True)
    return status


def reviewed_existing_identity(R,db,ref,e,r,ids,cards):
    """Repair only a uniquely anchored existing runner with reviewed pedigree.
    Never change results, nonblank conflicting IDs, or unrelated rows."""
    import sqlite3
    from scripts import recovery_validation_worklist as W
    T=R.T
    if e.get("reviewed_existing_identity") is not True or not W.complete_field(e):
        return []
    exp=T.states(r["runners"]); refs=T.refmap(ref)
    raw=str(e.get("source_race_id") or "")
    actions=[]
    with sqlite3.connect(db) as c:
        c.execute("pragma foreign_keys=ON")
        for hid in sorted(ids):
            card=cards[hid]; name=T.V.n(card["horse"]); key=archived_identity_key(T,card)
            published=[h for h in r["runners"] if T.V.n(h["horse"])==name]
            if len(published)!=1 or not key or archived_identity_key(T,published[0])!=key or not Identity.exact(card,published[0]):
                continue
            hits=[]
            for rid,co in c.execute("select id,course from historical_races where race_date=?",(r["date"],)):
                rr=refs.get(rid)
                if T.venue(co)!=T.venue(r["course"]) or not T.eligible_ref(rr):
                    continue
                full=T.get_full(c,rid)
                if not full:continue
                _,rows=full
                starters=[x for x in rows if T.V.st(x)[0]!="NR"]
                by={T.V.n(x[3]):x for x in starters}
                exact_field=len(by)==len(starters) and {n:T.V.st(x) for n,x in by.items()}==exp
                exact_reference=bool(raw and str(rr.get("source_race_id") or "").rsplit(":",1)[-1]==raw)
                # A reviewed exact source race reference permits a single-run
                # repair even if an unrelated runner prevents full-field equality.
                if not (exact_field or exact_reference):continue
                candidates=[x for x in starters if T.V.n(x[3])==name and archived_identity_key(T,T.V.aid(x))==key and Identity.exact(card,T.V.aid(x)) and T.V.st(x)==exp.get(name)]
                if len(candidates)!=1:continue
                x=candidates[0]
                if not T.blank(x[2]) and str(x[2])!=str(hid):continue
                if c.execute("select 1 from historical_runs where race_id=? and horse_source_id=? and runner_key<>?",(rid,hid,x[1])).fetchone():continue
                hits.append((rid,x))
            if len(hits)!=1:
                actions.append({"horse_id":hid,"status":"HELD_NONUNIQUE_REVIEWED_EXISTING_IDENTITY","matches":len(hits)})
                continue
            rid,x=hits[0]
            c.execute("update historical_runs set horse_source_id=?,sire=?,dam=? where race_id=? and runner_key=?",(hid,card["sire"],card["dam"],rid,x[1]))
            check=c.execute("select * from historical_runs where race_id=? and runner_key=?",(rid,x[1])).fetchone()
            assert T.E.exact(card,T.V.aid(check)) and T.V.st(check)==exp[name]
            actions.append({"horse_id":hid,"race_id":rid,"status":"REPAIRED_REVIEWED_EXISTING_ID_AND_SUFFIX"})
        assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
        c.commit()
    return actions

# This immutable declaration snapshot was collected at 07:03 UTC, before
# every race on 2 December. The archived results are from an independent
# final-result provider; neither the declared jockey nor a guessed identity
# is allowed to stand in for the actual published result.
POST_KAGGLE_PINS={"2026-12-02":"5ea5aac5eec8f8c5073ef26c3734b7b36565a12f"}
_POST_KAGGLE_CARDS={}

def reviewed_preoff_archive_candidate(R,e,r,ids,cards):
    import datetime as D, os, subprocess
    from zoneinfo import ZoneInfo
    from scripts import recovery_validation_worklist as W
    T=R.T
    d=r["date"];commit=POST_KAGGLE_PINS.get(d)
    if not commit or not W.complete_field(e) or not T.source_urls(e):return None
    if commit not in _POST_KAGGLE_CARDS:
        try:
            raw=subprocess.check_output(["gh","api","-H","Accept: application/vnd.github.raw+json",
                "repos/"+os.environ["GITHUB_REPOSITORY"]+"/contents/data/racecards.json?ref="+commit],text=True,timeout=60)
            _POST_KAGGLE_CARDS[commit]=json.loads(raw)
        except (OSError,ValueError,KeyError,subprocess.SubprocessError):return None
    doc=_POST_KAGGLE_CARDS[commit]
    stamp=D.datetime.fromisoformat(doc["collected_at"].replace("Z","+00:00"))
    exp=T.states(r["runners"])
    published={T.V.n(h["horse"]):h for h in r["runners"] if T.S.state(h)[0]!="NR"}
    matches=[]
    for a in T.read(R.DATA/"racing-results"/(d+".json"),{}).get("results",[]):
        if not T.S.trusted(a) or a.get("date")!=d or T.venue(a.get("course"))!=T.venue(r["course"]) or T.off(a)!=T.off(r):continue
        if not a.get("external_verification",{}).get("full_field_confirmed"):continue
        ar=a.get("runners",[]);all_names={T.V.n(h["horse"]) for h in ar}
        if len(all_names)!=len(ar) or T.states(ar)!=exp:continue
        ar_by={T.V.n(h["horse"]):h for h in ar if T.S.state(h)[0]!="NR"}
        if any(T.V.M.sp_decimal(ar_by[n].get("sp")) is None or T.V.M.sp_decimal(published[n].get("sp")) is None or abs(T.V.M.sp_decimal(ar_by[n]["sp"])-T.V.M.sp_decimal(published[n]["sp"]))>1e-7 for n in exp):continue
        fields=defaultdict(list)
        for h in doc.get("runners",[]):
            if h.get("date")!=d or T.venue(h.get("course"))!=T.venue(r["course"]) or not str(h.get("race_id","")).startswith("rac_"):continue
            off=D.datetime.fromisoformat(h["race_time"].replace("Z","+00:00"))
            if stamp>=off or off.astimezone(ZoneInfo("Europe/London")).strftime("%H:%M")!=str(r["race_time"])[:5]:continue
            fields[h["race_id"]].append(h)
        for rid,field in fields.items():
            by={T.V.n(h["horse"]):h for h in field}
            if len(by)!=len(field) or set(by)!=all_names:continue
            if len({str(h.get("horse_id") or "") for h in field})!=len(field):continue
            if not all(h.get("horse_id") and h.get("sire") and h.get("dam") for h in field):continue
            if not all(T.E.exact(cards[hid],by.get(T.V.n(cards[hid]["horse"]),{})) for hid in ids):continue
            if any(T.V.conflict(by[n],published[n]) or T.V.conflict(by[n],ar_by[n]) for n in exp):continue
            first=field[0]
            if any(h.get("type")!=r.get("type") or h.get("surface")!=r.get("surface") for h in field):continue
            if abs(float(first["distance_f"])-float(r["distance_f"]))>0.5:continue
            if not all(published[n].get("trainer") and published[n].get("jockey") for n in exp):continue
            fixed=[]
            for n,p in published.items():
                h=by[n]
                fixed.append({**p,"horse":h["horse"],"horse_id":h["horse_id"],"sire":h["sire"],"dam":h["dam"],
                    "age":h.get("age"),"sex":h.get("sex"),"ofr":h.get("ofr"),"draw":h.get("draw")})
            candidate={**r,"race_id":rid,"field_size":len(fixed),"runners":fixed}
            data,why=T.V.build_archive(candidate,{T.V.n(h["horse"]):h for h in fixed},{})
            if data and T.valid_field(data):
                matches.append(data)
                print("STAGE249_POST_KAGGLE_ARCHIVE_VERIFIED",json.dumps({"date":d,"race_id":rid,"pin":commit,"starters":len(fixed),"sources":e["sources"]}),flush=True)
            else:
                print("STAGE249_POST_KAGGLE_ARCHIVE_HELD",json.dumps({"date":d,"race_id":rid,"reason":why}),flush=True)
    unique={T.digest(x):x for x in matches}
    return next(iter(unique.values())) if len(unique)==1 else None


def reviewed_archive_candidate(R,e,r,ids,cards):
    """Build only a unique retained complete result, independently reviewed."""
    T=R.T
    from scripts import recovery_validation_worklist as W
    if not W.complete_field(e):return None
    exp=T.states(r["runners"])
    published={T.V.n(h["horse"]):h for h in r["runners"] if T.S.state(h)[0]!="NR"}
    archive=T.read(R.DATA/"racing-results"/(r["date"]+".json"),{})
    options={}
    for a in archive.get("results",[]):
        if a.get("date")!=r["date"] or T.venue(a.get("course"))!=T.venue(r["course"]) or T.off(a)!=T.off(r):continue
        rows=[h for h in a.get("runners",[]) if T.S.state(h)[0]!="NR"]
        by={T.V.n(h["horse"]):h for h in rows}
        if len(by)!=len(rows) or set(by)!=set(exp):continue
        if any(T.V.conflict(by[n],published[n]) for n in by):continue
        if not any(T.E.exact(cards[h],by.get(T.V.n(cards[h]["horse"]),{})) for h in ids):continue
        actual=T.states(rows)
        if actual!=exp:
            # Explicit, independently reviewed archive encoding of a final DQ.
            # Nothing else in the source field may disagree.
            corrections=e.get("reviewed_archive_outcomes",{})
            expected=dict(exp)
            for name,old in corrections.items():
                n=T.V.n(name)
                if n not in expected or expected[n][0]!="DQ" or old.get("status")!="FINISHED" or not isinstance(old.get("position"),int):break
                expected[n]=("FINISHED",old["position"])
            else:
                if actual!=expected:continue
                corrections=None
            if corrections is not None:continue
        if not all(h.get("horse_id") and h.get("sire") and h.get("dam") and h.get("trainer") and h.get("jockey") for h in rows):continue
        if len({h["horse_id"] for h in rows})!=len(rows):continue
        fixed=[]
        for n,h in by.items():
            p=published[n];st,pos=exp[n]
            # Do not silently change a published nonblank price.
            oldsp=T.V.M.sp_decimal(h.get("sp")); newsp=T.V.M.sp_decimal(p.get("sp"))
            if oldsp is not None and newsp is not None and abs(oldsp-newsp)>1e-7:break
            fixed.append({**h,"status":st,"position":pos,"sp":h.get("sp") or p.get("sp")})
        if len(fixed)!=len(rows):continue
        candidate={**a,"status":"final","runners":fixed}
        data,reason=T.V.build_archive(candidate,{T.V.n(h["horse"]):h for h in fixed},{})
        if data and T.valid_field(data):options[T.digest(data)]=data
    if len(options)==1:return next(iter(options.values()))
    if options:return None
    return reviewed_preoff_archive_candidate(R,e,r,ids,cards)


def resolve_reviewed_price_variants(T,rid,groups,r):
    """Only reconcile column 13 when a published price matches a retained variant."""
    import copy
    by={T.V.n(h["horse"]):h for h in r["runners"]}
    scoped={rid:copy.deepcopy(groups[rid])}
    for vv in scoped[rid].values():
        if not vv:continue
        h=by.get(T.V.n(vv[0][3]),{})
        price=T.V.M.sp_decimal(h.get("sp"))
        _,conflicts=T.V.merge_values(vv,ignore=(7,8))
        if set(conflicts or [])!={13} or price is None:continue
        if not any(x[13] is not None and abs(float(x[13])-price)<1e-7 for x in vv):continue
        for x in vv:x[13]=price
    return scoped

def repair_reviewed_overlap(R,db,ref,e,r,data):
    """Complete one uniquely identified partial historical field; never delete
    a race, move a runner across races, or override conflicting pedigrees."""
    import sqlite3
    from scripts import recovery_validation_worklist as W
    T=R.T
    archive_id=e.get("reviewed_overlap_archive_id")
    if not archive_id or not W.complete_field(e) or not T.valid_field(data):
        return "NO_REVIEWED_OVERLAP_AUTHORIZATION"
    race,runs,title,raw=data
    d=r["date"]; exp=T.states(r["runners"])
    archived=[a for a in T.read(R.DATA/"racing-results"/(d+".json"),{}).get("results",[])
              if str(a.get("race_id"))==archive_id and a.get("date")==d and T.venue(a.get("course"))==T.venue(r["course"]) and T.off(a)==T.off(r)
              and T.states(a.get("runners",[]))==exp]
    if len(archived)!=1:return "HELD_ARCHIVE_NOT_UNIQUE"
    ar={T.V.n(h["horse"]):h for h in archived[0]["runners"] if T.S.state(h)[0]!="NR"}
    source={T.V.n(x[3]):x for x in runs}
    if set(source)!=set(ar) or set(source)!=set(exp) or len(source)!=len(runs):return "HELD_ARCHIVE_FIELD_MISMATCH"
    if not all(str(ar[n].get("horse_id"))==str(x[2]) and Identity.pedigree_key(ar[n]) and Identity.pedigree_key(ar[n])==Identity.pedigree_key(T.V.aid(x)) and Identity.exact(ar[n],T.V.aid(x)) and T.V.st(x)==exp[n] for n,x in source.items()):
        return "HELD_ARCHIVE_SOURCE_IDENTITY_DISAGREEMENT"
    ids={str(x[2]) for x in runs}; names=set(source)
    refs=T.refmap(ref); columns,refids=T.V.refs(ref)
    with sqlite3.connect(db) as c:
        c.execute("pragma foreign_keys=ON")
        collision=set()
        for rid,h,hid in c.execute("select u.race_id,u.horse_name,u.horse_source_id from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=?",(d,)):
            if T.V.n(h) in names or str(hid) in ids:collision.add(rid)
        details=[]
        for rid in sorted(collision):
            rr,rows=T.get_full(c,rid)
            details.append({"race_id":rid,"course":rr[2],"reference":refs.get(rid),"rows":[{"horse":x[3],"id":x[2],"sire":x[17],"dam":x[18],"outcome":T.V.st(x)} for x in rows]})
        print("EXACT_OVERLAP_FIELD_READBACK",json.dumps({"date":d,"course":r["course"],"fields":details},default=str),flush=True)
        # A distinct horse with the same base name can race elsewhere on
        # the same date. Never waive a canonical-ID collision. Require exact
        # reviewed identities, both different parents, different country
        # suffixes, distinct canonical IDs and an independently reviewed
        # race reference for the unrelated horse.
        proofs=e.get("reviewed_distinct_name_collisions",[])
        if proofs and collision:
            distinct=True
            verified=[]
            for oldrid in sorted(collision):
                rr,oldrows=T.get_full(c,oldrid)
                refrow=refs.get(oldrid)
                if T.venue(rr[2])==T.venue(race[2]) or not T.eligible_ref(refrow):
                    distinct=False;break
                for x in oldrows:
                    n=T.V.n(x[3])
                    if n not in names and str(x[2]) not in ids:continue
                    y=source.get(n)
                    if y is None or str(x[2]) in ids:
                        distinct=False;break
                    a,b=T.V.aid(x),T.V.aid(y)
                    matched=[p for p in proofs if p.get("existing_race_id")==oldrid
                             and str(p.get("existing_source_race_id"))==str(refrow.get("source_race_id"))
                             and p.get("existing_course")==rr[2]
                             and str(p.get("existing",{}).get("horse_id"))==str(x[2])
                             and str(p.get("incoming",{}).get("horse_id"))==str(y[2])
                             and Identity.exact(a,p["existing"]) and Identity.exact(b,p["incoming"])
                             and Identity.pedigree_key(a)==Identity.pedigree_key(p["existing"])
                             and Identity.pedigree_key(b)==Identity.pedigree_key(p["incoming"])
                             and tuple(p.get("existing_outcome",[]))==T.V.st(x)
                             and tuple(p.get("incoming_outcome",[]))==T.V.st(y)
                             and len(W.sources(p))>=2]
                    if (len(matched)!=1 or not str(x[2]).startswith("hrs_") or not str(y[2]).startswith("hrs_")
                        or not Identity.pedigree_key(a) or not Identity.pedigree_key(b)
                        or not Identity.conflict_value(matched[0]["existing"]["horse"],matched[0]["incoming"]["horse"])
                        or not all(Identity.conflict_value(a[k],b[k]) for k in ("sire","dam"))):
                        distinct=False;break
                    verified.append({"existing_race_id":oldrid,"existing":a,"incoming":b})
                if not distinct:break
            if distinct and verified:
                rid=race[0]
                if rid in refids or c.execute("select 1 from historical_races where id=?",(rid,)).fetchone():
                    return "HELD_DISTINCT_NAME_RACE_ID_EXISTS"
                c.execute("insert into historical_races values(?,?,?,?,?,?,?,?,?)",race)
                c.executemany("insert into historical_runs values("+",".join("?" for _ in range(23))+")",runs)
                rr,check=T.get_full(c,rid)
                if len(check)!=len(exp) or {T.V.n(x[3]):T.V.st(x) for x in check}!=exp or any(not Identity.exact(T.V.aid(x),T.V.aid(source[T.V.n(x[3])])) for x in check):
                    c.rollback();return "HELD_DISTINCT_NAME_READBACK"
                assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
                c.commit()
                T.V.write_refs(ref,columns,[{"stage2_race_id":rid,"date":d,"course":race[2],"race_type":race[3],"race_name":title,"region_scope":T.R.region(race[2]),"source_race_id":raw}])
                print("DISTINCT_SAME_NAME_HORSES_VERIFIED",json.dumps(verified),flush=True)
                return "ADDED_VERIFIED_DISTINCT_NAME_FIELD"
        if len(collision)!=1:return "HELD_MULTIPLE_OR_ABSENT_OVERLAPPING_FIELDS"
        rid=next(iter(collision)); oldrace,oldruns=T.get_full(c,rid)
        if T.venue(oldrace[2])!=T.venue(race[2]) or oldrace[1]!=d:return "HELD_OVERLAP_WRONG_EVENT"
        # Require a same-event reference or multiple exact existing finishers.
        refrow=refs.get(rid)
        if refrow and not T.eligible_ref(refrow):return "HELD_OVERLAP_REFERENCE_SCOPE"
        old={T.V.n(x[3]):x for x in oldruns if T.V.st(x)[0]!="NR"}
        if len(old)!=sum(T.V.st(x)[0]!="NR" for x in oldruns) or not old or not set(old)<=names:
            return "HELD_UNRELATED_EXISTING_STARTERS"
        if any(T.V.n(x[3]) in names for x in oldruns if T.V.st(x)[0]=="NR"):return "HELD_NONRUNNER_CONFLICT"
        refid=str((refrow or {}).get("source_race_id") or "").rsplit(":",1)[-1]
        anchors=0
        for n,x in old.items():
            y=source[n];a=T.V.aid(x);b=T.V.aid(y)
            if T.V.st(x)!=exp[n] or any(Identity.conflict_value(a.get(k),b.get(k)) for k in ("horse","sire","dam")):return "HELD_OVERLAP_OUTCOME_OR_PEDIGREE"
            same_id=str(x[2] or "")==str(y[2])
            same_parents=Identity.pedigree_key(a) and Identity.pedigree_key(a)==Identity.pedigree_key(b)
            if not (same_id or same_parents):return "HELD_OVERLAP_IDENTITY_NOT_PROVEN"
            if same_parents:anchors+=1
        if refid not in {str(e["source_race_id"]),archive_id} and anchors<2:return "HELD_OVERLAP_EVENT_NOT_PROVEN"
        for i in (3,4):
            if oldrace[i] and race[i] and T.V.n(oldrace[i])!=T.V.n(race[i]):return "HELD_OVERLAP_RACE_METADATA"
        if oldrace[5] and race[5] and abs(float(oldrace[5])-float(race[5]))>.1:return "HELD_OVERLAP_DISTANCE"
        # All overlapping records are now linked to the same independently
        # reviewed complete event. Preserve original keys and nonblank features.
        uc=[x[1] for x in c.execute("pragma table_info(historical_runs)")]
        rc=[x[1] for x in c.execute("pragma table_info(historical_races)")]
        for n,y0 in source.items():
            y=list(y0);y[0]=rid
            if n not in old:
                if c.execute("select 1 from historical_runs where race_id=? and (runner_key=? or horse_source_id=?)",(rid,y[1],y[2])).fetchone():c.rollback();return "HELD_OVERLAP_DUPLICATE_ID"
                c.execute("insert into historical_runs values("+",".join("?" for _ in uc)+")",y)
                continue
            x=old[n]
            if c.execute("select 1 from historical_runs where race_id=? and runner_key<>? and horse_source_id=?",(rid,x[1],y[2])).fetchone():c.rollback();return "HELD_OVERLAP_DUPLICATE_ID"
            if x[2]!=y[2]:
                c.execute("update historical_runs set horse_source_id=? where race_id=? and runner_key=?",(y[2],rid,x[1]))
                print("EXACT_OVERLAP_ID_RECONCILED",json.dumps({"race_id":rid,"horse":x[3],"old_id":x[2],"verified_id":y[2]}),flush=True)
            for i in (9,10,11,12,13,14,15,16,17,18,19,20,21,22):
                if T.blank(x[i]) and not T.blank(y[i]):c.execute('update historical_runs set "'+uc[i]+'"=? where race_id=? and runner_key=?',(y[i],rid,x[1]))
        for i in (3,4,5,6,7):
            if T.blank(oldrace[i]) and not T.blank(race[i]):c.execute('update historical_races set "'+rc[i]+'"=? where id=?',(race[i],rid))
        rr,check=T.get_full(c,rid); final=[x for x in check if T.V.st(x)[0]!="NR"]
        if len(final)!=len(exp) or {T.V.n(x[3]):T.V.st(x) for x in final}!=exp or any(not Identity.exact(T.V.aid(x),T.V.aid(source[T.V.n(x[3])])) for x in final):
            c.rollback();return "HELD_OVERLAP_FINAL_READBACK"
        assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
        c.commit()
    if rid not in refids:
        T.V.write_refs(ref,columns,[{"stage2_race_id":rid,"date":d,"course":race[2],"race_type":race[3],"race_name":title,"region_scope":T.R.region(race[2]),"source_race_id":raw}])
    return "REPAIRED_EXACT_REVIEWED_OVERLAP"

def reviewed_cross_view_transfer(R,r,ids,cards,e=None):
    """Reuse a unique complete eligible field from either verified view only
    when its starter list and outcomes match the independent reviewed result."""
    import sqlite3
    T=R.T
    exp=T.states(r["runners"]); options=[]
    for v in T.VIEWS:
        db=R.DB/v/"candidate.sqlite"; ref=R.DB/v/"candidate-reference.csv"
        refs=T.refmap(ref)
        with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as c:
            for rid,course in c.execute("select id,course from historical_races where race_date=?",(r["date"],)):
                if T.venue(course)!=T.venue(r["course"]) or not T.eligible_ref(refs.get(rid)):continue
                race,rows=T.get_full(c,rid)
                rows=[x for x in rows if T.V.st(x)[0]!="NR"]
                if len({T.V.n(x[3]) for x in rows})!=len(rows):continue
                if {T.V.n(x[3]):T.V.st(x) for x in rows}!=exp:continue
                if not any(T.E.exact(cards[h],T.V.aid(x)) for h in ids for x in rows):continue
                m=refs[rid]; data=(race,rows,m.get("race_name"),m.get("source_race_id"))
                if T.valid_field(data):options.append((v,data))
    out=[]
    for v in T.VIEWS:
        candidates={T.digest(data):data for origin,data in options if origin!=v}
        if len(candidates)!=1:continue
        data=next(iter(candidates.values()))
        db=R.DB/v/"candidate.sqlite";ref=R.DB/v/"candidate-reference.csv"
        status=T.merge_field(db,ref,data)
        out.append({"view":v,"date":r["date"],"course":r["course"],"race_id":data[0][0],
                    "route":"EXTERNALLY_VERIFIED_CROSS_VIEW_TRANSFER","status":status})
        if status=="OVERLAP_REQUIRES_REVIEW" and e and e.get("reviewed_overlap_archive_id"):
            out.append({"view":v,"date":r["date"],"course":r["course"],"race_id":data[0][0],
                        "route":"EXACT_REVIEWED_OVERLAP_RECONCILIATION","status":repair_reviewed_overlap(R,db,ref,e,r,data)})
    return out

def run(R,active,impact,ev,index,cards):
    T=R.T
    wanted={(d,hid) for d,ids in impact.items() for hid in ids}
    evidence=[];requests=[];actions=[]
    for e in ev.get("fields",[]):
        d=e.get("date")
        if d not in impact or not T.source_urls(e) or e.get("verified_by")!="external_review":continue
        names={T.V.n(h.get("horse")) for h in e.get("result",{}).get("runners",[])}
        ids={hid for hid in impact[d] if T.V.n(cards[hid]["horse"]) in names}
        if not ids:continue
        try:r=T.external_field(e)
        except (AssertionError,KeyError,ValueError,TypeError) as exc:
            requests.append({"date":d,"horses":[cards[h]["horse"] for h in sorted(ids)],"reason":"INVALID_REVIEWED_FIELD","error":type(exc).__name__});continue
        evidence.append((e,r,ids))
    if not evidence:return actions,[],requests
    # A provider-ID change is never inferred from names. Use only a dated
    # explicit externally reviewed old-ID mapping, exact parents and an
    # independently reviewed field for this approved task.
    from scripts import recovery_validation_worklist as W
    for e,r,ids in evidence:
        aliases=[a for a in ev.get("aliases",[]) if a.get("date")==r["date"] and str(a.get("horse_id")) in ids
                 and a.get("verified_by")=="external_review" and len(W.sources(a))>=2
                 and any(T.V.n(h["horse"])==T.V.n(a.get("horse")) and
                         all(h.get(k) and not Identity.conflict_value(h[k],a.get(k)) and Identity.key(h[k])==Identity.key(a.get(k)) for k in ("sire","dam"))
                         for h in r["runners"])]
        if aliases:
            for v in T.VIEWS:
                n=T.enrich_identity(R.DB/v/"candidate.sqlite",[cards[h] for h in ids],{"aliases":aliases})
                actions.append({"view":v,"date":r["date"],"course":r["course"],"route":"REVIEWED_DATED_PROVIDER_ID_ALIAS","identity_repairs":n})

    groups,meta=R.dec4_source_field_cache(impact,cards,index)
    # This is the proven Sunday exact-field path, including unique name + both
    # parents lookup for missing IDs from verified private history.
    known=R.jumps_identity_index(active,groups)
    known=pinned_cards(R,evidence,groups,meta,known)
    confirmed=archive_identity_fields(R,evidence,groups,meta,known)
    reviewed_runner_profiles(R,evidence,groups,meta,known)
    groups,filled=R.jumps_fill_source_ids(groups,known)
    print("STAGE249_REVIEWED_IDENTITY_IDS_FILLED",filled,flush=True)
    for e,r,ids in evidence:
        d=r["date"];exp=T.states(r["runners"])
        # Exact identity evidence from the verified key index can fill a blank
        # ID in the existing complete field, including older career records.
        r={**r,"runners":[dict(h) for h in r["runners"]]}
        for h in r["runners"]:
            candidates=[cards[hid] for hid in ids if T.V.n(cards[hid]["horse"])==T.V.n(h["horse"])]
            if len(candidates)==1:
                card=candidates[0]
                key=R.jumps_identity_key(card)
                # Independent published field and exact source identity must
                # corroborate the current declaration, never use name alone.
                exact=any(meta[rid][0][1]==d and T.venue(meta[rid][0][2])==T.venue(r["course"]) and set(T.A.source_field(groups,rid))==set(exp) and any(T.E.exact(card,T.V.aid(x)) for x in T.A.source_field(groups,rid).get(T.V.n(h["horse"]),[])) for rid in groups)
                if exact and key:
                    h.update({k:card[k] for k in ("horse_id","sire","dam") if card.get(k)})
        selected=[]
        for rid in groups:
            if meta[rid][0][1]!=d or T.venue(meta[rid][0][2])!=T.venue(r["course"]):continue
            by=T.A.source_field(groups,rid)
            if set(by)!=set(exp):continue
            if not any(T.E.exact(cards[hid],T.V.aid(x)) for hid in ids for x in by.get(T.V.n(cards[hid]["horse"]),[])):continue
            selected.append(rid)
        # Exact title-only exception for independently reviewed licensed Rules
        # handicap chase, not an actual point-to-point.
        prior_valid=T.valid_field
        def valid(data):
            if prior_valid(data):return True
            race,rows,title,raw=data
            if (str(raw).rsplit(":",1)[-1]=="942175" and race[1]=="2026-10-07" and T.venue(race[2])=="sedgefield" and T.V.n(race[3]).lower() in ("chase","steeplechase") and "pointtopointrecruits" in T.V.n(title).lower() and "handicap" in title.lower()):
                return prior_valid((race,rows,"Verified Sedgefield handicap chase",raw))
            return False
        T.valid_field=valid
        R.SATURDAY_RULES_REVIEW["942175"]=("2026-10-07","Sedgefield","GB","Chase")
        try:
            matches=[]
            for rid in selected:
                data=T.exact_field_from_source(rid,groups,meta,r,active)
                if not data:
                    data=T.exact_field_from_source(rid,resolve_reviewed_price_variants(T,rid,groups,r),meta,r,active)
                if data:
                    matches.append(data)
                else:
                    # Report precise disagreement for the next externally
                    # evidenced correction; do not overwrite nonblank IDs.
                    by=T.A.source_field(groups,rid)
                    issues=[]
                    for n,vv in by.items():
                        row,df=T.V.merge_values(vv,ignore=(7,8))
                        if df:issues.append({"horse":n,"variant_conflicts":str(df)})
                        if any(T.V.st(v)[0]!="UNKNOWN" and T.V.st(v)!=exp[n] for v in vv):
                            issues.append({"horse":n,"outcome_conflict":[T.V.st(v) for v in vv],"published":exp[n]})
                        if any(not row[i] for i in (2,9,10,17,18)):
                            issues.append({"horse":n,"missing":[k for i,k in ((2,"id"),(9,"trainer"),(10,"jockey"),(17,"sire"),(18,"dam")) if not row[i]]})
                    requests.append({"date":d,"race_id":rid,"course":r["course"],"horses":[cards[h]["horse"] for h in sorted(ids)],"reason":"SOURCE_FIELD_VALIDATION_HELD","issues":issues})
            unique={T.digest(x):x for x in matches}
            for v in T.VIEWS:
                db=R.DB/v/"candidate.sqlite";ref=R.DB/v/"candidate-reference.csv"
                actions.extend({"view":v,"date":d,"course":r["course"],"route":"REVIEWED_EXISTING_IDENTITY",**x} for x in reviewed_existing_identity(R,db,ref,e,r,ids,cards))
                final_status=repair_final_existing(R,db,ref,r,ids,cards,confirmed.get((d,T.venue(r["course"]),T.off(r))))
                if final_status!="NOT_APPLICABLE":
                    actions.append({"view":v,"date":d,"course":r["course"],"route":"FINAL_EXACT_EXISTING_FIELD","status":final_status})
                status=T.repair_existing_verified_field(db,ref,r)
                if status in ("ALREADY_PRESENT","NO_EXISTING_EXACT_FIELD"):
                    # Explain why a seemingly present race still fails the
                    # target history audit; this is read-only diagnostic data.
                    import sqlite3
                    refs=T.refmap(ref)
                    with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as c:
                        for hid in sorted(ids):
                            card=cards[hid]
                            for rid,co,hn,hi,si,da,po,oc in c.execute("select r.id,r.course,u.horse_name,u.horse_source_id,u.sire,u.dam,u.finish_pos,u.outcome from historical_runs u join historical_races r on r.id=u.race_id where r.race_date=? and (u.horse_source_id=? or u.horse_name_norm=?)",(d,hid,T.I.normname(card["horse"]))):
                                old={"horse":hn,"horse_id":hi,"sire":si,"dam":da}
                                requests.append({"date":d,"view":v,"race_id":rid,"horse":card["horse"],"reason":"EXISTING_RECORD_IDENTITY_SCOPE_READBACK","course":co,"identity_exact":T.E.exact(card,old),"reference_eligible":T.eligible_ref(refs.get(rid)),"record":old,"outcome":[po,oc],"reference":refs.get(rid)})
                actions.append({"view":v,"date":d,"course":r["course"],"route":"EXTERNAL_REVIEWED_EXISTING_FIELD","status":status})
                if len(unique)==1:
                    data=next(iter(unique.values()))
                    status=T.merge_field(db,ref,data)
                    actions.append({"view":v,"date":d,"course":r["course"],"route":"EXTERNAL_REVIEWED_CACHED_FIELD","race_id":data[0][0],"status":status})
            if not unique:
                archived=reviewed_archive_candidate(R,e,r,ids,cards)
                if archived:
                    for v in T.VIEWS:
                        db=R.DB/v/"candidate.sqlite";ref=R.DB/v/"candidate-reference.csv"
                        actions.append({"view":v,"date":d,"course":r["course"],"race_id":archived[0][0],
                                        "route":"EXTERNALLY_VERIFIED_COMPLETE_ARCHIVE","status":T.merge_field(db,ref,archived)})
            actions.extend(reviewed_cross_view_transfer(R,r,ids,cards,e))
            if len(unique)!=1:
                requests.append({"date":d,"course":r["course"],"horses":[cards[h]["horse"] for h in sorted(ids)],"reason":"NO_UNIQUE_VALID_COMPLETE_SOURCE_MATCH","source_matches":selected,"valid_matches":len(unique)})
        finally:T.valid_field=prior_valid
    print("STAGE249_EXACT_REVIEWED_REPAIR",json.dumps({"reviewed_fields":len(evidence),"actions":actions,"requests":requests},default=str),flush=True)
    return actions,[],requests
