"""Use the previously verified RacingBrief table parser for exact result reconciliation.

Never treat a name match alone as proof. Require a dated, course/time-matched
provider field, identical starters, corroboration of every known outcome, and
equivalent published SPs where the provider supplied one. Do not retry denied
access here; the calling intake persists provider health by racing day.
"""
import copy
import re
import urllib.request
import urllib.error
from fractions import Fraction
from urllib.parse import urlparse
from bs4 import BeautifulSoup


def price(value):
    s=str(value or "").strip().lower()
    if s in ("evs","evens","even"):
        return Fraction(1)
    m=re.fullmatch(r"(\d+)/(\d+)(?:\s*[fjc]+)?",s)
    return Fraction(int(m[1]),int(m[2])) if m and int(m[2]) else None


def tables(html,I,url):
    soup=BeautifulSoup(html,"html.parser")
    result=[]
    for table in soup.select("table"):
        rows=[];bad=False
        for tr in table.select("tr"):
            cells=tr.find_all("td",recursive=False)
            if not cells:continue
            if len(cells)<3:bad=True;break
            pos=cells[0].get_text(" ",strip=True).upper()
            txt=cells[1].get_text(" ",strip=True)
            m=re.fullmatch(r"(.+?)\s*J:\s*(.+?)\s*·\s*T:\s*(.+?)(?:\s*·\s*beaten\s+([^·]+))?",txt)
            sp=price(cells[-1].get_text(" ",strip=True))
            if not m or sp is None:bad=True;break
            name,j,t,beaten=m.groups()
            if pos=="RR":pos="REF"
            row={"horse":name,"position":int(pos) if pos.isdecimal() else None,
                 "status":"ran" if pos.isdecimal() else pos,
                 "sp":str(sp.numerator)+"/"+str(sp.denominator),
                 "trainer":t,"jockey":j,"person_evidence":{"trainer":url,"jockey":url}}
            if beaten:row["overall_beaten"]=beaten
            if I.outcome(row)[0] in ("UNKNOWN","NR") or not j.strip() or not t.strip():bad=True;break
            rows.append(row)
        if not bad and rows and len({I.horse(h["horse"]) for h in rows})==len(rows):
            result.append(rows)
    return result


def match(I,base,rows,declared,now,url):
    old={I.horse(h["horse"]):h for h in base["runners"] if I.outcome(h)[0]!="NR"}
    actual={I.horse(h["horse"]):h for h in rows}
    if not old or len(old)!=sum(I.outcome(h)[0]!="NR" for h in base["runners"]) or set(old)!=set(actual):
        return None
    if any(I.outcome(h)[0]!="UNKNOWN" and I.outcome(h)!=I.outcome(actual[n]) for n,h in old.items()):
        return None
    for n,h in old.items():
        a,b=price(h.get("sp")),price(actual[n].get("sp"))
        if a is not None and a!=b:return None
        for k in ("trainer","jockey"):
            if h.get(k) and I.norm(h[k])!=I.norm(actual[n][k]):return None
    q=copy.deepcopy(base)
    q["runners"]=[]
    for h in base["runners"]:
        x=copy.deepcopy(h)
        if I.outcome(h)[0]!="NR":
            a=actual[I.horse(h["horse"])]
            if I.outcome(x)[0]=="UNKNOWN":x.update(position=a["position"],status=a["status"])
            for k in ("trainer","jockey"):
                if not x.get(k):
                    x[k]=a[k];x.setdefault("person_evidence",{})[k]=url
            if not x.get("sp"):x["sp"]=a["sp"]
            if not x.get("overall_beaten") and a.get("overall_beaten"):x["overall_beaten"]=a["overall_beaten"]
        q["runners"].append(x)
    q["external_verification"]={**q["external_verification"],"corroborating_result_url":url,"explicit_finishing_states":True}
    return q if I.validate(q,declared,now) is None else None


