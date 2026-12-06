#!/usr/bin/env python3
"""Stage248: incremental all-discipline result intake; no production writes.

Persist the full declaration census, verified results and conflict queue across
runs. Only explicit final outcomes are accepted. Partial days are never marked
as complete in the authoritative history database.
"""
import argparse
import copy
import collections as C
import datetime as D
import hashlib
import json
import os
from pathlib import Path
import re
from zoneinfo import ZoneInfo
from scripts import rhp_stage74_external_gap_recovery as PE
from scripts.rhp_runner_eligibility import eligibility

TZ = ZoneInfo("Europe/Dublin")
UTC = D.timezone.utc
DATA = Path("data")
OUT = Path("stage248-output")
PRIOR = Path("stage248-prior")
NR = {"nr","nonrunner","withdrawn","scratched","dns","didnotstart","nonstarter"}
TERMINAL = {"pu":"PU","pulledup":"PU","f":"F","fell":"F","ur":"UR",
    "unseatedrider":"UR","bd":"BD","broughtdown":"BD","ro":"RO","ranout":"RO",
    "r":"REF","ref":"REF","refused":"REF","su":"SU","slippedup":"SU",
    "co":"CO","carriedout":"CO","dq":"DQ","dsq":"DQ","disqualified":"DQ"}

def read(p, default):
    return json.loads(p.read_text()) if p.is_file() else default

def write(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False)+"\n")

def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",",":"),ensure_ascii=False).encode()).hexdigest()

def norm(v):
    return PE.simple(v)

def horse(v):
    return PE.horse(v)

def course(v):
    k=PE.course(v)
    return {"kemptonpark":"kempton","bangor":"bangorondee","chelmsfordcity":"chelmsford"}.get(k,k)

def moment(v):
    d=PE.moment(v)
    return d.astimezone(TZ) if d else None

def outcome(row):
    raw=row.get("position")
    s=norm(row.get("status") or row.get("outcome"))
    t=norm(raw)
    if s in NR or t in NR:
        return ("NR",None) if raw in (None,"") or t in NR else ("UNKNOWN",None)
    if s in TERMINAL or t in TERMINAL:
        return (TERMINAL.get(s) or TERMINAL[t],None) if raw in (None,"") or t in TERMINAL else ("UNKNOWN",None)
    if not isinstance(raw,bool) and re.fullmatch(r"[1-9][0-9]*(?:\.0+)?",str(raw)):
        return ("FINISHED",int(float(raw)))
    return ("UNKNOWN",None)

def signature(r):
    # validate() separately proves each missing declaration is a withdrawal or
    # reserve. Sources may omit explicit NR rows but must agree on every starter.
    return sorted((horse(h["horse"]),*outcome(h)) for h in r["runners"] if outcome(h)[0]!="NR")

def metadata_equal(field,a,b):
    if str(a)==str(b):return True
    if field in ("trainer","jockey"):
        # Punctuation/case/spacing only, not initials or name substitutions.
        return bool(norm(a)) and norm(a)==norm(b)
    if field=="sp":
        from scripts.stage249_results_fallback import price
        x,y=price(a),price(b)
        return x is not None and x==y
    if field=="overall_beaten":
        from decimal import Decimal, InvalidOperation
        def length(value):
            v=str(value).strip().lower()
            m=re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:l|lengths?)?",v)
            if not m:return None
            try:return Decimal(m.group(1))
            except InvalidOperation:return None
        x,y=length(a),length(b)
        return x is not None and x==y
    return False

def discipline(rows):
    t=" ".join(str(h.get("type") or "").lower() for h in rows)
    surfaces={norm(h.get("surface")) for h in rows}
    if any(v in t for v in ("hurdle","chase","nh flat","nhf","national hunt","bumper","jump")):return "JUMPS"
    if surfaces and surfaces <= {"aw","allweather","synthetic","polytrack","tapeta","fibresand"}:return "AW"
    if "flat" in t and surfaces=={"turf"}:return "FLAT_TURF"
    return "UNCLASSIFIED"

def rows_from(doc):
    return doc.get("runners",[]) if isinstance(doc,dict) else []

def census(day, previous, archive, fresh):
    by={}
    for row in [*previous,*archive,*fresh]:
        if row.get("date")!=day or not row.get("race_id") or not row.get("horse_id") or not row.get("horse"):continue
        t=moment(row.get("race_time"))
        if not t or t.date().isoformat()!=day:continue
        key=(str(row["race_id"]),str(row["horse_id"]))
        old=by.get(key)
        # Keep last known pre-off runner eligibility when a completed card
        # labels every horse as RACE_NOT_RUNNING.
        if old and eligibility(row)=="RACE_NOT_RUNNING":
            row={**row,"race_status":old.get("race_status")}
        if old:
            # Preserve stable exact-ID pedigree when a refreshed card omits it.
            for k in ("sire","dam"):
                if not row.get(k) and old.get(k):row={**row,k:old[k]}
        by[key]=row
    grouped=C.defaultdict(list)
    for (rid,_),row in by.items():grouped[rid].append(row)
    return dict(grouped)

