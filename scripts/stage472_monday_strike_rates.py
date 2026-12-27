"""Independent current 14-day trainer/jockey rates from sealed Stage470 history.
Does not mutate history/models/live strike rates, and does not claim spot checks."""
import collections as C
import datetime as D
import json,pathlib as P,sqlite3
from scripts import stage248_form_hpr as R,stage248_incremental_results as J,stage32_form_rebuild as F
T=R.T
IN=P.Path("stage472-input");OUT=P.Path("stage472-output")
ASOF=D.date(2026,12,27);START=ASOF-D.timedelta(days=13)
EXPECTED={14:33,15:9,16:40,17:45,18:40,19:46,20:16,21:29,22:23,23:0,24:0,25:0,26:77,27:41}
# These expected counts come from the previously validated rolling census
# and independent public daily listings on 20/21/22/26 Dec, plus 41 verified
# 27 Dec results. Christmas break was 23-25 Dec.
SOURCES={20:"https://www.globalformbook.com/results/2026-12-20",21:"https://www.globalformbook.com/results/2026-12-21",22:"https://www.globalformbook.com/results/2026-12-22",26:"https://www.globalformbook.com/results/2026-12-26",27:"Stage470 VERIFIED_DAY_INTAKE"}
def sig(rows):
    return tuple(sorted((J.horse(h["horse"]),*J.outcome(h)) for h in rows if J.outcome(h)[0]!="NR"))
def shape(rows):
    s=sig(rows);return tuple(n for n,_,_ in s)