# Shared per-run cache: no repeated request to a denied endpoint, even when
# multiple corrective paths need the same public result day.
_DAY_TABLES={}
def day_tables(I,day,errors):
    if day in _DAY_TABLES:return _DAY_TABLES[day]
    url="https://racingbrief.com/results/"+day
    parsed=[]
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"Racing history validation/1.0","Accept":"text/html"})
        with urllib.request.urlopen(req,timeout=30) as f:
            if urlparse(f.url).hostname not in ("racingbrief.com","www.racingbrief.com"):
                errors.append("ALTERNATE_PUBLIC_SOURCE_REDIRECT")
            else:parsed=tables(f.read(),I,url)
    except (OSError,ValueError) as e:
        errors.append("ALTERNATE_PUBLIC_SOURCE_"+str(getattr(e,"code",type(e).__name__)))
    _DAY_TABLES[day]=parsed
    return parsed


def reviewed_people_rows(I,day,rid,declared,rows):
    """Only override a rider on an exact date/race/runner and two-source fact.
    All callers match the complete field; this is not a global person alias."""
    doc=I.read(I.DATA/("stage249-terminal-review-"+day+".json"),I.read(I.DATA/"stage249-sunday-results-review.json",{}))
    if doc.get("result_day")!=day:return rows
    out=copy.deepcopy(rows)
    off=I.moment(declared[0]["race_time"])
    for spec in doc.get("people",[]):
        if spec.get("race_id")!=rid or I.course(spec.get("course"))!=I.course(declared[0]["course"]) or spec.get("time")!=off.strftime("%H:%M"):continue
        urls=spec.get("sources",[])
        if len({urlparse(u).hostname for u in urls if urlparse(u).scheme=="https"})<2:continue
        wanted=I.horse(spec["horse"])
        if sum(I.horse(h["horse"])==wanted for h in declared)!=1:continue
        matches=[h for h in out if I.horse(h["horse"])==wanted]
        if len(matches)!=1:continue
        h=matches[0]
        if I.outcome(h)!=("FINISHED",spec["position"]):continue
        if h.get("sp") not in (None,"") and not I.metadata_equal("sp",h["sp"],spec["sp"]):continue
        previous=h.get("jockey")
        h["jockey"]=spec["jockey"]
        h.setdefault("person_evidence",{})["jockey"]=urls
        if previous!=h["jockey"]:
            h.setdefault("reviewed_person_corrections",[]).append({"field":"jockey","previous":previous,"accepted":h["jockey"],"sources":urls})
    for spec in doc.get("people_fill_fields",[]):
        if spec.get("race_id")!=rid or I.course(spec.get("course"))!=I.course(declared[0]["course"]) or spec.get("time")!=off.strftime("%H:%M"):continue
        urls=spec.get("sources",[])
        if len({urlparse(u).hostname for u in urls if urlparse(u).scheme=="https"})<2:continue
        expected={I.horse(h["horse"]):h for h in spec["starters"]}
        nonrunners={I.horse(n) for n in spec["nonrunners"]}
        card={I.horse(h["horse"]):h for h in declared}
        actual={I.horse(h["horse"]):h for h in out}
        if len(expected)!=len(spec["starters"]) or len(card)!=len(declared) or len(actual)!=len(out):continue
        if set(expected)&nonrunners or set(expected)|nonrunners!=set(card):continue
        if set(actual)-set(expected)-nonrunners or set(expected)-set(actual):continue
        if any(I.outcome(actual[n])[0]!="NR" for n in nonrunners&set(actual)):continue
        def state(e):
            v=e["outcome"]
            return ("FINISHED",v) if isinstance(v,int) else (v,None)
        if any(I.outcome(actual[n])!=state(e) for n,e in expected.items()):continue
        # A reviewed result gives actual people; prefer exact declaration
        # spelling only when it is among those independently confirmed.
        changes=[]
        for n,e in expected.items():
            h=actual[n]
            # Exact published SP can supersede only the two explicitly reviewed
            # rounded representations, and only after full field identity/outcomes match.
            review=e.get("sp_review")
            if review:
                purls=review.get("sources",[])
                accepted=review.get("accepted")
                old=h.get("sp")
                if len({urlparse(u).hostname for u in purls if urlparse(u).scheme=="https"})>=2 and price(accepted) is not None and old not in (None,"") and any(I.metadata_equal("sp",old,v) for v in review["retained_values"]):
                    h["sp"]=accepted
                    h.setdefault("reviewed_sp_corrections",[]).append({"previous":old,"accepted":accepted,"sources":purls})
                    changes.append({"horse":h["horse"],"field":"sp","previous":old,"accepted":accepted})
            for k in ("trainer","jockey"):
                variants=e[k+"_names"]
                if h.get(k):continue
                v=card[n].get(k)
                accepted=v if v and any(I.metadata_equal(k,v,a) for a in variants) else variants[0]
                h[k]=accepted;h.setdefault("person_evidence",{})[k]=urls
                changes.append({"horse":h["horse"],"field":k,"accepted":accepted})
        if changes:print("STAGE249_REVIEWED_PEOPLE_FILL",rid,changes,flush=True)
    return out