def validate(r, declared, now):
    if r.get("status")!="final":return "NOT_FINAL"
    t=moment(r.get("off_dt") or r.get("race_time"))
    clocks={moment(h["race_time"]) for h in declared}
    if None in clocks or len(clocks)!=1:return "DECLARATION_TIME_CONFLICT"
    scheduled=next(iter(clocks))
    if not t or t.date()!=scheduled.date() or abs((t-scheduled).total_seconds())>720 or t>now or scheduled>now:return "TIME_MISMATCH"
    if course(r.get("course"))!=course(declared[0].get("course")):return "COURSE_MISMATCH"
    rr=r.get("runners",[])
    names={horse(h.get("horse")):h for h in declared}
    actual={horse(h.get("horse")):h for h in rr}
    if not all(names) or not all(actual) or len(names)!=len(declared) or len(actual)!=len(rr):return "DUPLICATE_OR_EMPTY_NAME"
    if not actual or not set(actual)<=set(names):return "UNEXPECTED_RUNNER"
    # A missing runner needs explicit withdrawal/reserve evidence, not a
    # completed race flag, missing odds, or a guessed terminal outcome.
    if any(eligibility(names[n]) not in ("NON_RUNNER","RESERVE") for n in set(names)-set(actual)):return "MISSING_DECLARED_RUNNER"
    if any(eligibility(names[n])=="NON_RUNNER" and outcome(h)[0]!="NR" for n,h in actual.items()):return "NONRUNNER_CONFLICT"
    states=[outcome(h) for h in rr]
    ranks=sorted(p for s,p in states if p is not None)
    if any(s=="UNKNOWN" for s,p in states):return "UNKNOWN_TERMINAL_STATUS"
    if not ranks or any(n!=ranks.index(n)+1 for n in ranks):return "INCOMPLETE_FINISHING_ORDER"
    return None

def provider_result(r):
    if r.get("country") not in ("GB","IE") or r.get("status")!="final" or not PE.full_field(r) or not r.get("race_id"):return None
    t=moment(r.get("start_time"))
    if not t:return None
    runners=[]
    for h in PE.runners_of(r):
        if not isinstance(h,dict) or not PE.ext_name(h):return None
        s,p=outcome(h)
        row={"horse":PE.ext_name(h),"position":p,"status":s,"sp":PE.fractional(h.get("sp_fractional") or h.get("sp") or h.get("sp_decimal"))}
        for k in ("trainer","jockey","overall_beaten","comment"):
            value=h.get(k)
            if isinstance(value,dict):value=value.get("name") or value.get("full_name")
            if value not in (None,"") and not isinstance(value,(dict,list)):row[k]=value
        runners.append(row)
    return {"date":t.date().isoformat(),"course":r.get("venue_canonical") or r.get("venue"),
        "off_dt":t.isoformat(),"status":"final","region":r["country"],"runners":runners,
        "source":"verified PuntersEdge final results","external_verification":{"source":"PuntersEdge documented final full field","source_race_id":r["race_id"],"full_field_confirmed":True}}

def trusted(r):
    v=r.get("external_verification") or {}
    return (r.get("status")=="final" and v.get("full_field_confirmed") is True
        and bool(v.get("source_race_id")) and "puntersedge" in str(v.get("source","")).lower())

def reconcile(day, groups, old, candidates, now):
    verified={}; held=[]; future=[]; abandoned=[]; changes=[]
    for rid,declared in sorted(groups.items()):
        scheduled=moment(declared[0]["race_time"])
        label={"race_id":rid,"course":declared[0]["course"],"off":declared[0]["race_time"],"discipline":discipline(declared)}
        if scheduled>now:
            future.append(label);continue
        valid=[]; reasons=[]
        for r in candidates:
            if r.get("date")!=day or course(r.get("course"))!=course(label["course"]):continue
            t=moment(r.get("off_dt") or r.get("race_time"))
            if not t or abs((t-scheduled).total_seconds())>720:continue
            err=validate(r,declared,now)
            if err:reasons.append(err)
            else:valid.append(r)
        previous=old.get(rid)
        if previous:
            err=validate(previous,declared,now)
            if err:
                held.append({**label,"reason":"PRIOR_VERIFIED_FIELD_RECHECK_REQUIRED","details":[err]});continue
            valid.append(previous)
        sigs={digest(signature(r)) for r in valid}
        if len(sigs)>1:
            held.append({**label,"reason":"CONFLICTING_FINAL_OUTCOMES","details":sorted(sigs)});continue
        if valid:
            # Preserve accepted outcomes and existing metadata. Conflicting
            # reported people or margins must be reviewed, not silently changed.
            if previous:
                best=copy.deepcopy(previous)
                for candidate in valid:
                    a={horse(h["horse"]):h for h in best["runners"]}
                    b={horse(h["horse"]):h for h in candidate["runners"]}
                    if {n for n,h in a.items() if outcome(h)[0]!="NR"}!={n for n,h in b.items() if outcome(h)[0]!="NR"}:continue
                    for n in sorted(set(a)&set(b)):
                        if outcome(a[n])[0]=="NR":continue
                        for k in ("trainer","jockey","sp","overall_beaten"):
                            if a[n].get(k) not in (None,"") and b[n].get(k) not in (None,"") and not metadata_equal(k,a[n][k],b[n][k]):
                                changes.append({**label,"horse":a[n]["horse"],"field":k,"retained":a[n][k],"candidate":b[n][k],"reason":"METADATA_REVIEW_REQUIRED"})
                            elif a[n].get(k) in (None,"") and b[n].get(k) not in (None,""):
                                a[n][k]=b[n][k]
                if any(c["race_id"]==rid for c in changes):
                    held.append({**label,"reason":"CONFLICTING_FINAL_METADATA"});continue
            else:
                best=max(valid,key=lambda r:sum(bool(h.get(k)) for h in r["runners"] for k in ("trainer","jockey","sp","overall_beaten")))
            verified[rid]=best
        elif all(norm(h.get("race_status")) in ("abandoned","cancelled","canceled","void") for h in declared):
            abandoned.append(label)
        else:
            held.append({**label,"reason":"AWAITING_VERIFIED_COMPLETE_FIELD","details":sorted(set(reasons))})
    # A provider result may never be assigned to two races.
    used=C.defaultdict(list)
    for rid,r in verified.items():used[str(r["external_verification"]["source_race_id"])].append(rid)
    for ids in used.values():
        if len(ids)>1:
            for rid in ids:
                verified.pop(rid,None);held.append({"race_id":rid,"reason":"DUPLICATE_PROVIDER_RESULT"})
    return verified,held,future,abandoned,changes

