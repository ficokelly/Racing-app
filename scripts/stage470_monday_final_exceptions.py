"""Final three historical exceptions plus four Sunday fields, preserving sealed Stage469."""
import collections as C
import csv
import datetime as D
import json
import pathlib as P
import sqlite3
from scripts import stage248_form_hpr as R
from scripts import stage248_incremental_results as J
from scripts import stage468_monday_consolidated as S
from scripts.stage469_monday_final_roster import compatible
T=R.T;T.VIEWS=("shared",)
IN=P.Path("stage470-input");OUT=P.Path("stage470-output")
DAY=S.DAY
FIELDS={
"rac_32308407872":("https://www.sportinglife.com/racing/results/2026-12-27/leopardstown/954746/paddy-power-i-have-no-idea-what-day-it-is-3-y-o-maiden-hurdle",[
("Dnipro",1,"W P Mullins","Paul Townend"),("Rebel Ascendant",2,"Gavin Cromwell","Keith Donoghue"),("Quitos",3,"Joseph Patrick O'Brien","Harry Cobden"),("Johnny Soda",4,"A McGuinness","Daniel King"),("Media Legend",5,"Gordon Elliott","Sam Ewing"),("Zelani",6,"D K Weld","Danny Gilligan"),("Honouramongthieves",7,"C W J Farrell","Ricky Doyle"),("Lunar Stride",8,"Mrs J Harrington","Simon Torrens"),("Belle Nuit",9,"Paul Nolan","Jordan Gainford"),("Chapter",10,"A McGuinness","Kieren Buckley"),("Rose Sienna",11,"P Magee","Josh Williamson"),("Amadeo",12,"E Mullins","Donagh Meyler"),("No More Hiding",13,"Ian Patrick Donoghue","P J O'Hanlon"),("Madjid",14,"D Hogan","Michael Kenneally"),("New Radical",15,"Jordan Kidd","Tiernan Power Roche"),("Love Orchid",16,"Noel Meade","Conor Stone-Walsh"),("Captain Con",17,"Noel Meade","Mr Finn Tegetmeier"),("Dreoilin",18,"D Hogan","Philip Donovan"),("Nairobi Delabrunie","F","Gordon Elliott","Jack Kennedy")]),
"rac_32306298479":("https://www.sportinglife.com/racing/results/2026-12-27/leopardstown/951362/paddy-s-rewards-club-chase-grade-1",[
("Marine Nationale",1,"B Connell","Sean Flanagan"),("Irish Panther",2,"E & P Harty","Kieren Buckley"),("Solness",3,"Joseph Patrick O'Brien","J J Slevin"),("Kopek Des Bordes",4,"W P Mullins","Paul Townend"),("Salvator Mundi",5,"W P Mullins","Daniel King"),("Majborough","F","W P Mullins","Harry Cobden")]),
"rac_32308415620":("https://www.racingpost.com/results/188/limerick/2026-12-27/936049/",[
("Viva Laa Vida",1,"Henry De Bromhead","Darragh O'Keeffe"),("Carsons Dreamboat",2,"Gordon Elliott","Joshua Halford"),("Tacograph",3,"W P Mullins","Charlie O'Dwyer"),("Certosa",4,"W J O'Doherty","Philip Byrnes"),("Zara's Dream",5,"W P Mullins","Danny Mullins"),("Glannagaullitehous",6,"Jonathan Sweeney","Alan O'Sullivan"),("Thelittleballerina",7,"Ian Patrick Donoghue","Mr J Dunne"),("Correen",8,"John Joseph Hanlon","Paddy Hanlon"),("Big Budgie",9,"Mrs Julie Cashin","Phillip Enright"),("Birdie Conway",10,"Noel Meade","E Walsh"),("Wungudi",11,"David Kenneth Budds","Carl Millar"),("Sea Limit",12,"Eugene M O'Sullivan","G B Noonan"),("Becca Sommers",13,"David Harry Kelly","Cian Quirke"),("An Ceanabhan Ban",14,"Lawrence Walshe","John Aherne"),("Kirsca De Thaix","PU","W P Mullins","Mr Elliot Ohgren"),("Okingston Town","PU","Seamus Neville","Ross Sugrue"),("Jennys Pride","PU","Paul John Gilligan","Gavin Brouder"),("Holly's Thunder","RO","Mrs Lorna Fowler","Alex Harvey")]),
"rac_32308417557":("https://www.racingpost.com/results/188/limerick/2026-12-27/936050/",[
("Casey West",1,"P J Rothwell","Darragh O'Keeffe"),("Meet And Greet",2,"Oliver McKiernan","Phillip Enright"),("Krabat",3,"Michael J McDonagh","Cian Quirke"),("Dorking Cock",4,"S R B Crawford","Alan O'Sullivan"),("River Vale",5,"Michael Winters","Kevin A Murphy"),("Cahirdown Boy",6,"E McNamara","Danny Mullins"),("Dundaniel",7,"N F Glynn","Ross Sugrue"),("Cregane Ned","PU","Paul O'Flynn","G B Noonan"),("Tullyveery Lad","PU","David O'Sullivan","Alex Harvey"),("Chavez","PU","Sarah Joanna Connell","Aidan Kelly"),("Soloman Lane","PU","Martin Hassett","Liam McKenna")])}
LADY_PED={
"Savanna Storm":("867330","Ocovango","Imperial Allure",4,162,90),
"Prince Phil":("852422","Linda's Lad","Just A Feeling",5,155,83),
"Moi Mon Vieux":("868463","Ivanhowe","Bayadere",4,152,80),
"Arcon":("704856","Soldier Hollow","Alisar",6,156,89),
"Stone Cold":("816449","Shirocco","Diamond Dust",5,163,94),
"Pink 'n Purple":("848118","Doyen","Lady Friend",5,163,94),
"Both Of Us":("824136","Magna Grecia","Intermittent",4,165,93),
"Josh Central":("813411","Joshua Tree","The Central Lady",5,158,86),
"Lady Blackmore":("843545","Bathyrhon","Pennsylvanie",5,151,79),
"Bargain Hunter":("808876","Ol' Man River","Khazaria",5,142,72),
"Famous Shoes":("780339","New Approach","Ship's Biscuit",4,145,80),
"Chambers":("784515","Inns Of Court","Estemaala",4,142,80)}
def main():
    cp=J.read(J.OUT/"checkpoint.json",{});assert cp["payload_sha256"]==J.digest(cp["payload"])
    groups,anchors,_,_=S.final_roster()
    state=J.read(J.OUT/"state.json",{});doc=J.read(J.OUT/"verified-results.json",{})
    accepted={}
    for r in doc["results"]:
        ids=[rid for rid,g in J.census(DAY,cp["payload"]["declarations"],[],[]).items() if J.validate(r,g,D.datetime.now(J.TZ)) is None]
        if len(ids)==1:accepted[ids[0]]=r
    for rid,(url,rows) in FIELDS.items():
        g=groups[rid];anchor=anchors[rid];by={J.horse(h["horse"]):h for h in anchor["runners"]}
        rr=[]
        for name,pos,tr,jk in rows:
            h=by[J.horse(name)]
            rr.append(dict(horse=h["horse"],position=pos if isinstance(pos,int) else None,status="ran" if isinstance(pos,int) else pos,trainer=tr,jockey=jk,sp=h.get("sp")))
        rr.extend(dict(horse=h["horse"],position=None,status="NR") for h in anchor["runners"] if J.outcome(h)[0]=="NR")
        r=dict(date=DAY,course=g[0]["course"],off_dt=g[0]["race_time"],status="final",runners=rr,external_verification=dict(source=url,source_race_id=rid,full_field_confirmed=True))
        if compatible(r,anchor,g):accepted[rid]=r
    # Keep Stage469's exact roster, plus the same explicit final non-runners.
    cp["payload"]["verified"].update(accepted);cp["payload_sha256"]=J.digest(cp["payload"])
    pending=[{"race_id":rid} for rid in groups if rid not in accepted]
    doc.update(results=list(accepted.values()),held=pending)
    state.update(verified=len(accepted),pending=pending,status="VERIFIED_DAY_INTAKE" if not pending else "PENDING_INCREMENTAL_INTAKE")
    J.write(J.OUT/"checkpoint.json",cp);J.write(J.OUT/"verified-results.json",doc);J.write(J.OUT/"state.json",state)
    db=R.DB/"shared/candidate.sqlite";ref=R.DB/"shared/candidate-reference.csv";m=T.read(R.DB/"manifest.json")
    assert T.sha(db)==m["views"]["shared"]["database_sha256"] and T.sha(ref)==m["views"]["shared"]["reference_sha256"]
    merged,profiles,held=R.ingest(J.OUT)
    active=T.read(R.OUT/"historical-declaration-snapshot.json")["runners"];cards={str(x["horse_id"]):x for x in active}
    reviews=T.read(R.OUT/"shared-form-review.json");old={str(x["horse_id"]):x for x in reviews}
    work=T.read(IN/"gap-worklist.json");ids={str(x["horse_id"]) for x in work["form"]+work["monthly"]};sub=[cards[hid] for hid in ids]
    manual=T.read("data/stage468-monday-consolidated-reviewed-evidence.json")
    index=T.read(R.DB/"stage248-monthly-source-index.json")
    actions=[]
    # Full Uttoxeter field from independent result and each actual public pedigree.
    e=next(x for x in manual["fields"] if x["horse"]=="Lady Blackmore")
    result=T.external_field(e);lady=next(h for h in sub if h["horse"]=="Lady Blackmore")
    assert T.E.parent(lady["sire"])==T.E.parent("Bathyrhon") and T.E.parent(lady["dam"])==T.E.parent("Pennsylvanie I")
    # Exact horse-specific alias: Racing Post profile 8210003 and the trainer\'s own horse page name Pennsylvanie I; Irishracing profile 843545 names Pennsylvanie. Same horse, breeder, sire, age, trainer and independently confirmed start.
    alias_sources=["https://www.racingpost.com/profile/horse/8210003/lady-blackmore/","https://www.alastairralphracing.co.uk/our-horses","https://www.irishracing.com/horse/Lady-Blackmore-FR/843545"]
    rid="irishracing:2026-11-14:uttoxeter:1350";runs=[]
    for h in result["runners"]:
        name=h["horse"];hid,sire,dam,age,lbs,ofr=LADY_PED[name]
        # All full identities are independently recorded. Only the target's
        # exact declaration ID is reused; other IDs are source namespaced.
        hid=str(lady["horse_id"]) if name=="Lady Blackmore" else "irishracing:"+hid
        if name=="Lady Blackmore":sire,dam=lady["sire"],lady["dam"]
        st,pos=T.S.state(h)
        # Age and weights are taken only where independently verified; omitted where uncertain.
        runs.append([rid,"id:"+hid,hid,name,T.I.normname(name),None,None,pos,st,h["trainer"],h["jockey"],ofr,lbs,T.S.M.sp_decimal(h.get("sp")),None,age if name=="Lady Blackmore" else None,None,sire,dam,None,None,None,None])
    data=([rid,"2026-11-14","Uttoxeter","Hurdle","Turf",15+168/220,"Good","Class 5","STAGE470_REVIEWED_IRISHRACING_FULL_FIELD"],runs,"Karina's 60th Birthday Celebration Novices' Limited Handicap Hurdle","1350")
    actions.append({"horse":"Lady Blackmore","source":"https://www.irishracing.com/hong-kong-raceresults/Sat-14th-Nov-2026/Uttoxeter/1350","identity_alias_sources":alias_sources,"status":T.merge_field(db,ref,data)})
    # Resolve monthly-source exact starts without treating a price-only source
    # discrepancy as an identity discrepancy. Never overwrite conflicting
    # pedigree/outcome or create a duplicate start.
    for name,date in (("Jaipaletemps","2026-11-05"),("Katie Daniels","2026-11-04")):
        card=next(x for x in sub if x["horse"]==name);hid=str(card["horse_id"])
        e=next(x for x in manual["fields"] if x["horse"]==name and x["date"]==date)
        r=T.external_field(e);exp={T.V.n(h["horse"]):T.S.state(h) for h in r["runners"]}
        matches=[]
        with sqlite3.connect(db) as c:
            for race_id,co in c.execute("select id,course from historical_races where race_date=?",(date,)):
                if T.venue(co)!=T.venue(r["course"]):continue
                race,rows=T.get_full(c,race_id);by={T.V.n(x[3]):x for x in rows if T.V.st(x)[0]!="NR"}
                if set(by)==set(exp) and all(T.V.st(x)==exp[k] for k,x in by.items()):matches.append((race_id,by[T.V.n(name)]))
            if len(matches)==1:
                race_id,x=matches[0]
                facts=[next(iter(v.values())) for v in index["events"][hid].values() if len(v)==1 and next(iter(v.values()))["date"]==date and T.venue(next(iter(v.values()))["course"])==T.venue(r["course"])]
                if len(facts)!=1:
                    actions.append({"horse":name,"status":"HELD_MONTHLY_SLOT_AMBIGUITY","count":len(facts)});continue
                if T.V.conflict(T.V.aid(x),card):actions.append({"horse":name,"status":"HELD_IDENTITY_CONFLICT","race":race_id});continue
                if facts[0]["outcome"]!=list(T.V.st(x)):actions.append({"horse":name,"status":"HELD_MONTHLY_OUTCOME_CONFLICT"});continue
                # Target identity is independently fixed by pinned monthly
                # pedigree and the exact full result. Fill only missing values.
                for col,i,key in (("horse_source_id",2,"horse_id"),("sire",17,"sire"),("dam",18,"dam")):
                    if not x[i]:c.execute("update historical_runs set "+col+"=? where race_id=? and runner_key=?",(card[key],race_id,x[1]))
                new=c.execute("select horse_source_id,sire,dam from historical_runs where race_id=? and runner_key=?",(race_id,x[1])).fetchone()
                actions.append({"horse":name,"race":race_id,"status":"EXACT_FIELD_FOUND","identity":T.E.exact(card,dict(horse=x[3],horse_id=new[0],sire=new[1],dam=new[2])),"eligible_reference":T.eligible_ref(T.refmap(ref).get(race_id))})
            else:actions.append({"horse":name,"status":"NO_UNIQUE_EXISTING_FULL_FIELD","matches":len(matches)})
    fresh,_,_=T.audit(db,ref,sub,[],True,{"scope":[]})
    for x in fresh:
        if x["status"]=="VERIFIED_RULES_HISTORY":old[str(x["horse_id"])].update(x)
    monthly=T.read(R.OUT/"shared-monthly-source-audit.json");new=R.monthly_compare(sub,index)["shared"]
    by={str(x["horse_id"]):x for x in new};monthly=[by.get(str(x["horse_id"]),x) for x in monthly]
    R.monthly_gate({"shared":reviews},{"shared":monthly})
    gaps=[{"horse":x["horse"],"horse_id":x["horse_id"],"status":x["status"],"expected":x.get("expected")} for x in reviews if R.gap(x) or x["status"]=="PENDING_SAME_DAY_RESULT"]
    mg=[{"horse_id":x["horse_id"],"horse":cards[str(x["horse_id"])]["horse"],"dates":[v["date"] for v in x["missing_starts"]],"conflicts":len(x["conflicts"]),"feature_gaps":len(x["richer_source_fields"])} for x in monthly if x["missing_starts"] or x["conflicts"] or x["richer_source_fields"]]
    gids={str(x["horse_id"]) for x in gaps+mg}
    with sqlite3.connect(db) as c:
        assert c.execute("pragma quick_check").fetchone()==("ok",) and not c.execute("pragma foreign_key_check").fetchone()
        last,n=c.execute("select max(race_date),count(*) from historical_races").fetchone()
    T.dump(R.OUT/"shared-form-review.json",reviews);T.dump(R.OUT/"shared-monthly-source-audit.json",monthly)
    m["views"]["shared"].update(through=last,races=n,database_sha256=T.sha(db),reference_sha256=T.sha(ref));T.dump(R.DB/"manifest.json",m)
    report={**T.read(IN/"summary.json"),"source_run":52162799612,"status":"FINAL_EXCEPTIONS_RECONCILED","final_form_coverage":round(100*(len(active)-len(gids))/len(active),2),"unique_gap_horses":len(gids),"status_counts":dict(C.Counter(x["status"] for x in reviews)),"historical_through":last,"historical_races":n,"current_results":state["status"],"intake_verified":len(accepted),"full_day_census_ready":not pending and not held,"score_ready":False}
    for name,v in (("summary.json",report),("gap-worklist.json",{"form":gaps,"monthly":mg}),("actions.json",actions),("intake-merge.json",{"pending":pending,"held":held,"merged":merged})):
        T.dump(OUT/name,v)
    print("STAGE470_SUMMARY",json.dumps(report),flush=True)
    print("STAGE470_ACTIONS",json.dumps(actions),flush=True)
    print("STAGE470_REMAINING",json.dumps(gaps+mg),flush=True)
if __name__=="__main__":main()
