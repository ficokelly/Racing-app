"""Use the Stage471 sealed candidate; repair two exact source features and five rate holds."""
import collections as C
import json,pathlib as P,sqlite3
from scripts import stage248_form_hpr as R,stage248_incremental_results as J,stage32_form_rebuild as F
from scripts import stage472_monday_strike_rates as Rates
T=R.T;T.VIEWS=("shared",)
IN=P.Path("stage473-input");OUT=P.Path("stage473-output")
# Explicit final amended Market Rasen order independently corroborated by
# Sporting Life and Racing TV. The daily intake feed retained the original order.
MARKET={"Muskerry Rock":(1,"Mickey Bowen","James Murray"),"Getaway Vic":(2,"Mickey Bowen","Shane Fenelon"),"Ivane":(3,"James Owen","Stan Sheppard"),"Broomfields Cave":(4,"Neil Mulholland","Bradley Harris"),"Mars Harper":("PU","Sarah Humphrey","Oakley Brown"),"Kilbarry Hill":("PU","M E Sowersby","Toby Wynne")}
MARKET_SOURCES=["https://www.sportinglife.com/racing/racecards/2026-12-26/market-rasen/live-show/955268/pallinc-lincolnshire-national-handicap-chase-gbb-race","https://www.racingtv.com/results/2026-12-26/market-rasen/1457"]
# Exact actual result names checked against provider identity and same course/date/horse.
# This is a private rate lookup registry, not a model parameter change.
ALIASES=[("E & P Harty","Eddie & Patrick Harty"),("B Connell","Barry Connell"),("Mrs J Harrington","Jessica Harrington"),("Mrs John Harrington","Jessica Harrington"),("A McGuinness","Adrian McGuinness"),("D Hogan","Denis Gerard Hogan"),("P Magee","Patrick Magee"),("E Mullins","Emmet Mullins"),("Mr R Sugrue","Ross Sugrue"),("R Sugrue","Ross Sugrue"),("N F Glynn","Noel Glynn"),("M Bowen","Mickey Bowen"),("N P Mulholland","Neil Mulholland"),("Mrs S J Humphrey","Sarah Humphrey")]
# The two rates names may be reported as initials. Only map those
# where the exact externally verified horse/race supports the pair.
ALIAS_SOURCES={"Leopardstown":"https://www.sportinglife.com/racing/results/2026-12-27/leopardstown/954746/paddy-power-i-have-no-idea-what-day-it-is-3-y-o-maiden-hurdle","Leopardstown14":"https://www.sportinglife.com/racing/results/2026-12-27/leopardstown/951362/paddy-s-rewards-club-chase-grade-1","Limerick":"https://www.racingpost.com/results/188/limerick/2026-12-27/936049/","Limerick13":"https://www.racingpost.com/results/188/limerick/2026-12-27/936050/","Market Rasen":MARKET_SOURCES,"N F Glynn":"https://betting.betfair.com/horse-racing/horse/dundaniel-ire/000000586816/"}
def main():
    db=R.DB/"shared/candidate.sqlite";ref=R.DB/"shared/candidate-reference.csv";m=T.read(R.DB/"manifest.json")
    assert T.sha(db)==m["views"]["shared"]["database_sha256"] and T.sha(ref)==m["views"]["shared"]["reference_sha256"]
    prior=T.read(IN/"summary.json");assert prior["target"]==R.TARGET and prior["full_day_census_ready"] is True
    active=T.read(R.OUT/"historical-declaration-snapshot.json")["runners"];cards={str(x["horse_id"]):x for x in active}
    monthly=T.read(R.OUT/"shared-monthly-source-audit.json");index=T.read(R.DB/"stage248-monthly-source-index.json")
    work=T.read(IN/"gap-worklist.json");ids={str(x["horse_id"]) for x in work["form"]+work["monthly"]};sub=[cards[hid] for hid in ids]
    audits=[x for x in monthly if str(x["horse_id"]) in ids]
    actions=[]
    raw=None
    exact={"Jaipaletemps":("STAGE65L|2026-11-05|plumpton|1522","2026-11-05","947084",{"rpr":108,"ts":92,"beaten":"33.5"}),"Katie Daniels":("STAGE65L|2026-11-04|wexford|1510","2026-11-04","946901",{"rpr":99,"ts":68,"beaten":"38"})}
    for a in audits:
        hid=str(a["horse_id"]);card=cards[hid];name=card["horse"]
        if name not in exact:continue
        rid,day,rawid,public=exact[name]
        for gap in a["richer_source_fields"]:
            if gap["date"]!=day:continue
            columns={"rpr":("rpr",19),"ts":("topspeed",20),"comment":("race_comment",21),"beaten":("beaten",22)}
            with sqlite3.connect(db) as c:
                race,rows=T.get_full(c,rid);hits=[x for x in rows if T.E.exact(card,T.V.aid(x)) and not T.V.conflict(card,T.V.aid(x))]
                if len(hits)!=1:continue
                x=hits[0]
                for key in gap["fields"]:
                    if key not in columns:continue
                    col,i=columns[key]
                    if x[i] not in (None,""):continue
                    # Keep pinned V143 as master. Directly verified numeric
                    # result values can fill only an explicitly missing field.
                    if key in public:value=public[key]
                    else:
                        if raw is None:
                            src=R.retained_kaggle_source();raw=T.V.load_source(P.Path(src),{"2026-11-04","2026-11-05"})
                        groups,meta=raw;vals=[]
                        for srid,variants in groups.items():
                            if meta[srid][0][1]!=day or str(meta[srid][0][10])!=rawid:continue
                            for rr in variants.values():
                                for z in rr:
                                    if T.E.exact(card,T.V.aid(z)) and T.V.st(z)==T.V.st(x) and z[i] not in (None,""):vals.append(z[i])
                        values={str(v):v for v in vals}
                        if len(values)!=1:continue
                        value=next(iter(values.values()))
                    c.execute("update historical_runs set "+col+"=? where race_id=? and runner_key=?",(value,rid,x[1]))
                    actions.append({"horse":name,"race_id":rid,"field":key,"value_source":"PINNED_V143" if key not in public else "EXACT_RACING_POST_RESULT"})
    # Amend only the exact six-runner field, preserving the original values
    # in an evidence table. Exact official result names and people are required.
    market_id="stage248:2026-12-26:24b0a40aae0262eadb18b64f";expected={J.horse(n):v for n,v in MARKET.items()}
    with sqlite3.connect(db) as c:
        race,rows=T.get_full(c,market_id);by={J.horse(x[3]):x for x in rows if T.V.st(x)[0]!="NR"}
        assert race[1]=="2026-12-26" and T.venue(race[2])==T.venue("Market Rasen") and set(by)==set(expected)
        c.execute("create table if not exists stage473_official_amendments (race_id text,runner_key text,original_json text,amended_json text,sources text,primary key(race_id,runner_key))")
        for n,x in by.items():
            pos,tr,jk=expected[n];st="FINISHED" if isinstance(pos,int) else pos;p=pos if isinstance(pos,int) else None
            before={"position":x[7],"status":x[8]};after={"position":p,"status":st}
            if T.V.st(x)!=(st,p):
                # Only reviewed result amendment, no broad outcome rewrite.
                assert n in (J.horse("Muskerry Rock"),J.horse("Getaway Vic"))
                c.execute("insert or ignore into stage473_official_amendments values(?,?,?,?,?)",(market_id,x[1],json.dumps(before),json.dumps(after),json.dumps(MARKET_SOURCES)))
                c.execute("update historical_runs set finish_pos=?,outcome=? where race_id=? and runner_key=?",(p,st,market_id,x[1]))
    path=P.Path("data/racing-results/2026-12-26.json");doc=T.read(path)
    matches=[r for r in doc["results"] if T.venue(r["course"])==T.venue("Market Rasen") and "14:57" in r["off_dt"]]
    assert len(matches)==1
    r=matches[0]
    for h in r["runners"]:
        if J.outcome(h)[0]=="NR":continue
        pos,tr,jk=expected[J.horse(h["horse"])]
        h.update(position=pos if isinstance(pos,int) else None,status="ran" if isinstance(pos,int) else pos,trainer=tr,jockey=jk)
    r["amendment_sources"]=MARKET_SOURCES;T.dump(path,doc)
    fresh=R.monthly_compare(sub,index)["shared"];by={str(x["horse_id"]):x for x in fresh};monthly=[by.get(str(x["horse_id"]),x) for x in monthly]
    T.dump(R.OUT/"shared-monthly-source-audit.json",monthly)
    gaps=[x for x in monthly if x["missing_starts"] or x["conflicts"] or x["richer_source_fields"]]
    form=T.read(R.OUT/"shared-form-review.json");R.monthly_gate({"shared":form},{"shared":monthly});T.dump(R.OUT/"shared-form-review.json",form)
    gid={str(x["horse_id"]) for x in gaps}|{str(x["horse_id"]) for x in form if R.gap(x) or x["status"]=="PENDING_SAME_DAY_RESULT"}
    coverage=round(100*(len(active)-len(gid))/len(active),2)
    form_report={**prior,"historical_form_coverage":coverage,"final_form_coverage":coverage,"coverage":coverage,"unique_gap_horses":len(gid),"remaining_gaps":len(gid),"status_counts":dict(C.Counter(x["status"] for x in form))}
    T.dump(OUT/"form-summary.json",form_report);T.dump(OUT/"form-actions.json",actions);T.dump(OUT/"form-remaining.json",gaps)
    with sqlite3.connect(db) as c:
        assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
    m["views"]["shared"].update(database_sha256=T.sha(db),reference_sha256=T.sha(ref));T.dump(R.DB/"manifest.json",m)
    # Normalize only the evidence-backed aliases in the private rebuild.
    base=F.person_key
    aliases={base(a):base(b) for a,b in ALIASES}
    F.person_key=lambda n:aliases.get(base(n),base(n))
    T.dump(R.OUT/"reviewed-person-aliases.json",ALIASES);T.dump(OUT/"person-alias-evidence.json",{"pairs":ALIASES,"sources":ALIAS_SOURCES})
    Rates.IN=IN;Rates.OUT=OUT
    Rates.main()
    rr=T.read(OUT/"summary.json")
    # Keep candidate rate state separate from live data, and scoring gate locked.
    for name in ("strike-rates.json","target-person-rates.json","rates-census.json","rates-holds.json","people-gaps.json","inactive-people.json"):
        T.dump(R.OUT/name,T.read(OUT/name))
    result={**form_report,"rate_rebuild_complete":rr["rate_rebuild_complete"],"rate_validation":"PENDING_EXTERNAL_PROFILE_CHECKS","rate_summary":rr,"score_ready":False}
    T.dump(OUT/"summary.json",result)
    print("STAGE473_SUMMARY",json.dumps(result),flush=True)
if __name__=="__main__":main()