def apply_reviewed_people(I,day,groups,records,now):
    """Validate race and starter identity before applying source-specific
    actual rider corrections. Preserve all unrelated fields."""
    corrected=[]
    for r in records:
        matches=[(rid,g) for rid,g in groups.items() if I.validate(r,g,now) is None]
        if len(matches)!=1:
            corrected.append(r);continue
        rid,g=matches[0]
        q=copy.deepcopy(r)
        q["runners"]=reviewed_people_rows(I,day,rid,g,q["runners"])
        corrected.append(q)
    return corrected


def apply_official_amendments(I,day,groups,candidates,now):
    """Apply a two-source, full-field official amendment to a matched provider
    candidate only. No generic rank overrides, no fabricated race."""
    doc=I.read(I.DATA/("stage249-official-results-"+day+".json"),{})
    if doc.get("result_day")!=day:return candidates
    updated=list(candidates)
    for spec in doc.get("amendments",[]):
        rid=spec["race_id"]
        if rid not in groups:continue
        g=groups[rid]; off=I.moment(g[0]["race_time"])
        if off>now or off.strftime("%H:%M")!=spec["time"] or I.course(g[0]["course"])!=I.course(spec["course"]):continue
        urls=spec["sources"]
        if len({urlparse(u).hostname for u in urls if urlparse(u).scheme=="https"})<2:continue
        expected={I.horse(h["horse"]):h for h in spec["runners"]}
        if len(expected)!=len(spec["runners"]) or set(expected)!={I.horse(h["horse"]) for h in g}:continue
        old={I.horse(n):tuple(v) for n,v in spec["original_outcomes"].items()}
        if set(old)!=set(expected):continue
        for idx,r in enumerate(updated):
            if r.get("date")!=day or I.course(r.get("course"))!=I.course(spec["course"]) or not r.get("external_verification",{}).get("source_race_id"):continue
            t=I.moment(r.get("off_dt") or r.get("race_time"))
            if not t or abs((t-off).total_seconds())>720:continue
            q=copy.deepcopy(r);by={I.horse(h["horse"]):h for h in q["runners"]}
            # Explicitly confirmed nonrunner may be absent from a provider result.
            for n in set(expected)-set(by):
                if I.outcome(expected[n])[0]=="NR":
                    h={"horse":expected[n]["horse"],"position":None,"status":"NR"}
                    q["runners"].append(h);by[n]=h
            if len(by)!=len(q["runners"]) or set(by)!=set(expected):continue
            if any(I.outcome(by[n]) not in (old[n],I.outcome(expected[n])) for n in expected):continue
            if any(by[n].get("sp") not in (None,"") and I.outcome(expected[n])[0]!="NR" and not I.metadata_equal("sp",by[n]["sp"],expected[n]["sp"]) for n in expected):continue
            for n,h in by.items():
                p=expected[n]; st,pos=I.outcome(p)
                if I.outcome(h)!=(st,pos):h.update(position=pos,status=st,terminal_evidence=urls)
                if st!="NR":
                    for k in ("trainer","jockey","sp"):
                        # Full actual person and price independently reviewed.
                        h[k]=p[k]
                        h.setdefault("person_evidence",{})[k]=urls
                    # Published finish-order distances remain physical margins,
                    # not a new invented distance for the stewards' placement.
                    if p.get("overall_beaten") is not None:h["overall_beaten"]=p["overall_beaten"]
            if I.validate(q,g,now) is not None:continue
            q["external_verification"]={**q["external_verification"],"official_amendment_sources":urls,"official_amendment":spec["reason"]}
            updated[idx]=q
            print("OFFICIAL_FULL_FIELD_AMENDMENT_VERIFIED",rid,flush=True)
    return updated