def recover_actual_people(day,verified,errors):
    """Enrich only missing actual persons using a unique published final result.
    No pre-race jockey assumption; no request after access is denied.
    """
    import urllib.request,urllib.error
    from urllib.parse import urljoin,urlparse
    from bs4 import BeautifulSoup
    remaining={rid:r for rid,r in verified.items() if any(outcome(h)[0]!="NR" and not all(h.get(k) for k in ("trainer","jockey")) for h in r["runners"])}
    if not remaining:return []
    stopped=False;actions=[]
    def get(url):
        nonlocal stopped
        if stopped:return None
        try:
            q=urllib.request.Request(url,headers={"User-Agent":"Racing history validation/1.0","Accept":"text/html"})
            with urllib.request.urlopen(q,timeout=12) as f:
                if urlparse(f.url).hostname not in ("www.racingpost.com","racingpost.com"):return None
                return BeautifulSoup(f.read(),"html.parser")
        except urllib.error.HTTPError as e:
            errors.append("PUBLIC_RESULT_HTTP_"+str(e.code))
            if e.code in (401,402,403,406,429):stopped=True
        except (OSError,ValueError) as e:errors.append("PUBLIC_RESULT_"+type(e).__name__)
        return None
    page=get("https://www.racingpost.com/results/"+day+"/")
    if page is None:return []
    links=set()
    for a in page.select("a[href]"):
        u=urljoin("https://www.racingpost.com",a["href"]).split("?")[0]
        m=re.fullmatch(r"/results/\d+/([^/]+)/"+re.escape(day)+r"/\d+/?",urlparse(u).path)
        if m and urlparse(u).hostname=="www.racingpost.com":links.add((m.group(1),u))
    # Fetch only course pages for unresolved fields; cap requests per sweep.
    for slug,url in sorted(links)[:80]:
        if stopped:break
        wanted={rid:r for rid,r in remaining.items() if course(slug)==course(r["course"]) or course(slug.removesuffix("-aw"))==course(r["course"])}
        if not wanted:continue
        page2=get(url)
        if page2 is None:continue
        for table in page2.select("table"):
            actual=[];bad=False
            for tr in table.select("tr"):
                aa=tr.select('a[href*="/profile/horse/"]')
                if not aa:continue
                names={x.get_text(" ",strip=True) for x in aa if x.get_text(" ",strip=True)}
                cells=tr.find_all("td",recursive=False)
                if len(names)!=1 or not cells:bad=True;break
                m=re.match(r"^\s*(\d+|PU|UR|BD|RO|REF|DQ|SU|CO|F|NR)\b",cells[0].get_text(" ",strip=True),re.I)
                if not m:bad=True;break
                pos=m.group(1).upper();h={"horse":next(iter(names)),"position":int(pos) if pos.isdigit() else None,"status":"ran" if pos.isdigit() else pos}
                for k in ("trainer","jockey"):
                    vals={a.get_text(" ",strip=True) for a in tr.select('a[href*="/profile/'+k+'/"]') if a.get_text(" ",strip=True)}
                    if len(vals)==1:h[k]=next(iter(vals))
                actual.append(h)
            if bad or not actual:continue
            aa={horse(h["horse"]):h for h in actual if outcome(h)[0]!="NR"}
            counts={int(x) for x in re.findall(r"\b(\d+)\s+ran\b",page2.get_text(" ",strip=True),re.I)}
            if counts!={len(aa)} or len(aa)!=sum(outcome(h)[0]!="NR" for h in actual):continue
            matched=[]
            for rid,r in wanted.items():
                bb={horse(h["horse"]):h for h in r["runners"] if outcome(h)[0]!="NR"}
                if aa.keys()==bb.keys() and all(outcome(aa[n])==outcome(bb[n]) for n in aa):matched.append((rid,r,bb))
            if len(matched)!=1:continue
            rid,r,bb=matched[0]
            for n,h in bb.items():
                for k in ("trainer","jockey"):
                    if not h.get(k) and aa[n].get(k):
                        h[k]=aa[n][k];h.setdefault("person_evidence",{})[k]=url
                        actions.append({"race_id":rid,"horse":h["horse"],"field":k,"source_url":url})
            if all(all(h.get(k) for k in ("trainer","jockey")) for h in bb.values()):remaining.pop(rid,None)
            break
    return actions

