"""One-off Stage462 independent public evidence. Fail closed; do not retry denials.
Only explicit history statements, exact pedigree and date-matched results count.
"""
import collections as C
import datetime as D
import json
import pathlib as P
import re
import sys
import urllib.request
import urllib.error
from urllib.parse import urljoin, urlparse, unquote
from bs4 import BeautifulSoup
from scripts import stage248_form_hpr as R, stage32_form_rebuild as F
from scripts import stage248_incremental_results as J
from scripts import stage249_results_fallback as B
T=R.T
TARGET="2026-12-22"
START="2026-12-08"
END="2026-12-21"
ROOT=P.Path("stage462-review")
ROOT.mkdir(exist_ok=True)
BLOCKED=set()
CACHE={}
ERRORS=[]
def get(url):
    host=urlparse(url).hostname
    if url in CACHE:return CACHE[url]
    if host in BLOCKED:return None
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"Racing history validation/1.0","Accept":"text/html"})
        with urllib.request.urlopen(req,timeout=22) as r:
            if urlparse(r.url).hostname!=host:raise ValueError("unexpected redirect")
            doc=BeautifulSoup(r.read(6000000),"html.parser")
            CACHE[url]=doc
            return doc
    except (OSError,ValueError) as e:
        code=getattr(e,"code",None)
        if code in (401,402,403,406,429):BLOCKED.add(host)
        ERRORS.append({"url":url,"error":str(code or type(e).__name__)})
        CACHE[url]=None
        return None
def key(s):return re.sub(r"[^a-z0-9]","",re.sub(r"\s*\([A-Z]{2,3}\)\s*$","",str(s or ""),flags=re.I).lower())
def links(doc,url,pattern):
    if doc is None:return []
    out=[]
    for a in doc.select("a[href]"):
        u=urljoin(url,a["href"])
        if urlparse(u).hostname!=urlparse(url).hostname or not re.search(pattern,urlparse(u).path):continue
        out.append((a.get_text(" ",strip=True),u,a))
    return out
MEETINGS={"lingfield":("31","lingfield","Lingfield"),"sedgefield":("57","sedgefield","Sedgefield"),"wolverhampton":("513","wolverhampton-aw","Wolverhampton")}
def cards(active):
    done=set()
    for h in active:
        k=key(h["course"])
        if k.endswith("aw"):k=k[:-2]
        if k in done or k not in MEETINGS:continue
        done.add(k)
        i,slug,ir=MEETINGS[k]
        yield "https://www.racingpost.com/racecards/"+i+"/"+slug+"/"+TARGET+"/"
        yield "https://www.irishracing.com/racecards/Tue-22nd-December-2026/"+ir
def explicit_pedigree(doc,h):
    if doc is None or not all(h.get(x) for x in ("horse","sire","dam")):return False
    # The profile heading and separately labeled sire/dam or pedigree anchors
    # must identify the exact horse; a random text occurrence is insufficient.
    heading=doc.select("h1")
    if len(heading)!=1 or key(re.sub(r"\s*[-–]\s*Horse Profile.*$","",heading[0].get_text(" ",strip=True),flags=re.I))!=key(h["horse"]):return False
    txt=doc.get_text(" ",strip=True)
    for label,field in (("sire","sire"),("dam","dam")):
        matches=re.findall(r"\b"+label+r"\s*:?\s*([^|•]{1,65})",txt,re.I)
        if not any(re.match(r"^\s*"+re.escape(str(h[field]))+r"(?:\s*\([A-Z]{2,3}\)|\s*\(|\s+|$)",x,re.I) for x in matches):return False
    return True
def atr_card(h):
    course=key(h["course"]).removesuffix("aw")
    if course not in MEETINGS:return None
    try:off=D.datetime.fromisoformat(h["race_time"].replace("Z","+00:00")).strftime("%H%M")
    except (ValueError,TypeError):return None
    # Public racecard path with exact dated scheduled time.
    return "https://www.attheraces.com/racecard/"+MEETINGS[course][2]+"/22-December-2026/"+off