def reviewed_candidates(I,day,groups,candidates,now,errors,allow_remote=True):
    """Retained exact human-reviewed terminal outcomes; validate full field
    before admitting any changed candidate. Add absent race only on a second
    source exact match to the independently reviewed full field and SP list."""
    candidates=apply_official_amendments(I,day,groups,candidates,now)
    doc=I.read(I.DATA/("stage249-terminal-review-"+day+".json"),I.read(I.DATA/"stage249-sunday-results-review.json",{}))
    if doc.get("result_day")!=day:return candidates
    actions=[]
    updated=list(candidates)
    for spec in doc.get("terminal",[]):
        rid=spec["race_id"]
        if rid not in groups:continue
        g=groups[rid]
        if I.course(g[0]["course"])!=I.course(spec["course"]) or I.moment(g[0]["race_time"]).strftime("%H:%M")!=spec["time"]:continue
        if len({urlparse(u).hostname for u in spec.get("sources",[]) if urlparse(u).scheme=="https"})<2:continue
        fixes={I.horse(h):v for h,v in spec["states"].items()}
        for idx,r in enumerate(updated):
            if r.get("date")!=day or I.course(r.get("course"))!=I.course(spec["course"]):continue
            t=I.moment(r.get("off_dt") or r.get("race_time"))
            if not t or abs((t-I.moment(g[0]["race_time"])).total_seconds())>720:continue
            q=copy.deepcopy(r);by={I.horse(h["horse"]):h for h in q["runners"]}
            if not set(fixes)<=set(by) or len(by)!=len(q["runners"]):continue
            if any(I.outcome(by[n])[0] not in ("UNKNOWN",v) for n,v in fixes.items()):continue
            for n,v in fixes.items():
                if I.outcome(by[n])[0]=="UNKNOWN":by[n].update(position=None,status=v,terminal_evidence=spec["sources"])
            if I.validate(q,g,now) is not None:continue
            q["external_verification"]={**q["external_verification"],"reviewed_terminal_sources":spec["sources"]}
            updated[idx]=q;actions.append({"race_id":rid,"route":"EXACT_TERMINAL_EVIDENCE","states":spec["states"]})
    for spec in doc.get("full",[]):
        rid=spec["race_id"]
        if rid not in groups or not allow_remote:continue
        g=groups[rid];off=I.moment(g[0]["race_time"])
        if off>now or off.strftime("%H:%M")!=spec["time"] or I.course(g[0]["course"])!=I.course(spec["course"]):continue
        declared={I.horse(h["horse"]):h for h in g}
        nr={I.horse(x) for x in spec["nonrunners"]}
        expected={I.horse(h["horse"]):h for h in spec["runners"]}
        if len(expected)!=len(spec["runners"]) or set(expected)&nr or set(expected)|nr!=set(declared):continue
        opts=[]
        for rows in day_tables(I,day,errors):
            by={I.horse(h["horse"]):h for h in rows}
            if set(by)!=set(expected):continue
            if any(I.outcome(h)!=I.outcome(by[n]) or price(h["sp"])!=price(by[n]["sp"]) for n,h in expected.items()):continue
            opts.append(rows)
        if len(opts)!=1:continue
        q={"date":day,"course":g[0]["course"],"off_dt":off.isoformat(),"status":"final",
           "runners":[{**h,"horse":declared[I.horse(h["horse"])]["horse"]} for h in opts[0]]+
                     [{"horse":declared[n]["horse"],"position":None,"status":"NR"} for n in sorted(nr)],
           "source":"Independently reviewed complete public final result",
           "external_verification":{"source":"Sporting Life and RacingBrief corroborated final field","source_race_id":rid,
                                    "full_field_confirmed":True,"source_urls":[spec["source"],spec["corroborating_day_url"]]}}
        if I.validate(q,g,now) is None:
            q["runners"]=reviewed_people_rows(I,day,rid,g,q["runners"])
            updated.append(q);actions.append({"race_id":rid,"route":"TWO_SOURCE_COMPLETE_FIELD","starters":len(expected),"nonrunners":len(nr)})
    print("STAGE249_REVIEWED_RESULT_ACTIONS",actions,flush=True)
    return updated