def recover_published_meeting(day,groups,candidates,now,errors):
    """Use published weighed-in meeting results to complete known provider fields.
    Match exact declaration field, course, scheduled time, explicit starter count,
    and every known provider outcome; never infer unknown finishing states.
    """
    import urllib.request,urllib.error
    from urllib.parse import urlparse
    from bs4 import BeautifulSoup
    date=D.date.fromisoformat(day); bycourse=C.defaultdict(list)
    for rid,g in groups.items():
        t=moment(g[0]["race_time"])
        if t and t<=now:bycourse[course(g[0]["course"])].append((rid,g))
    extra=[];stop=False
    def parse_position(v):
        m=re.fullmatch(r"(\d+)(?:st|nd|rd|th)?",v,re.I)
        if m:return ("FINISHED",int(m.group(1)))
        n=norm(v)
        if n in NR:return ("NR",None)
        if n in TERMINAL:return (TERMINAL[n],None)
        return None
    for co,fields in sorted(bycourse.items()):
        if stop:break
        slug={"bangorondee":"bangor-on-dee"}.get(co,co)
        if not re.fullmatch(r"[a-z0-9-]+",slug):continue
        url="https://www.horseracing.net/results/"+slug+"/"+date.strftime("%d-%m-%y")
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"Racing history validation/1.0","Accept":"text/html"})
            with urllib.request.urlopen(req,timeout=12) as f:
                if urlparse(f.url).hostname not in ("www.horseracing.net","horseracing.net"):continue
                soup=BeautifulSoup(f.read(),"html.parser")
        except urllib.error.HTTPError as e:
            errors.append("MEETING_RESULT_HTTP_"+str(e.code))
            if e.code in (401,402,403,406,429):stop=True
            continue
        except (OSError,ValueError) as e:
            errors.append("MEETING_RESULT_"+type(e).__name__);continue
        for heading in soup.find_all("h2"):
            m=re.fullmatch(r"(.+?)\s+(\d\d:\d\d)\s+Result",heading.get_text(" ",strip=True),re.I)
            if not m or course(m.group(1))!=co:continue
            opts=[(rid,g) for rid,g in fields if moment(g[0]["race_time"]).strftime("%H:%M")==m.group(2)]
            if len(opts)!=1:continue
            rid,g=opts[0]; names={horse(x["horse"]):x for x in g}
            strings=[]
            for e in heading.next_elements:
                if getattr(e,"name",None)=="h2":break
                if isinstance(e,str):
                    v=" ".join(e.split())
                    if v:strings.append(v)
            text=" ".join(strings)
            if not re.search(r"Race Status:\s*WeighedIn\b",text,re.I):continue
            counts={int(v) for v in re.findall(r"\b(\d+)\s+Runners\b",text,re.I)}
            if len(counts)!=1:continue
            got={}; bad=False
            for i,v in enumerate(strings):
                n=horse(v)
                if n not in names:continue
                # A result horse is immediately followed by explicit J: and T:
                # labels. Ignore horse names in navigation, tips and commentary.
                tail=strings[i+1:i+9]; end=next((j for j,x in enumerate(tail) if x=="T:" or x.startswith("T: ")),None)
                if not tail or not (tail[0]=="J:" or tail[0].startswith("J: ")) or end is None:continue
                st=None
                for token in reversed(strings[max(0,i-5):i]):
                    if re.fullmatch(r"\d+(?:st|nd|rd|th)",token,re.I) or norm(token) in NR or norm(token) in TERMINAL:
                        st=parse_position(token);break
                if st is None or n in got:bad=True;break
                jockey=(tail[0][2:].strip() or (" ".join(tail[1:end]) if end>1 else ""))
                trainer=tail[end][2:].strip() or (tail[end+1] if end+1<len(tail) else "")
                row={"horse":names[n]["horse"],"position":st[1],"status":st[0]}
                if st[0]!="NR":
                    if not jockey or not trainer or trainer in ("J:","T:","NR"):bad=True;break
                    row.update(trainer=trainer,jockey=jockey,person_evidence={"trainer":url,"jockey":url})
                got[n]=row
            if bad or not got or sum(outcome(h)[0]!="NR" for h in got.values())!=next(iter(counts)):continue
            # A matching dated provider race (including unknown terminal values)
            # is required before supplementing it with published evidence.
            opts=[]
            for r in candidates:
                if r.get("date")!=day or course(r.get("course"))!=co:continue
                off=moment(r.get("off_dt") or r.get("race_time"))
                if not off or abs((off-moment(g[0]["race_time"])).total_seconds())>720:continue
                orig={horse(h["horse"]):h for h in r["runners"]}
                if len(orig)!=len(r["runners"]) or set(orig)!=set(got):continue
                if any(outcome(h)[0]!="UNKNOWN" and outcome(h)!=outcome(got[n]) for n,h in orig.items()):continue
                opts.append((r,orig))
            if len({str(r.get("external_verification",{}).get("source_race_id")) for r,_ in opts})!=1:continue
            r,orig=opts[0]
            merged=[]
            for n,h in orig.items():
                a=dict(h);v=got[n]
                if outcome(a)[0]=="UNKNOWN":a.update(position=v["position"],status=v["status"])
                for k in ("trainer","jockey"):
                    if not a.get(k) and v.get(k):a[k]=v[k];a.setdefault("person_evidence",{})[k]=url
                merged.append(a)
            q={**r,"runners":merged,"external_verification":{**r["external_verification"],"corroborating_result_url":url,"explicit_finishing_states":True}}
            if validate(q,g,now) is None:extra.append(q)
    print("STAGE248_MEETING_FALLBACK",json.dumps({"corroborated_fields":len(extra)}),flush=True)
    return extra