def atr_debut(h):
    cu=atr_card(h)
    if not cu:return None
    doc=get(cu)
    if doc is None:return None
    for name,u,anchor in links(doc,cu,r"/form/horse/"):
        if key(name)!=key(h["horse"]):continue
        profile=get(u)
        if profile is None or not explicit_pedigree(profile,h):continue
        txt=profile.get_text(" ",strip=True)
        # Exact lifetime aggregates, rather than a blank or unloaded form tab.
        if (re.search(r"All Flat Races\s+0\s+0",txt,re.I) and re.search(r"All Jumps Races\s+0\s+0",txt,re.I)):
            return [cu,u]
        # An explicit debut statement from the runner's own racecard section,
        # not a general preview or a debut for a different stable/discipline.
        for parent in list(anchor.parents)[:6]:
            names={key(n) for n,v,a in links(parent,cu,r"/form/horse/") if n.strip()}
            if names!={key(h["horse"])}:continue
            local=parent.get_text(" ",strip=True)
            if re.search(r"\b(?:racecourse debut|unraced|making (?:his|her) (?:racecourse )?debut|first racecourse start)\b",local,re.I) and not re.search(r"\b(?:stable|hurdling|chase|handicap|yard|seasonal|Flat|jumps) debut\b",local,re.I):
                return [cu,u]
    return None
def dated_scope(h,g,cardurls):
    expected=g.get("expected")
    if not expected or expected>=TARGET:return None
    d=D.date.fromisoformat(expected)
    # Only a precise dated record plus an explicit Rules-debut/zero-Rules
    # statement supports an excluded start without earlier Rules activity.
    dates=[d.strftime("%d%b%y"),d.strftime("%d %b %Y"),d.strftime("%d/%m/%Y"),d.isoformat()]
    for cu in cardurls:
        for name,u,a in links(get(cu),cu,r"/(?:profile/horse|horse|form/horse)/"):
            if key(name)!=key(h["horse"]):continue
            base=get(u)
            if not explicit_pedigree(base,h):continue
            profiles=[(u,base)]
            for _,v,_ in links(base,u,r"/profile/horse/[^/]+/[^/]+/form/?$"):
                if v!=u:
                    sub=get(v)
                    if sub is not None:profiles.append((v,sub))
            for v,doc in profiles:
                txt=doc.get_text(" ",strip=True)
                stated=bool(re.search(r"\b(?:makes? (?:his |her )?(?:British or Irish |British and Irish )?rules debut|first start under rules|first run under rules|no previous runs under rules|under rules total\s+0\s+0)\b",txt,re.I))
                if not stated:continue
                for tr in doc.select("tr"):
                    row=tr.get_text(" ",strip=True)
                    if not any(x.lower() in row.lower() for x in dates):continue
                    if re.search(r"\b(?:point.to.point|PTP|P2P)\b",row,re.I):
                        cls="POINT_TO_POINT_EXCLUDED"
                    elif re.search(r"\b(?:French Rules|France|\(FR\))\b",row,re.I) and re.search(r"\b(?:British|Irish|UK)\s+(?:and Irish\s+)?rules debut\b",txt,re.I):
                        cls="FRENCH_FORM_EXCLUDED"
                    else:continue
                    return {**{k:h[k] for k in ("horse_id","horse","sire","dam")},"date":expected,"classification":cls,"verified_by":"provider_crosscheck","sources":list(dict.fromkeys([cu,u,v])),"earlier_rules_reviewed":True,"detail":"Exact pedigree and current declaration linked to profile; explicit dated excluded start and explicit Rules debut or zero Rules starts. Final canonical readback requires no earlier eligible run."}
    return None