def recover(I,day,groups,verified,held,candidates,now,errors):
    wanted={rid for rid,r in verified.items() if any(I.outcome(h)[0]!="NR" and not all(h.get(k) for k in ("trainer","jockey")) for h in r["runners"])}
    wanted|={x["race_id"] for x in held if x.get("reason")=="AWAITING_VERIFIED_COMPLETE_FIELD"}
    wanted&=set(groups)
    if not wanted:return []
    url="https://racingbrief.com/results/"+day
    parsed=day_tables(I,day,errors)
    actions=[]
    for rid in sorted(wanted):
        g=groups[rid]
        if I.moment(g[0]["race_time"])>now:continue
        options=[]
        pool=[verified[rid]] if rid in verified else candidates
        for base in pool:
            if base.get("date")!=day or I.course(base.get("course"))!=I.course(g[0]["course"]):continue
            t=I.moment(base.get("off_dt") or base.get("race_time"))
            if not t or abs((t-I.moment(g[0]["race_time"])).total_seconds())>720:continue
            if not base.get("external_verification",{}).get("source_race_id"):continue
            for rows in parsed:
                q=match(I,base,reviewed_people_rows(I,day,rid,g,rows),g,now,url)
                if q is not None:options.append(q)
        unique={I.digest(q):q for q in options}
        if len(unique)!=1:continue
        q=next(iter(unique.values()))
        # No duplicate provider result assignment; preserve conflict holds.
        key=str(q["external_verification"]["source_race_id"])
        if any(other!=rid and str(r["external_verification"]["source_race_id"])==key for other,r in verified.items()):continue
        if any(x.get("race_id")==rid and x.get("reason")!="AWAITING_VERIFIED_COMPLETE_FIELD" for x in held):continue
        verified[rid]=q
        held[:]=[x for x in held if x.get("race_id")!=rid]
        actions.append({"race_id":rid,"source":url,"status":"EXACT_CORROBORATED_FULL_FIELD"})
    print("STAGE249_ALTERNATE_RESULTS",{"parsed_tables":len(parsed),"recovered_fields":len(actions)},flush=True)
    return actions