def official_today_results(day,groups,now,errors,allow_remote=True):
    """Existing authorized free results endpoint, no paid endpoint fallback.
    Accept actual rider/trainer only on a complete exact-ID final field.
    """
    import base64,urllib.request,urllib.parse,urllib.error
    user=os.environ.get("RACING_API_USERNAME");pw=os.environ.get("RACING_API_PASSWORD")
    if not user or not pw:return []
    hdr={"Authorization":"Basic "+base64.b64encode((user+":"+pw).encode()).decode(),"Accept":"application/json"}
    raw=[];skip=0
    for _ in range(6 if allow_remote else 0):
        params=urllib.parse.urlencode({"region":["gb","ire"],"limit":100,"skip":skip},doseq=True)
        try:
            q=urllib.request.Request("https://api.theracingapi.com/v1/results/today/free?"+params,headers=hdr)
            with urllib.request.urlopen(q,timeout=25) as f:doc=json.load(f)
        except urllib.error.HTTPError as e:errors.append("OFFICIAL_FREE_HTTP_"+str(e.code));break
        except (OSError,ValueError) as e:errors.append("OFFICIAL_FREE_"+type(e).__name__);break
        rr=doc.get("results",[]) if isinstance(doc,dict) else []
        if not rr:break
        raw.extend(rr);skip+=len(rr)
        if isinstance(doc.get("total"),int) and skip>=doc["total"]:break
        if len(rr)<100:break
    raw+=read(DATA/"racing-results"/(day+".json"),{}).get("results",[])
    accepted=[]
    for r in raw:
        rid=str(r.get("race_id") or "")
        if rid not in groups or str(r.get("date"))[:10]!=day:continue
        g=groups[rid];by={str(a["horse_id"]):a for a in g}
        if course(r.get("course"))!=course(g[0]["course"]):continue
        off=moment(r.get("off_dt") or r.get("race_time"))
        if not off or abs((off-moment(g[0]["race_time"])).total_seconds())>720:continue
        runners=[];seen=set();bad=False
        for h in r.get("runners",[]):
            hid=str(h.get("horse_id") or "")
            if hid not in by or hid in seen or horse(h.get("horse"))!=horse(by[hid]["horse"]):bad=True;break
            seen.add(hid)
            st,pos=outcome(h)
            if st=="UNKNOWN":bad=True;break
            row={"horse":by[hid]["horse"],"position":pos,"status":st,"sp":PE.fractional(h.get("sp") or h.get("sp_dec"))}
            for k in ("trainer","jockey"):
                if isinstance(h.get(k),str) and h[k].strip():row[k]=h[k].strip()
            if st!="NR" and not all(row.get(k) for k in ("trainer","jockey")):bad=True;break
            runners.append(row)
        if bad or not runners:continue
        z={"date":day,"course":g[0]["course"],"off_dt":off.isoformat(),"status":"final","region":r.get("region"),"runners":runners,"source":"The Racing API authenticated free results","external_verification":{"source":"The Racing API final results","source_race_id":rid,"full_field_confirmed":True}}
        if validate(z,g,now) is None:accepted.append(z)
    print("STAGE248_OFFICIAL_FREE_FIELDS",len(accepted),"raw",len(raw),flush=True)
    return accepted

def enrich_from_official(verified,official):
    actions=[]
    for rid,r in verified.items():
        matches=[q for q in official if q["external_verification"]["source_race_id"]==rid and signature(q)==signature(r)]
        if not matches:continue
        lookup=[{horse(h["horse"]):h for h in q["runners"]} for q in matches]
        for h in r["runners"]:
            n=horse(h["horse"])
            for k in ("trainer","jockey"):
                vals={a[n][k] for a in lookup if n in a and a[n].get(k)}
                if len(vals)==1 and not h.get(k):
                    h[k]=next(iter(vals));h.setdefault("person_evidence",{})[k]="The Racing API authenticated final race "+rid
                    actions.append({"race_id":rid,"horse":h["horse"],"field":k})
    return actions