def scope(active,work,previous):
    proof=[];holds=[]
    by={str(h["horse_id"]):h for h in active}
    # Reuse a reviewed prior exclusion only when exact identity, classification
    # date and prior Rules history match. Never carry a prior debut forward.
    prior={str(e["horse_id"]):e for e in previous if e["classification"]!="VERIFIED_DEBUTANT"}
    cardurls=list(cards(active))
    for h in active:
        k=key(h["course"]).removesuffix("aw")
        if k not in MEETINGS:continue
        try:off=D.datetime.fromisoformat(h["race_time"].replace("Z","+00:00")).strftime("%H%M")
        except (ValueError,TypeError):continue
        u="https://www.irishracing.com/racecards/Tue-22nd-Dec-2026/"+MEETINGS[k][2]+"/"+off
        if u not in cardurls:cardurls.append(u)
    for g in work["form"]:
        h=by[str(g["horse_id"])]
        if g["status"]=="PENDING_SAME_DAY_RESULT":continue
        ident={k:h[k] for k in ("horse_id","horse","sire","dam")}
        p=prior.get(str(h["horse_id"]))
        if p and p.get("date")==g.get("expected") and all(key(p.get(k))==key(h.get(k)) for k in ("horse","sire","dam")) and p.get("earlier_rules_reviewed") is True and p.get("prior_date")==g.get("eligible_latest"):
            proof.append(p);continue
        if g["status"]!="POSSIBLE_DEBUT" or g.get("expected") or g.get("eligible_starts"):
            routed=dated_scope(h,g,cardurls)
            if routed:proof.append(routed)
            else:holds.append({"horse":h["horse"],"status":g["status"],"reason":"No automatic exact dated scope or Rules-field proof"})
            continue
        found=[]
        for cu in cardurls:
            if found:break
            if "irishracing" in cu and re.search(r"/\d{4}$",cu):
                try:off=D.datetime.fromisoformat(h["race_time"].replace("Z","+00:00")).strftime("%H%M")
                except (ValueError,TypeError):continue
                if not cu.endswith("/"+off):continue
            c=get(cu)
            for name,u,a in links(c,cu,r"/(?:profile/horse|horse)/"):
                if key(name)!=key(h["horse"]):continue
                doc=get(u)
                if doc is None:continue
                visible=doc.get_text(" ",strip=True)
                if explicit_pedigree(doc,h) and ((re.search(r"\bNo race record for this horse\b",visible,re.I) and re.search(r"\bNo form for this horse\b",visible,re.I)) or re.search(r"\b(?:this horse has never raced|this horse is unraced|no previous racecourse starts)\b",visible,re.I)):
                    found.append((cu,u))
                # RP profile summary may link to its explicit form tab.
                for _,v,_ in links(doc,u,r"/profile/horse/[^/]+/[^/]+/form/?$"):
                    sub=get(v)
                    if sub is None:continue
                    txt=sub.get_text(" ",strip=True)
                    if explicit_pedigree(doc,h) and re.search(r"\bNo race record for this horse\b",txt,re.I) and re.search(r"\bNo form for this horse\b",txt,re.I):
                        found.append((cu,u,v))
        if not found:
            alt=atr_debut(h)
            if alt:found.append(alt)
        if found:
            urls=list(dict.fromkeys(found[0]))
            proof.append({**ident,"date":TARGET,"classification":"VERIFIED_DEBUTANT","verified_by":"provider_crosscheck","sources":urls,"detail":"Exact current card/profile identity and labeled sire/dam; explicit published debut statement or zero lifetime record, with no eligible canonical start. Final intake rechecks."})
        else:holds.append({"horse":h["horse"],"status":g["status"],"reason":"No explicit public debut confirmation with exact pedigree"})
    out={"scope_proofs":proof,"holds":holds,"errors":ERRORS,"denied_hosts":sorted(BLOCKED)}
    T.dump(ROOT/"scope.json",out)
    print("STAGE462_SCOPE_REVIEW",json.dumps(out),flush=True)
    return proof