def resolve_conflicts(I,day,groups,old,candidates,verified,held,changes,now,errors):
    """Resolve held fields only with a unique public complete field and
    corroborated conflicting facts. Never accept a changed positive rank or
    runner set; explicit terminal corrections require reviewed evidence.
    Keep unresolved cases on the queue, and record each accepted difference."""
    wanted={x["race_id"]:x for x in held if x.get("reason") in
            ("CONFLICTING_FINAL_OUTCOMES","CONFLICTING_FINAL_METADATA","PRIOR_VERIFIED_FIELD_RECHECK_REQUIRED")}
    if not wanted:return []
    parsed=day_tables(I,day,errors)
    if not parsed:return []
    doc=I.read(I.DATA/"stage249-sunday-results-review.json",{})
    if doc.get("result_day")!=day:doc={}
    terminals={x["race_id"]:x for x in doc.get("terminal",[])}
    full={x["race_id"]:x for x in doc.get("full",[])}
    actions=[]
    for rid,label in sorted(wanted.items()):
        g=groups[rid];off=I.moment(g[0]["race_time"])
        if off>now:continue
        pool=[]
        for r in [*candidates,*([old[rid]] if rid in old else [])]:
            if r.get("date")!=day or I.course(r.get("course"))!=I.course(g[0]["course"]):continue
            t=I.moment(r.get("off_dt") or r.get("race_time"))
            if not t or abs((t-off).total_seconds())>720:continue
            if I.validate(r,g,now) is not None:continue
            if not r.get("external_verification",{}).get("source_race_id"):continue
            pool.append(r)
        if not pool:continue
        def starters(r):return {I.horse(h["horse"]):h for h in r["runners"] if I.outcome(h)[0]!="NR"}
        maps=[starters(r) for r in pool]
        names=set(maps[0])
        if not names or any(set(x)!=names for x in maps):continue
        pub=[{I.horse(h["horse"]):h for h in rr} for rr in parsed if {I.horse(h["horse"]) for h in rr}==names]
        if len(pub)!=1:continue
        public={I.horse(h["horse"]):h for h in reviewed_people_rows(I,day,rid,g,list(pub[0].values()))}
        if not all(all(public[n].get(k) not in (None,"") for k in ("trainer","jockey","sp")) for n in names):continue
        spec=terminals.get(rid)
        fspec=full.get(rid)
        explicit={}
        source_urls=[]
        if spec and I.course(spec["course"])==I.course(g[0]["course"]) and spec["time"]==off.strftime("%H:%M"):
            urls=spec.get("sources",[])
            if len({urlparse(u).hostname for u in urls if urlparse(u).scheme=="https"})>=2:
                explicit={I.horse(n):v for n,v in spec["states"].items()};source_urls=urls
        if fspec and I.course(fspec["course"])==I.course(g[0]["course"]) and fspec["time"]==off.strftime("%H:%M"):
            expected={I.horse(h["horse"]):h for h in fspec["runners"]}
            # Full independently reviewed specification must match every
            # published outcome and price, not just the disputed horse.
            if set(expected)==names and all(I.outcome(expected[n])==I.outcome(public[n]) and price(expected[n].get("sp"))==price(public[n].get("sp")) for n in names):
                explicit.update({n:I.outcome(h)[0] for n,h in expected.items() if I.outcome(h)[0]!="FINISHED"})
                source_urls.extend([fspec["source"],fspec["corroborating_day_url"]])
        adjustments=[];bad=False
        # A conflicting field can be resolved only if all positive finishes
        # and all other nonfinishers agree with the independent published field.
        for n in sorted(names):
            p=I.outcome(public[n]);states={I.outcome(x[n]) for x in maps}
            if states=={p}:continue
            if any(v[0]=="FINISHED" for v in states|{p}) or explicit.get(n)!=p[0] or not source_urls:
                bad=True;break
            adjustments.append({"horse":public[n]["horse"],"field":"outcome","retained_values":sorted(str(v) for v in states),"accepted":p[0],"sources":source_urls})
        if bad:continue
        # Choose the prior valid field if available, preserving all good data.
        base=old.get(rid)
        if not base or I.validate(base,g,now) is not None:base=max(pool,key=lambda r:sum(bool(h.get(k)) for h in r["runners"] for k in ("trainer","jockey","sp","overall_beaten")))
        q=copy.deepcopy(base);qmap=starters(q)
        for n in sorted(names):
            x=qmap[n];p=public[n];st=I.outcome(p)
            if I.outcome(x)!=st:
                x.update(status=st[0],position=st[1],terminal_evidence=source_urls)
            for k in ("trainer","jockey","sp","overall_beaten"):
                vals=[m[n][k] for m in maps if m[n].get(k) not in (None,"")]
                unique=[]
                for v in vals:
                    if not any(I.metadata_equal(k,v,u) for u in unique):unique.append(v)
                pv=p.get(k)
                if len(unique)>1:
                    # An independent published result must affirm one of the
                    # conflicting values. Do not select by majority or recency.
                    match=[v for v in unique if pv not in (None,"") and I.metadata_equal(k,pv,v)]
                    if len(match)!=1:bad=True;break
                    x[k]=match[0]
                    adjustments.append({"horse":p["horse"],"field":k,"retained_values":unique,"accepted":match[0],"source":"https://racingbrief.com/results/"+day})
                elif len(unique)==1 and x.get(k) in (None,""):
                    x[k]=unique[0]
                elif not unique and pv not in (None,""):
                    x[k]=pv
                    x.setdefault("person_evidence",{})[k]="https://racingbrief.com/results/"+day
                # SP must agree with published data even when only one source
                # supplied it; preserve unknown or genuinely conflicting fields.
                if k=="sp" and not I.metadata_equal(k,x.get(k),pv):bad=True;break
            if bad:break
        if bad or I.validate(q,g,now) is not None:continue
        if any(not all(h.get(k) for k in ("trainer","jockey","sp")) for h in q["runners"] if I.outcome(h)[0]!="NR"):continue
        key=str(q["external_verification"]["source_race_id"])
        if any(other!=rid and str(rr["external_verification"]["source_race_id"])==key for other,rr in verified.items()):continue
        q["external_verification"]={**q["external_verification"],"conflict_resolution":{"published_field":"https://racingbrief.com/results/"+day,"terminal_sources":source_urls,"adjustments":adjustments}}
        verified[rid]=q
        held[:]=[x for x in held if x["race_id"]!=rid]
        changes[:]=[x for x in changes if x["race_id"]!=rid]
        actions.append({"race_id":rid,"status":"PUBLISHED_EXACT_CONFLICT_RESOLVED","adjustments":adjustments})
    print("STAGE249_CONFLICT_RESOLUTION",actions,flush=True)
    return actions