PROVIDER_PREFIX={"puntersedge":"HTTP_","meeting_results":"MEETING_RESULT_HTTP_",
                 "official_free":"OFFICIAL_FREE_HTTP_","racing_post":"PUBLIC_RESULT_HTTP_",
                 "racingbrief":"ALTERNATE_PUBLIC_SOURCE_"}


def record_provider_health(health,source,errors,now):
    prefix=PROVIDER_PREFIX[source]
    for err in errors:
        m=re.fullmatch(re.escape(prefix)+r"(\d{3})",str(err))
        if not m:continue
        code=int(m.group(1))
        if code in (401,402,403,406):
            health[source]={"status":"BLOCKED_FOR_RESULT_DAY","http":code,"recorded_at":now.isoformat(),
                            "reason":"Provider rejected access; use approved alternative source"}
        elif code==429 or 500<=code<=599:
            health[source]={"status":"COOLDOWN","http":code,"recorded_at":now.isoformat(),
                            "retry_after":(now+D.timedelta(minutes=60 if code==429 else 20)).isoformat()}


def provider_available(health,source,now):
    h=health.get(source,{})
    if h.get("status")=="BLOCKED_FOR_RESULT_DAY":return False
    if h.get("status")=="COOLDOWN":
        t=moment(h.get("retry_after"))
        return t is not None and now>=t
    return True