def rate_evidence(spots,active,aliases,docs):
    alias={F.person_key(a):F.person_key(b) for a,b in aliases}
    def person(n):return alias.get(F.person_key(n),F.person_key(n))
    checks=[];holds=[]
    # A distinct public profile, linked from today's racecard, is preferred.
    # Require explicit dated result links spanning the full requested window.
    for s in spots:
        role=s["role"];name=s["name"];wanted=person(name)
        urls=set()
        candidates=list(cards(active))
        for h in active:
            if person(h.get(role))!=wanted:continue
            k=key(h["course"]).removesuffix("aw")
            if k not in MEETINGS:continue
            try:off=D.datetime.fromisoformat(h["race_time"].replace("Z","+00:00")).strftime("%H%M")
            except (ValueError,TypeError):continue
            candidates.append("https://www.irishracing.com/racecards/Tue-22nd-Dec-2026/"+MEETINGS[k][2]+"/"+off)
        for cu in dict.fromkeys(candidates):
            if "irishracing" not in cu:continue
            for n,u,a in links(get(cu),cu,r"/"+role+r"/"):
                if person(n)==wanted or person(unquote(urlparse(u).path.rstrip("/").split("/")[-2]).replace("-"," ").replace("_"," "))==wanted:urls.add(u)
        observed=None;evidence=[];detail=""
        for u in sorted(urls):
            d=get(u)
            if d is None:continue
            h=d.select("h1")
            if len(h)!=1 or person(re.sub(r"^(?:Trainer|Jockey)\s*[-–:]\s*","",re.sub(r"\s+(?:Trainer|Jockey|Form|Statistics)$","",h[0].get_text(" ",strip=True),flags=re.I),flags=re.I))!=wanted:continue
            found={};bad=False;dates=[]
            for n,v,a in links(d,u,r"/raceresults/"):
                m=re.search(r"/raceresults/[A-Za-z]+-(\d{1,2})(?:st|nd|rd|th)-([A-Za-z]{3})-(\d{4})/([^/]+)/(\d{4})",v)
                if not m:continue
                try:day=D.datetime.strptime(" ".join(m.group(i) for i in (1,2,3)),"%d %b %Y").date().isoformat()
                except ValueError:continue
                if not n or not re.match(r"\d{1,2}[A-Za-z]{3}\d{2}\b",n):continue
                dates.append(day)
                if not START<=day<=END:continue
                course=key(unquote(m.group(4)))
                # Explicit overseas venues are not UK/Irish Rules activity.
                if course in {"meydan","shatin","happyvalley","jebelali","abudhabi","riyadh","doha","chantilly","auteuil","deauville","longchamp","pau","cagnessurmer","fontainebleau"}:continue
                # Verify race is in independently matched dated UK/IE census.
                candidates=[r for r in docs[day]["results"] if key(r["course"]).removesuffix("aw")==course.removesuffix("aw")]
                if not candidates:bad=True;break
                pos=re.search(r"\b(\d+)(?:st|nd|rd|th)\s+of\s+\d+\b",n,re.I)
                terminal=re.search(r"\b(?:pulled up|fell|unseated|brought down|refused|ran out)\b",n,re.I)
                if re.search(r"\b(?:non-runner|non runner|NR)\b",n,re.I):continue
                if not pos and not terminal:bad=True;break
                # Confirm actual race time/runner for the dated result link; do not
                # infer a start from a different result on the same day.
                off=m.group(5)[:2]+":"+m.group(5)[2:]
                exact=[]
                for r in candidates:
                    if F.off_key(r.get("off_dt") or r.get("race_time") or r.get("off"))!=off:continue
                    pre=re.split(r"\b\d{1,2}-\d{1,2}\s*\[",n,maxsplit=1)[0]
                    for h in r["runners"]:
                        if J.outcome(h)[0]=="NR" or person(h.get(role))!=wanted:continue
                        if re.search(r"(?<![A-Za-z0-9])"+re.escape(h["horse"])+r"(?![A-Za-z0-9])",pre,re.I):exact.append(h)
                if len(exact)!=1 or (pos and J.outcome(exact[0])!=("FINISHED",int(pos.group(1)))) or (not pos and J.outcome(exact[0])[0] in ("FINISHED","UNKNOWN","NR")):bad=True;break
                # One trainer may have multiple starters in the same race.
                k=(v,n)
                found[k]=(day,1 if pos and int(pos.group(1))==1 else 0)
            if bad or not dates or min(dates)>=START:continue
            daily=[{"date":x["date"],"starts":sum(day==x["date"] for day,w in found.values()),"wins":sum(w for day,w in found.values() if day==x["date"])} for x in s["daily"]]
            if daily!=s["daily"]:continue
            observed=[len(found),sum(w for day,w in found.values())];evidence=[u]
            detail="Exact public profile identity; dated result links span before start of window; same UK/IE course scope and each daily starts/wins count independently matches.";break
        if observed is not None:
            checks.append({"role":role,"name":name,"scope":"UK_IRE_RULES","verified_by":"provider_crosscheck","expected":[s["starts"],s["wins"]],"observed":observed,"sources":evidence,"detail":detail})
        else:holds.append(s)
    # Secondary route: public result tables; match the complete independent
    # census and all actual identities/outcomes before counting any selected person.
    if holds:
        unmatched=[];public=[];sources=set();errors=[]
        for day in sorted(docs):
            if "racingbrief.com" in BLOCKED:break
            url="https://racingbrief.com/results/"+day
            html=get(url)
            if html is None:unmatched.append({"date":day,"reason":"Public data unavailable"});continue
            tbl=B.tables(str(html),J,url)
            unique=set()
            for r in docs[day]["results"]:
                if r.get("status")!="final" or str(r.get("region") or "").upper() not in ("","GB","IE","IRE","IRELAND"):continue
                known={J.horse(h["horse"]):h for h in r["runners"] if J.outcome(h)[0]!="NR"}
                opts=[]
                for idx,rows in enumerate(tbl):
                    by={J.horse(h["horse"]):h for h in rows}
                    if set(known)!=set(by) or idx in unique:continue
                    if any(J.outcome(known[k])!=J.outcome(by[k]) or any(person(known[k].get(role))!=person(by[k].get(role)) for role in ("trainer","jockey")) for k in known):continue
                    # If the same provider already supplied the archived result,
                    # these rows cannot serve as independent verification.
                    if "racingbrief.com" in json.dumps(r,default=str):continue
                    opts.append((idx,rows))
                if len(opts)!=1:unmatched.append({"date":day,"course":r["course"],"off":r.get("off_dt"),"reason":"Nonunique or nonindependent public field"});continue
                idx,rows=opts[0];unique.add(idx);sources.add(url)
                public.extend((day,h) for h in rows)
        T.dump(ROOT/"rate-fallback-diagnostics.json",{"holds":unmatched,"sources":sorted(sources),"errors":ERRORS})
        if not unmatched and len(sources)==14:
            for s in holds:
                rr=[(day,h) for day,h in public if person(h[s["role"]])==person(s["name"])]
                daily=[{"date":x["date"],"starts":sum(day==x["date"] for day,h in rr),"wins":sum(J.outcome(h)==("FINISHED",1) for day,h in rr if day==x["date"])} for x in s["daily"]]
                if daily==s["daily"]:
                    checks.append({"role":s["role"],"name":s["name"],"scope":"UK_IRE_RULES","verified_by":"provider_crosscheck","expected":[s["starts"],s["wins"]],"observed":[len(rr),sum(J.outcome(h)==("FINISHED",1) for day,h in rr)],"sources":sorted(sources),"detail":"Independent public full-field result tables, exact complete dated starter sets, outcomes and actual people matched to every UK/IE census field; independent daily counts agree."})
    out={"target":TARGET,"from":START,"as_of":END,"checks":checks,"errors":ERRORS,"denied_hosts":sorted(BLOCKED)}
    T.dump(ROOT/"rate-evidence.json",out)
    print("STAGE462_RATE_EXTERNAL_REVIEW",json.dumps(out),flush=True)
    assert len(checks)==5,"INDEPENDENT_RATE_EVIDENCE_INCOMPLETE"
    return out