def main():
    prior=T.read(IN/"summary.json");assert prior["target"]==R.TARGET and prior["full_day_census_ready"] is True and prior["intake_verified"]==41
    db=R.DB/"shared/candidate.sqlite";ref=R.DB/"shared/candidate-reference.csv";m=T.read(R.DB/"manifest.json")
    assert T.sha(db)==m["views"]["shared"]["database_sha256"] and T.sha(ref)==m["views"]["shared"]["reference_sha256"]
    refs=T.refmap(ref)
    active=T.read(R.OUT/"historical-declaration-snapshot.json")["runners"]
    dates={(START+D.timedelta(days=i)).isoformat() for i in range(14)}
    hist=C.defaultdict(dict)
    with sqlite3.connect("file:"+str(db.resolve())+"?mode=ro",uri=True) as c:
        for d,co,rid,n,hid,p,st,tr,jk in c.execute("select r.race_date,r.course,r.id,u.horse_name,u.horse_source_id,u.finish_pos,u.outcome,u.trainer,u.jockey from historical_races r join historical_runs u on r.id=u.race_id where r.race_date between ? and ?",(START.isoformat(),ASOF.isoformat())):
            if not T.eligible_ref(refs.get(rid)) or J.outcome(dict(position=p,status=st))[0]=="NR":continue
            hist[d,T.venue(co)].setdefault(rid,[]).append(dict(date=d,course=co,race_id=rid,horse=n,horse_id=hid,position=p,status=st,trainer=tr,jockey=jk))
    anchors=C.defaultdict(list)
    for d in dates:
        if d==ASOF.isoformat():
            doc=J.read(J.OUT/"verified-results.json",{});assert len(doc["results"])==41
        else:
            doc=T.read(P.Path("data/racing-results")/(d+".json"),{})
        for r in doc.get("results",[]):
            if r.get("status")=="final" and r.get("date")==d:
                anchors[d,T.venue(r["course"])].append(r)
    accepted=[];holds=[];db_only=[];daily=[]
    for d in sorted(dates):
        used=set();count=0;direct_count=0;hist_total=0
        for (day,venue),fields in sorted(hist.items()):
            if day!=d:continue
            # Group duplicate provider representations by exact full field
            # name set; conflicting outcomes or people are quarantined.
            by_shape=C.defaultdict(list)
            for rid,rr in fields.items():
                if len({J.horse(h["horse"]) for h in rr})!=len(rr):
                    holds.append(dict(date=d,race_id=rid,reason="DUPLICATE_HORSE"));continue
                by_shape[shape(rr)].append((rid,rr));hist_total+=1
            public=anchors[d,venue]
            for names,candidates in by_shape.items():
                matching=[r for r in public if shape(r["runners"])==names]
                valid=[]
                for rid,rr in candidates:
                    st=sig(rr)
                    if any(s=="UNKNOWN" for _,s,p in st) or not T.rank_complete({n:(s,p) for n,s,p in st}) or any(not h.get("trainer") or not h.get("jockey") for h in rr):continue
                    if matching and not any(all(s=="UNKNOWN" or (n,s,p) in st for n,s,p in sig(r["runners"])) for r in matching):continue
                    valid.append((rid,rr))
                if not valid:
                    holds.append(dict(date=d,venue=venue,reason="OUTCOME_OR_PERSON_GAP",race_ids=[x[0] for x in candidates]));continue
                def outcome_people(rr):
                    return sorted((J.horse(h["horse"]),J.outcome(h),F.person_key(h["trainer"]),F.person_key(h["jockey"])) for h in rr)
                if len({json.dumps(outcome_people(rr),sort_keys=True) for rid,rr in valid})>1:
                    holds.append(dict(date=d,venue=venue,reason="CONFLICTING_DUPLICATE_FIELD",race_ids=[x[0] for x in valid]));continue
                rid,rr=valid[0]
                if len(matching)>1:
                    holds.append(dict(date=d,venue=venue,reason="NONUNIQUE_EXTERNAL_FIELD",race_id=rid));continue
                if matching:
                    r=matching[0];actual={J.horse(h["horse"]):h for h in r["runners"] if J.outcome(h)[0]!="NR"}
                    # Keep verified DB values; report conflicting external actual
                    # people separately instead of replacing with racecard bookings.
                    mismatches=[h["horse"] for h in rr if any(actual[J.horse(h["horse"])].get(k) and F.person_key(h[k])!=F.person_key(actual[J.horse(h["horse"])][k]) for k in ("trainer","jockey"))]
                    if mismatches:
                        holds.append(dict(date=d,venue=venue,race_id=rid,reason="ACTUAL_PERSON_MISMATCH",horses=mismatches));continue
                    used.add((venue,shape(r["runners"])));direct_count+=1
                else:
                    db_only.append(dict(date=d,venue=venue,race_id=rid,horse_count=len(rr),reason="PREVIOUS_HISTORY_WITHOUT_AVAILABLE_DATED_ARCHIVE"))
                accepted.extend(rr);count+=1
        for (day,venue),rr in anchors.items():
            if day!=d:continue
            for r in rr:
                if (venue,shape(r["runners"])) not in used:holds.append(dict(date=d,venue=venue,off=r.get("off_dt"),reason="EXTERNAL_FIELD_NOT_MATCHED"))
        expected=EXPECTED[int(d[-2:])]
        daily.append(dict(date=d,expected=expected,matched=count,direct_external_matches=direct_count,database_fields=hist_total,runners=sum(r["date"]==d for r in accepted),count_matches=expected==count))
    # Count exactly what is available; distinguish incomplete census from a
    # zero-activity person. Never publish this candidate as live data.
    complete=not holds and all(x["count_matches"] for x in daily)
    rates=F.build_form(accepted,ASOF,dates,C.Counter())
    for n,p in rates["periods"].items():
        lower=(ASOF-D.timedelta(days=int(n)-1)).isoformat()
        p["races"]=sum(x["matched"] for x in daily if x["date"]>=lower)
        p["coverage_complete"]=complete and not any(p["identity_gaps"].values())
        p["coverage_note"]="Sealed recovered history, independently anchored results and exact full-field deduplication; independent current-window profile comparisons remain outstanding."
    rates["source"]="Stage470 sealed canonical V143 history and verified 27 December results"
    people={};person_gaps=[];inactive=[];period=rates["periods"]["14"]
    for role,plural in (("trainer","trainers"),("jockey","jockeys")):
        people[role]={};wanted=C.defaultdict(list);byname=C.defaultdict(list)
        for h in active:
            if not h.get(role):person_gaps.append(dict(role=role,horse=h["horse"],reason="MISSING_DECLARATION_PERSON"));continue
            wanted[F.person_key(h[role])].append(h)
        for v in period[plural].values():byname[F.person_key(v["name"])].append(v)
        for k,hh in wanted.items():
            v=byname.get(k,[])
            if len(v)==1:result=v[0]
            elif complete and not v:
                surname=hh[0][role].split()[-1].lower().strip(".")
                possible=[q[0]["name"] for z,q in byname.items() if z!=k and k and len(surname)>=3 and z.endswith(surname) and z[0]==k[0]]
                if possible:
                    person_gaps.append(dict(role=role,name=hh[0][role],reason="POSSIBLE_ALIAS",candidates=possible));continue
                result={"name":hh[0][role],"runs" if role=="trainer" else "rides":0,"wins":0,"strike_rate":0.0,"strike_rate_defined":False,"activity_status":"NO_MATCHED_ACTIVITY_IN_COMPLETE_CENSUS"}
                inactive.append(dict(role=role,name=hh[0][role]))
            else:
                person_gaps.append(dict(role=role,name=hh[0][role],reason="NOT_MATCHED_IN_CURRENT_CENSUS"));continue
            people[role][k]=result
            for h in hh:
                pid=h.get(role+"_id") or "name:"+k
                if pid in period[plural] and F.person_key(period[plural][pid]["name"])!=k:
                    person_gaps.append(dict(role=role,name=h[role],reason="PROVIDER_ID_COLLISION",id=pid));continue
                period[plural][pid]=result
    report=dict(target=R.TARGET,as_of=ASOF.isoformat(),window_start=START.isoformat(),expected_fields=sum(EXPECTED.values()),matched_fields=sum(x["matched"] for x in daily),external_archive_matches=sum(x["direct_external_matches"] for x in daily),db_only_fields=len(db_only),field_holds=len(holds),runners=len(accepted),people_matched={k:len(v) for k,v in people.items()},person_gaps=len(person_gaps),rate_rebuild_complete=complete and not person_gaps,independent_profile_checks="PENDING",production_changed=False,score_ready=False,sources=SOURCES)
    for filename,v in (("summary.json",report),("strike-rates.json",rates),("target-person-rates.json",people),("rates-census.json",daily),("rates-holds.json",holds),("people-gaps.json",person_gaps),("db-only-fields.json",db_only),("inactive-people.json",inactive)):
        T.dump(OUT/filename,v)
    print("STAGE472_RATE_SUMMARY",json.dumps(report),flush=True)
    print("STAGE472_RATE_DAYS",json.dumps(daily),flush=True)
    print("STAGE472_RATE_HOLDS",json.dumps(holds),flush=True)
    print("STAGE472_RATE_PEOPLE_GAPS",json.dumps(person_gaps),flush=True)
if __name__=="__main__":main()