def run(day):
    now=D.datetime.now(TZ); target=(D.date.fromisoformat(day)+D.timedelta(days=1)).isoformat()
    state=read(PRIOR/"checkpoint.json",{})
    if state:
        assert state["schema"]=="stage248-intake-v1" and state["result_day"]==day
        assert state["payload_sha256"]==digest(state["payload"]),"PRIOR_CHECKPOINT_DIGEST_MISMATCH"
    payload=state.get("payload",{})
    fresh=rows_from(read(DATA/"racecards.json",{}))
    archive=rows_from(read(DATA/"racecards-archive.json",{}))
    groups=census(day,payload.get("declarations",[]),archive,fresh)
    assert groups,"NO_DECLARATION_CENSUS"
    errors=[]; candidates=[]
    # Persist circuit breakers in the hashed, day-scoped checkpoint. Migrate
    # already observed denials from the last successful pre-upgrade readback.
    health=dict(payload.get("provider_health",{}))
    old_summary=read(PRIOR/"state.json",{})
    previous_errors=old_summary.get("source_attempt_errors",old_summary.get("source_errors",[])) if old_summary.get("result_day")==day else []
    if "provider_health" not in payload:
        for provider in PROVIDER_PREFIX:record_provider_health(health,provider,previous_errors,now)
    def allow(source):
        if provider_available(health,source,now):return True
        print("STAGE248_PROVIDER_CIRCUIT_OPEN",json.dumps({"source":source,**health[source]}),flush=True)
        return False
    def track(source,offset):
        record_provider_health(health,source,errors[offset:],now)
    for r in read(DATA/"racing-results"/(day+".json"),{}).get("results",[]):
        if trusted(r):candidates.append(r)
    key=os.environ.get("PUNTERSEDGE_API_KEY","")
    if not key:errors.append("NO_PUNTERSEDGE_CREDENTIAL")
    elif allow("puntersedge"):
        offset=len(errors)
        for query_day in (day,target):
            raw,err=PE.get_date(key,query_day)
            if err:
                errors.append(err)
                if err in ("HTTP_401","HTTP_402","HTTP_403","HTTP_406","HTTP_429"):break
                continue
            for r in raw:
                if isinstance(r,dict):
                    q=provider_result(r)
                    if q and q["date"]==day:candidates.append(q)
        track("puntersedge",offset)
    # Exact externally reviewed corrections run before outcome reconciliation.
    # This leaves prior verified results intact and avoids repeating denied sources.
    import sys
    from scripts import stage249_results_fallback as reviewed
    offset=len(errors)
    candidates=reviewed.reviewed_candidates(sys.modules[__name__],day,groups,candidates,now,errors,allow_remote=allow("racingbrief"))
    track("racingbrief",offset)
    if allow("meeting_results"):
        offset=len(errors)
        try:
            candidates+=recover_published_meeting(day,groups,candidates+list(payload.get("verified",{}).values()),now,errors)
        except (ImportError,OSError,ValueError,KeyError) as e:errors.append("MEETING_FALLBACK_"+type(e).__name__)
        track("meeting_results",offset)
    # Exact externally reviewed actual-rider facts supersede only the
    # matched runner; the remainder of each candidate stays unchanged.
    candidates=reviewed.apply_reviewed_people(sys.modules[__name__],day,groups,candidates,now)
    prior_verified=payload.get("verified",{})
    prior_keys=list(prior_verified)
    prior_verified=dict(zip(prior_keys,reviewed.apply_reviewed_people(sys.modules[__name__],day,groups,[prior_verified[k] for k in prior_keys],now)))
    verified,held,future,abandoned,changes=reconcile(day,groups,prior_verified,candidates,now)
    offset=len(errors)
    official=official_today_results(day,groups,now,errors,allow_remote=allow("official_free"))
    track("official_free",offset)
    official=reviewed.apply_reviewed_people(sys.modules[__name__],day,groups,official,now)
    person_actions=enrich_from_official(verified,official)
    # Accept a complete official-only field when no other provider field conflicts.
    for q in official:
        rid=q["external_verification"]["source_race_id"]
        if rid in verified:continue
        conflicts=[r for r in candidates if course(r.get("course"))==course(q["course"]) and moment(r.get("off_dt")) and abs((moment(r["off_dt"])-moment(q["off_dt"])).total_seconds())<=720 and any(outcome(h)[0]!="UNKNOWN" and horse(h["horse"]) in {horse(v["horse"]) for v in q["runners"]} and outcome(h)!=next(outcome(v) for v in q["runners"] if horse(v["horse"])==horse(h["horse"])) for h in r["runners"])]
        if not conflicts and not any(x["race_id"]==rid and x["reason"].startswith("CONFLICT") for x in held):
            verified[rid]=q;held=[x for x in held if x["race_id"]!=rid]
    conflict_actions=[]
    if any(x.get("reason") in ("CONFLICTING_FINAL_OUTCOMES","CONFLICTING_FINAL_METADATA","PRIOR_VERIFIED_FIELD_RECHECK_REQUIRED") for x in held) and allow("racingbrief"):
        offset=len(errors)
        conflict_actions=reviewed.resolve_conflicts(sys.modules[__name__],day,groups,prior_verified,candidates+official,verified,held,changes,now,errors)
        track("racingbrief",offset)
    # Yesterday's successful exact alternate field approach is now part of
    # every daily run, before another attempt at the blocked public endpoint.
    alternate_actions=[]
    if (held or any(not all(h.get(k) for k in ("trainer","jockey")) for r in verified.values() for h in r["runners"] if outcome(h)[0]!="NR")) and allow("racingbrief"):
        offset=len(errors)
        try:
            import sys
            from scripts import stage249_results_fallback as fallback
            alternate_actions=fallback.recover(sys.modules[__name__],day,groups,verified,held,candidates+official+list(payload.get("verified",{}).values()),now,errors)
        except (ImportError,OSError,ValueError,KeyError) as e:errors.append("ALTERNATE_PUBLIC_SOURCE_"+type(e).__name__)
        track("racingbrief",offset)
    if any(not all(h.get(k) for k in ("trainer","jockey")) for r in verified.values() for h in r["runners"] if outcome(h)[0]!="NR") and allow("racing_post"):
        offset=len(errors)
        person_actions+=recover_actual_people(day,verified,errors)
        track("racing_post",offset)
    verified_keys=list(verified)
    verified=dict(zip(verified_keys,reviewed.apply_reviewed_people(sys.modules[__name__],day,groups,[verified[k] for k in verified_keys],now)))
    print("STAGE248_PERSON_ENRICHMENT",json.dumps({"filled_fields":len(person_actions),"races":len({x["race_id"] for x in person_actions})}),flush=True)
    # Separate missing result people from missing declaration pedigree; this
    # is diagnostic only and never promotes incomplete fields.
    missing_metadata=[]
    for rid,r in verified.items():
        by={horse(a["horse"]):a for a in groups[rid]}
        fields=C.Counter()
        for h in r["runners"]:
            if outcome(h)[0]=="NR":continue
            a=by.get(horse(h["horse"]),{})
            for k in ("horse_id","sire","dam"):
                if not a.get(k):fields[k]+=1
            for k in ("trainer","jockey"):
                if not h.get(k):fields[k]+=1
        if fields:missing_metadata.append({"race_id":rid,"course":r["course"],"off":r["off_dt"],"missing":dict(fields)})
    print("STAGE248_MISSING_METADATA",json.dumps(missing_metadata),flush=True)
    # Keep prior accepted evidence even if a new correction is held; do not
    # include held fields in the current ingestion-ready result list.
    retained={**payload.get("verified",{}),**verified}
    decl=[h for g in groups.values() for h in g]
    new_payload={"declarations":decl,"verified":retained,"provider_health":health}
    counts={}
    for d in sorted({discipline(g) for g in groups.values()}):
        ids={rid for rid,g in groups.items() if discipline(g)==d}
        counts[d]={"declared":len(ids),"verified":len(ids & set(verified)),
            "pending":sum(h["race_id"] in ids for h in held),"future":sum(h["race_id"] in ids for h in future),
            "abandoned":sum(h["race_id"] in ids for h in abandoned)}
    next_horses={str(h["horse_id"]) for h in fresh if h.get("date")==target and h.get("horse_id") and eligibility(h)=="ACTIVE"}
    overlaps=[{"race_id":rid,"horse":h["horse"],"horse_id":h["horse_id"],"result_verified":rid in verified} for rid,g in groups.items() for h in g if str(h["horse_id"]) in next_horses]
    # A blocked redundant source must not veto an independently verified
    # complete field census; unresolved outcomes, conflicts and metadata must.
    complete=bool(groups and not held and not future and not missing_metadata and not changes and len(verified)+len(abandoned)==len(groups))
    attempts=sorted(set(previous_errors+errors))
    print("STAGE248_PROVIDER_HEALTH",json.dumps(health,sort_keys=True),flush=True)
    print("STAGE249_EXACT_PENDING_FIELDS",json.dumps(held,default=str),flush=True)
    print("STAGE249_EXACT_METADATA_CONFLICTS",json.dumps(changes,default=str),flush=True)
    summary={"schema":"stage248-summary-v1","result_day":day,"target":target,"checked_at":now.isoformat(),
        "status":"VERIFIED_DAY_INTAKE" if complete else "PENDING_INCREMENTAL_INTAKE",
        "declared":len(groups),"verified":len(verified),"newly_verified":len(set(verified)-set(payload.get("verified",{}))),
        "pending":held,"future":future,"abandoned":abandoned,"metadata_reviews":changes,"source_errors":errors if not complete else [],
        "source_attempt_errors":attempts,"provider_health":health,"alternate_recovery":alternate_actions,"conflict_recovery":conflict_actions,
        "disciplines":counts,"overlaps":overlaps,"person_recovery":person_actions,"missing_metadata":missing_metadata,"authoritative_history_changed":False,"score_ready":False}
    write(OUT/"checkpoint.json",{"schema":"stage248-intake-v1","result_day":day,"payload_sha256":digest(new_payload),"payload":new_payload})
    write(OUT/"verified-results.json",{"date":day,"results":[verified[k] for k in sorted(verified)],"held":held,"abandoned":abandoned})
    write(OUT/"state.json",summary)
    print(json.dumps({k:v for k,v in summary.items() if k not in ("pending","future","overlaps","metadata_reviews")},indent=2),flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as f:
            f.write(f"### Stage248 {day}: {summary['status']}\n\n| Discipline | Declared | Verified | Pending | Future | Abandoned |\n|---|---:|---:|---:|---:|---:|\n")
            for d,c in counts.items():f.write("| "+d+" | "+" | ".join(str(c[k]) for k in ("declared","verified","pending","future","abandoned"))+" |\n")
            f.write(f"\nNewly verified: {summary['newly_verified']}; source errors: {errors}; overlaps: {len(overlaps)}.\n")

def selftest():
    day="2026-12-02"; off=day+"T13:00:00+00:00"; now=moment(day+"T14:00:00+00:00")
    g=[dict(date=day,course="Test",race_id="r",horse_id=str(i),horse=n,race_time=off,type="Hurdle",number=str(i)) for i,n in enumerate(("Alpha","Bravo","Charlie"),1)]
    def result(rows):
        return dict(date=day,course="Test",off_dt=off,status="final",runners=rows,external_verification={"source_race_id":"x"})
    r=result([dict(horse="Alpha",position=1,status="ran"),dict(horse="Bravo",position=2,status="ran"),dict(horse="Charlie",position=None,status="pu")])
    assert validate(r,g,now) is None
    assert validate(result(r["runners"][:-1]),g,now)=="MISSING_DECLARED_RUNNER"
    q=json.loads(json.dumps(r));q["runners"][-1]["status"]="ran"
    assert validate(q,g,now)=="UNKNOWN_TERMINAL_STATUS"
    tie=json.loads(json.dumps(r));tie["runners"][1]["position"]=1
    assert validate(tie,g,now) is None
    verified,held,_,_,_=reconcile(day,{"r":g},{},[r],now)
    assert len(verified)==1 and not held
    verified,held,_,_,_=reconcile(day,{"r":g},verified,[],now)
    assert len(verified)==1 and not held
    verified,held,_,_,_=reconcile(day,{"r":g},verified,[tie],now)
    assert not verified and held[0]["reason"]=="CONFLICTING_FINAL_OUTCOMES"
    assert outcome({"position":None,"status":"carried out"})==("CO",None)
    assert outcome({"position":None,"status":"ran"})==("UNKNOWN",None)
    health={}
    record_provider_health(health,"meeting_results",["MEETING_RESULT_HTTP_403"],now)
    record_provider_health(health,"racing_post",["PUBLIC_RESULT_HTTP_406"],now)
    assert not provider_available(health,"meeting_results",now+D.timedelta(hours=3))
    assert not provider_available(health,"racing_post",now+D.timedelta(hours=3))
    record_provider_health(health,"official_free",["OFFICIAL_FREE_HTTP_429"],now)
    assert not provider_available(health,"official_free",now+D.timedelta(minutes=15))
    assert provider_available(health,"official_free",now+D.timedelta(minutes=61))
    from scripts import stage249_results_fallback
    import sys
    stage249_results_fallback.selftest(sys.modules[__name__])
    assert metadata_equal("trainer","W. P. Mullins","W P Mullins")
    assert metadata_equal("sp","4/2","2/1")
    assert metadata_equal("overall_beaten","2.0","2l")
    assert not metadata_equal("jockey","Paul Townend","Danny Mullins")
    assert not metadata_equal("overall_beaten","2","3")
    assert not metadata_equal("sp","4/1","5/1")
    print("Stage248 tests passed")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--date",default=D.datetime.now(TZ).date().isoformat())
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:selftest()
    else:run(D.date.fromisoformat(a.date).isoformat())