def selftest(I):
    import datetime as D
    day="2026-12-06";off=day+"T13:00:00+00:00";now=I.moment(day+"T14:00:00+00:00")
    g=[dict(date=day,course="Test",race_id="r",horse_id=str(i),horse=n,race_time=off,type="Hurdle",number=str(i)) for i,n in enumerate(("Alpha","Bravo"),1)]
    b=dict(date=day,course="Test",off_dt=off,status="final",runners=[dict(horse="Alpha",position=1,status="ran",sp="2/1"),dict(horse="Bravo",position=None,status="ran",sp="3/1")],external_verification={"source_race_id":"x"})
    html="<table><tr><td>1</td><td>Alpha J: John · T: Jane</td><td>2/1</td></tr><tr><td>PU</td><td>Bravo J: Paul · T: Mary</td><td>3/1</td></tr></table>"
    rows=tables(html,I,"https://racingbrief.com/results/"+day)[0]
    q=match(I,b,rows,g,now,"https://racingbrief.com/results/"+day)
    assert q and q["runners"][0]["trainer"]=="Jane" and I.outcome(q["runners"][1])==("PU",None)
    assert match(I,b,rows[:-1],g,now,"test") is None
    wrong=copy.deepcopy(rows);wrong[0]["sp"]="4/1"
    assert match(I,b,wrong,g,now,"test") is None
    wrong=copy.deepcopy(rows);wrong[0]["position"]=2
    assert match(I,b,wrong,g,now,"test") is None
    # Metadata dispute: choose only the value corroborated independently.
    import tempfile
    from pathlib import Path
    olddata=I.DATA
    a=copy.deepcopy(q);a["runners"][0]["trainer"]="Other Trainer"
    badfield=copy.deepcopy(q);badfield["runners"][0]["sp"]="5/1"
    with tempfile.TemporaryDirectory() as td:
        try:
            I.DATA=Path(td);_DAY_TABLES[day]=rows and [rows]
            held=[{"race_id":"r","reason":"CONFLICTING_FINAL_METADATA"}];changes=[{"race_id":"r","field":"trainer"}]
            ver={}
            actions=resolve_conflicts(I,day,{"r":g},{"r":a},[q],ver,held,changes,now,[])
            assert len(actions)==1 and not held and not changes and ver["r"]["runners"][0]["trainer"]=="Jane"
            held=[{"race_id":"r","reason":"CONFLICTING_FINAL_METADATA"}];changes=[];ver={}
            assert not resolve_conflicts(I,day,{"r":g},{"r":badfield},[],ver,held,changes,now,[])
            assert held and not ver
        finally:
            I.DATA=olddata;_DAY_TABLES.pop(day,None)
    print("Stage249 exact public results fallback tests passed")
