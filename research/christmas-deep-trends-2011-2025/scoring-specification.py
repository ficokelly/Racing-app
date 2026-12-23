import collections as C, csv, datetime as dt, hashlib, json, math, pathlib as P, re, sqlite3, sys
DB=P.Path("db/historical_ukie_staging.sqlite")
OUT=P.Path("out"); OUT.mkdir(exist_ok=True)
META=list(csv.DictReader(open("identity/blinded-identity-inventory.csv",encoding="utf-8-sig")))
def num(v):
    try:
        x=float(v)
        return x if math.isfinite(x) and x>0 else None
    except (TypeError,ValueError):return None
def normal(s):return re.sub(r"[^a-z0-9]+"," ",str(s or "").lower()).strip()
def dist(s):
    s=str(s).lower()
    if '½' in s:s=s.replace('½','.5')
    m=re.search(r"(\d+(?:\.\d+)?)m",s);f=re.search(r"(\d+(?:\.\d+)?)f",s)
    return (8*float(m[1]) if m else 0)+(float(f[1]) if f else 0)
def identity(r):
    n=normal(r["race_name"]); t=normal(r["race_type"]); d=dist(r["distance"]);day=int(r["date"][-2:]);c=r["meeting"]; y=int(r["date"][:4])
    def named(s,regime="standard"):return c+"|"+s+"|"+regime,"NAMED_LINEAGE"
    def slot(s):return c+"|"+str(day)+"|"+s,"CONDITIONS_CANDIDATE"
    h="handicap" in n; nv="novice" in n; maiden="maiden" in n; juv="juvenile" in n
    flat="flat" in t or "flat race" in n
    if c=="Kempton":
        if "king george" in n:return named("King George VI Chase")
        if "christmas hurdle" in n:return named("Christmas Hurdle")
        if "kauto star" in n or "feltham" in n:return named("Kauto Star/Feltham Novice Chase")
        if "wayward lad" in n:return named("Wayward Lad Novice Chase")
        if "desert orchid" in n:return named("Desert Orchid Chase","limited handicap" if h or y>=2023 else "weight for age")
        if "long walk" in n:return None,"TRANSFERRED_OTHER_EVENT"
        if day==26 and t=="chase" and nv and h:return slot("novice handicap chase ~2m4f")
        if day==26 and t=="hurdle" and maiden:return slot("maiden hurdle ~2m")
        if day==26 and t=="hurdle" and nv and not h:return slot("novice hurdle ~2m")
        if day==26 and t=="hurdle" and h and 19<=d<=22:return slot("handicap hurdle ~2m5f")
        if day==27 and t=="chase" and h and 23<=d<=25:return slot("handicap chase ~3m")
        if day==27 and t=="hurdle" and juv:return slot("juvenile hurdle ~2m")
        if day==27 and t=="hurdle" and h and "mares" in n:return slot("mares handicap hurdle ~3m")
        if day==27 and t=="hurdle" and h and 15<=d<=17:return slot("handicap hurdle ~2m")
    else:
        if t=="chase" and nv and d>=23 and ("fort leney" in n or "long distance novice" in n or "neville hotels" in n or "topaz" in n):return named("Fort Leney Long Distance Novice Chase")
        if t=="chase" and nv and 15<=d<=18 and day==26 and "racing post" in n:return named("Racing Post Novice Chase")
        if day==27 and t=="chase" and 15<=d<=18 and ("dial a bet" in n or "rewards club" in n or "reward club" in n):return named("Paddy's Rewards Club/Dial-a-Bet Chase")
        if "future champions" in n and t=="hurdle":return named("Future Champions Novice Hurdle")
        if day==27 and t=="chase" and h and d>=23 and "paddy power" in n:return named("Paddy Power Handicap Chase")
        if day==28 and t=="chase" and d>=23 and ("lexus" in n or "savills" in n or "christmas chase" in n):return named("Savills/Lexus Chase")
        if day==28 and t=="hurdle" and d>=22 and ("christmas hurdle" in n or "savills hurdle" in n):return named("Leopardstown Christmas Hurdle")
        if "pertemps" in n and t=="hurdle":return named("Pertemps Qualifier")
        if day==29 and t=="hurdle" and 15<=d<=17 and any(z in n for z in ("december hurdle","matheson hurdle","ryanair hurdle","istabraq","neville hotels hurdle")):return named("December/Matheson/Ryanair Hurdle")
        if day==26 and maiden and t=="hurdle":
            if "thornton" in n:return named("Thorntons Recycling Maiden Hurdle")
            if "4yo" in n or "4 yo" in n or "tri equestrian" in n:return slot("4yo maiden hurdle ~2m")
            # The other maiden is a distinct slot; only include where unique (two unanchored races => ambiguous).
            return slot("4yo maiden hurdle ~2m") if y>=2013 and 15<=d<=18 else (None,"AMBIGUOUS_EARLY_MAIDEN")
        if day==26 and juv:return slot("juvenile hurdle")
        if day==26 and t=="hurdle" and h and nv:return slot("novice handicap hurdle")
        if day==26 and t=="hurdle" and h:return slot("open handicap hurdle")
        if day==26 and t=="chase" and h:return slot("handicap chase ~2m1f")
        if day==26 and flat:return slot("bumper ~2m")
        if day==27 and t=="hurdle" and maiden and ("3yo" in n or "3 y o" in n or "3 yo" in n):return slot("3yo maiden hurdle")
        if day==27 and t=="chase" and "beginners" in n:return slot("beginners chase ~2m1f")
        if day==27 and t=="hurdle" and h:return slot("handicap hurdle ~2m")
        if day==27 and flat:return slot("bumper ~2m4f")
        if day==28 and t=="hurdle" and maiden:return slot("maiden hurdle ~2m4f")
        if day==28 and t=="hurdle" and h and nv:return slot("novice handicap hurdle")
        if day==28 and t=="hurdle" and h and 18<=d<=21:return slot("handicap hurdle ~2m4f")
        if day in (28,29) and t=="chase" and "beginners" in n:return c+"|beginners chase ~2m5f","CONDITIONS_CANDIDATE"
        if day==28 and flat:return slot("bumper ~2m")
        if day==29 and t=="chase" and h and "opportunity" in n:return slot("opportunity handicap chase")
        if day==29 and t=="hurdle" and "academy" in n:return named("Academy Hurdle")
        if day==29 and t=="hurdle" and maiden:return slot("maiden hurdle ~2m4f")
        if day==29 and t=="hurdle" and "mares" in n and not h:return slot("EBF mares hurdle")
        if day==29 and t=="hurdle" and nv and h:return slot("EBF novice handicap hurdle")
        if day==29 and t=="hurdle" and h and "premier" in n:return slot("premier handicap hurdle")
        if day==29 and flat:return slot("bumper ~2m")
    return None,"UNRESOLVED"
for r in META:
    r["series"],r["identity_basis"]=identity(r)
    r["year"]=int(r["date"][:4])
dup=C.Counter((r["series"],r["year"]) for r in META if r["series"])
for r in META:
    if r["series"] and dup[r["series"],r["year"]]>1:r["series"]=None;r["identity_basis"]="AMBIGUOUS_DUPLICATE"
assert len({r["stage2_race_id"] for r in META})==len(META)
def save(p,obj):P.Path(p).write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False)+"\n")
def conn():
    cx=sqlite3.connect("file:"+DB.resolve().as_posix()+"?mode=ro",uri=True)
    cx.row_factory=sqlite3.Row
    return cx
NR="lower(trim(coalesce(u.outcome,''))) not in ('nr','non runner','non-runner','nonrunner','withdrawn','n/r')"

REF={}
with open("ref/all_races_with_reference_event_ids.csv",encoding="utf-8-sig",newline="") as f:
    for m in csv.DictReader(f):
        if m["date"]<'2026-01-01':
            REF[m["stage2_race_id"]]=(m["race_name"],m["event_id"] if m["match_status"] in ("CURATED_CANDIDATE","REFERENCE_SERIES_CANDIDATE","STRONG_AUTOMATED") else "",m["region_scope"])
SERIES={r["stage2_race_id"]:r["series"] for r in META}
def load_fields(cx,meta,labels):
    cx.execute("drop table if exists selected")
    cx.execute("create temp table selected(id text primary key)")
    cx.executemany("insert into selected values(?)",[(r["stage2_race_id"],) for r in meta])
    base="u.race_id,u.horse_name,u.horse_name_norm,u.horse_country,u.foaled,u.age,u.sex,u.sire,u.dam,u.official_rating,u.weight_lbs,u.trainer,u.jockey,r.race_date,r.course,r.going,r.distance_f,r.race_type,r.surface,r.race_class,d.pattern,d.race_name,d.age_band"
    if labels:base+=",u.finish_pos,u.sp_decimal,u.outcome"
    q="select "+base+" from selected s join historical_runs u on u.race_id=s.id join historical_races r on r.id=s.id left join stage65p_race_details d on d.race_id=r.id where "+NR
    out=C.defaultdict(list)
    for row in cx.execute(q):out[str(row["race_id"])].append(dict(row))
    return out
def hkey(r):return (normal(r["horse_name_norm"] or r["horse_name"]),normal(r["horse_country"]))
def win(r):return str(r.get("finish_pos","")).strip() in ("1","1.0")
def pos(r):return num(r.get("finish_pos"))
def top(r,n):return bool(pos(r) and pos(r)<=n)
def code(r):
    s=normal(r.get("race_type"));title=normal(r.get("race_name") or REF.get(str(r["race_id"]),("","",""))[0])
    if "chase" in s:return "chase"
    if "hurdle" in s:return "hurdle"
    if "nh flat" in s or "bumper" in title or SERIES.get(str(r["race_id"])) and "bumper" in SERIES[str(r["race_id"])]:return "bumper"
    if "flat" in s:return "flat"
    return "unknown"
def grade(r):
    title=normal(r.get("race_name") or REF.get(str(r["race_id"]),("","",""))[0])
    s=normal(str(r.get("pattern") or "")+" "+title+" "+str(r.get("race_class") or ""))
    m=re.search(r"\b(?:grade|group|gr|g)\s*([123])\b",s)
    if m:return int(m[1])
    if "listed" in s:return 4
    return None
def klass(r):
    s=normal(str(r.get("race_class") or ""))
    m=re.search(r"\b(?:class\s*)?([1-7])\b",s)
    return int(m[1]) if m else None
def race_title(r):
    return normal(r.get("race_name") or REF.get(str(r["race_id"]),("","",""))[0])
def foreign(r):
    reg=normal(REF.get(str(r["race_id"]),("","",""))[2])
    return bool(reg and any(x in reg for x in ("foreign","australia","new zealand","overseas")) and not any(x in reg for x in ("uk","ireland")))
def history(cx,fields,cutoff):
    raw={str(r["horse_name_norm"]) for rs in fields.values() for r in rs if r["horse_name_norm"]}
    cx.execute("drop table if exists horses");cx.execute("create temp table horses(name text primary key)")
    cx.executemany("insert or ignore into horses values(?)",[(n,) for n in raw])
    sql="select u.race_id,u.horse_name,u.horse_name_norm,u.horse_country,u.foaled,u.age,u.trainer,u.jockey,u.finish_pos,u.outcome,u.official_rating,u.weight_lbs,u.sp_decimal,r.race_date,r.course,r.going,r.distance_f,r.race_type,r.surface,r.race_class,d.pattern,d.race_name from historical_runs u join horses h on h.name=u.horse_name_norm join historical_races r on r.id=u.race_id left join stage65p_race_details d on d.race_id=r.id where r.race_date>='2005-01-01' and r.race_date<? and "+NR+" order by r.race_date"
    out=C.defaultdict(list)
    for z in cx.execute(sql,(cutoff,)):
        r=dict(z)
        if not foreign(r):out[hkey(r)].append(r)
    return out
def validpast(r,h):
    # Prevent same-name horses with implausible birth year being merged.
    a,b=num(r.get("age")),num(h.get("age"))
    if a and b and abs((int(r["race_date"][:4])-a)-(int(h["race_date"][:4])-b))>1:return False
    return True
def dtdate(s):return dt.date.fromisoformat(s[:10])
def season_start(day):return dt.date(day.year if day.month>=5 else day.year-1,5,1)
def prehistory(r,hist):
    return [h for h in hist.get(hkey(r),[]) if h["race_date"]<r["race_date"] and validpast(r,h)]
def base_features(r,field,hist):
    fp={}
    def flag(family,label,v):
        if v is not None:fp[family+"|"+label]=bool(v)
    def cat(family,label,v,options):
        if v is None or v=="":return
        for x in options:flag(family,label+" = "+str(x),v==x)
    def ranges(family,label,v,thresholds,exact=(),bands=()):
        if v is None:return
        for x in thresholds:
            flag(family,label+" ≤ "+str(x),v<=x)
            flag(family,label+" ≥ "+str(x),v>=x)
        for x in exact:flag(family,label+" = "+str(x),v==x)
        for lo,hi in bands:flag(family,label+" "+str(lo)+"–"+str(hi),lo<=v<=hi)
    # For categorical names the rule vocabulary is completed at race/profile level.
    cats={}
    def dynamic(family,label,v):
        if v:cats[family+"|"+label]=str(v)
    day=dtdate(r["race_date"]);kind=code(r);age=num(r["age"]);orr=num(r["official_rating"]);weight=num(r["weight_lbs"]);trip=num(r["distance_f"]);course=normal(r["course"]);going=normal(r["going"])
    past=prehistory(r,hist);same=[h for h in past if code(h)==kind];wins=[h for h in past if win(h)];sw=[h for h in same if win(h)];last=past[-1] if past else None
    recent=past[-5:];recent3=past[-3:];season=[h for h in past if dtdate(h["race_date"])>=season_start(day)];ss=[h for h in same if dtdate(h["race_date"])>=season_start(day)]
    days=(day-dtdate(last["race_date"])).days if last else None
    ratings=sorted([num(x["official_rating"]) for x in field if num(x["official_rating"])],reverse=True)
    weights=sorted([num(x["weight_lbs"]) for x in field if num(x["weight_lbs"])],reverse=True)
    ranges("age","Age",age,[4,5,6,7,8,9,10],range(3,12),[(i,i+1) for i in range(3,11)]+[(i,i+2) for i in range(3,10)])
    ranges("rating","Official rating",orr,range(85,176,5),(),[(i,i+9) for i in range(80,176,5)]+[(i,i+14) for i in range(90,166,5)])
    if orr and ratings:
        rank=1+sum(x>orr for x in ratings)
        ranges("rating_position","OR rank",rank,[1,2,3,4,5],range(1,5))
        flag("rating_position","Top half of ratings",rank<=math.ceil(len(ratings)/2))
        ranges("rating_position","Pounds below highest OR",ratings[0]-orr,[0,3,5,7,10,15,20])
    ranges("weight","Weight (lb)",weight,range(126,176,4),(),[(i,i+6) for i in range(126,176,7)])
    if weight and weights:
        rank=1+sum(x>weight for x in weights)
        flag("weight_position","Top weight",rank==1)
        flag("weight_position","Bottom half of weights",weight<=sorted(weights)[(len(weights)-1)//2])
        flag("weight_position","Top three weights",rank<=3)
        ranges("weight_position","Pounds below top weight",weights[0]-weight,[0,3,5,7,10,14,21])
    dynamic("breeding","Breeding-country suffix",normal(r["horse_country"]))
    dynamic("pedigree","Sire",normal(r["sire"]))
    dynamic("pedigree","Dam",normal(r["dam"]))
    dynamic("sex","Sex",normal(r["sex"]))
    dynamic("trainer","Trainer",normal(r["trainer"]))
    dynamic("jockey","Jockey",normal(r["jockey"]))
    if r["trainer"] and r["jockey"]:dynamic("connections","Trainer/jockey",normal(r["trainer"])+" / "+normal(r["jockey"]))
    # Count observed history only; coverage and overseas limitations are explicit.
    for family,label,rs in (("experience","Career",past),("discipline_experience","Current discipline",same)):
        ranges(family,label+" starts",len(rs),[1,2,3,4,5,6,8,10,12,16,20,25],range(0,7),[(1,3),(2,4),(3,4),(3,5),(4,6),(5,8),(6,10)])
        ranges(family,label+" wins",sum(win(h) for h in rs),[1,2,3,4,5,8],range(0,5),[(1,2),(2,3)])
        ranges(family,label+" top-three finishes",sum(top(h,3) for h in rs),[1,2,3,4,5,8],range(0,4))
    for k in ("chase","hurdle","bumper","flat"):
        hh=[h for h in past if code(h)==k]
        ranges("career_"+k,k+" recorded starts",len(hh),[1,2,3,4,5,6,8,10,12,16],range(0,5),[(1,3),(2,4),(3,4),(3,5)])
        ranges("career_"+k,k+" wins",sum(win(h) for h in hh),[1,2,3,4,5],range(0,4))
    if past:
        first=past[0];dynamic("career_origin","First recorded race code",code(first))
        reg=normal(REF.get(str(first["race_id"]),("","",""))[2])
        if reg:dynamic("career_origin","First recorded race region",reg)
        flag("career_origin","Previously raced on Flat",any(code(h)=="flat" for h in past))
        flag("career_origin","Previous bumper winner",any(code(h)=="bumper" for h in wins))
        flag("career_form","Unbeaten in observed career",len(wins)==len(past))
        flag("career_form","Unbeaten in current discipline",len(sw)==len(same) if same else None)
        ranges("career_form","Career win rate (%)",100*len(wins)/len(past),[10,20,25,33,40,50,60,75])
        ranges("career_form","Discipline win rate (%)",100*len(sw)/len(same) if same else None,[20,25,33,40,50,60,75])
    if same:
        first=dtdate(same[0]["race_date"])
        flag("experience_season","First season in current discipline",first>=season_start(day))
        prevstart=season_start(day).replace(year=season_start(day).year-1)
        flag("experience_season","First or second season in discipline",first>=prevstart)
    ranges("season","Season starts",len(season),[1,2,3,4,5,6],range(0,5))
    ranges("season","Season wins",sum(win(h) for h in season),[1,2,3,4],range(0,4))
    flag("season","Unbeaten this season",all(win(h) for h in season) if season else None)
    flag("season","Unbeaten this season in discipline",all(win(h) for h in ss) if ss else None)
    ranges("season","Starts this calendar year",sum(h["race_date"][:4]==r["race_date"][:4] for h in past),[1,2,3,4,5,6,8,10])
    ranges("recency","Days since last run",days,[14,21,25,30,35,45,60,75,90,120,180,240,365],(),[(0,30),(15,45),(21,60),(31,60),(61,120),(91,180)])
    if last:
        for i in (1,2,3,4,5):flag("last_run","Finished top "+str(i)+" LTO",top(last,i))
        flag("last_run","Non-finisher LTO",pos(last) is None)
        dynamic("last_run","Last race discipline",code(last))
        flag("last_run","Same discipline LTO",code(last)==kind)
        for n in (1,2,3,4,5):
            if len(recent)>=n:
                flag("recent_form",f"Won all last {n}",all(win(h) for h in recent[-n:]))
                flag("recent_form",f"Top two in all last {n}",all(top(h,2) for h in recent[-n:]))
                flag("recent_form",f"At least one win in last {n}",any(win(h) for h in recent[-n:]))
                ranges("recent_form",f"Wins in last {n}",sum(win(h) for h in recent[-n:]),range(1,n+1))
        ranges("recent_form","Non-finishes in last five",sum(pos(h) is None for h in recent),[1,2,3],range(0,4))
        lastor=num(last.get("official_rating"));lastwt=num(last.get("weight_lbs"));lastdist=num(last["distance_f"])
        ranges("rating_change","OR change since LTO",orr-lastor if orr and lastor else None,[-10,-5,-3,0,3,5,10])
        ranges("weight_change","Weight change since LTO (lb)",weight-lastwt if weight and lastwt else None,[-14,-7,-3,0,3,7,14])
        ranges("distance_change","Distance change from LTO (f)",trip-lastdist if trip and lastdist else None,[-4,-2,-1,0,1,2,4])
        dynamic("prep_course","LTO course",normal(last["course"]))
        if last["course"]:dynamic("prep_course","LTO course and code",normal(last["course"])+" / "+code(last))
        title=race_title(last);race_event=REF.get(str(last["race_id"]),("","",""))[1]
        if race_event:dynamic("prep_race","LTO recurring race identity",race_event)
        if title:
            for a in ("drinmore","john durkan","morgiana","hattons grace","fighting fifth","tingle creek","betfair chase","coral gold cup","hennessy","greatwood","overseas","royal bond","deloitte","lawlors","fortria","clonmel oil","champion chase","novice","beginners","maiden","handicap"):
                flag("prep_race","LTO title contains "+a,a in title)
            if "beginners" in title:dynamic("prep_race","LTO beginners chase course",normal(last["course"]))
            if "novice" in title:dynamic("prep_race","LTO novice race course",normal(last["course"]))
        g=grade(last);cl=klass(last)
        for k in (1,2,3,4):flag("prep_class","LTO Grade/Listed level ≤ "+str(k),g<=k if g else None)
        for k in (1,2,3,4):flag("prep_class","LTO class ≤ "+str(k),cl<=k if cl else None)
        flag("trainer_change","Same trainer as LTO",normal(r["trainer"])==normal(last["trainer"]) if r["trainer"] and last["trainer"] else None)
        flag("jockey_change","Same jockey as LTO",normal(r["jockey"])==normal(last["jockey"]) if r["jockey"] and last["jockey"] else None)
        ranges("prior_market","LTO SP (decimal)",num(last["sp_decimal"]),[2,3,4,5,7,10,15,21,34])
    # Class evidence based only on previously completed races. Missing pattern is unknown.
    for k in (1,2,3,4):
        for fam,label,hs in (("grade","Any discipline",past),("grade_discipline","This discipline",same)):
            known=[h for h in hs if grade(h) is not None]
            flag(fam,label+" previous Grade "+str(k)+" or better run",any(grade(h)<=k for h in known) if known else None)
            flag(fam,label+" previous Grade "+str(k)+" or better win",any(grade(h)<=k and win(h) for h in known) if known else None)
            flag(fam,label+" previous Grade "+str(k)+" or better top-three finish",any(grade(h)<=k and top(h,3) for h in known) if known else None)
    graded=[h for h in same if grade(h) is not None and grade(h)<=3]
    flag("grade_discipline","Won graded novice race",any(win(h) and "novice" in race_title(h) for h in graded) if graded else None)
    for k in (1,2,3,4):
        known=[h for h in same if klass(h) is not None]
        flag("class","Won Class "+str(k)+" or better",any(klass(h)<=k and win(h) for h in known) if known else None)
        flag("class","Placed Class "+str(k)+" or better",any(klass(h)<=k and top(h,3) for h in known) if known else None)
    if past:
        cr=[h for h in past if normal(h["course"])==course]
        flag("course","Previous course run",bool(cr))
        flag("course","Previous course win",any(win(h) for h in cr))
        flag("course","Previous course top-three",any(top(h,3) for h in cr))
        flag("course","Won at course this season",any(win(h) and dtdate(h["race_date"])>=season_start(day) for h in cr))
        festival=[h for h in cr if h["race_date"][5:7]=="12" and 26<=int(h["race_date"][8:10])<=(29 if "leopardstown" in course else 27)]
        flag("festival","Previous Christmas festival run",bool(festival))
        flag("festival","Previous Christmas festival win",any(win(h) for h in festival))
        flag("festival","Previous Christmas festival top-three",any(top(h,3) for h in festival))
        flag("festival","Ran at last year's Christmas festival",any(int(h["race_date"][:4])==day.year-1 for h in festival))
        sid=SERIES.get(str(r["race_id"]))
        if sid:
            sameevent=[h for h in festival if SERIES.get(str(h["race_id"]))==sid]
            flag("same_race","Previous edition run",bool(sameevent))
            flag("same_race","Previous edition win",any(win(h) for h in sameevent))
            flag("same_race","Previous edition top-three",any(top(h,3) for h in sameevent))
        gd=[h for h in past if normal(h["going"])==going] if going else []
        if going:
            flag("ground","Previous win on same source going",any(win(h) for h in gd))
            flag("ground","Previous run on same source going",bool(gd))
        if trip:
            same_dist=[h for h in past if num(h["distance_f"]) and abs(num(h["distance_f"])-trip)<=1]
            flag("distance","Previous win within 1f of race distance",any(win(h) for h in same_dist))
            flag("distance","Previous top-three within 1f",any(top(h,3) for h in same_dist))
            for k in (16,18,20,22,24,26,28):
                flag("stamina",f"Previously won over {k}f or further",any(num(h["distance_f"]) and num(h["distance_f"])>=k and win(h) for h in past))
        flag("jockey_connection","Previous win with today's jockey",any(normal(h["jockey"])==normal(r["jockey"]) and win(h) for h in past) if r["jockey"] else None)
        flag("trainer_connection","Previous win for today's trainer",any(normal(h["trainer"])==normal(r["trainer"]) and win(h) for h in past) if r["trainer"] else None)
    # Fixed independent form comparator; never uses race outcomes, target SP or published post-race ratings.
    orrel=((orr-ratings[-1])/(ratings[0]-ratings[-1]) if ratings[0]>ratings[-1] else .5) if orr and ratings else .5
    recent_finish=(sum((1 if win(h) else .65 if top(h,2) else .4 if top(h,3) else 0) for h in recent3)/len(recent3)) if recent3 else .25
    wr=(len(sw)+1)/(len(same)+3)
    form=.40*orrel+.30*recent_finish+.20*wr+.10*(float(any(win(h) and grade(h) is not None and grade(h)<=3 for h in same)))
    return fp,cats,form,len(past)

MODELS=("DEEP_TRENDS","DEEP_PLUS_FORM","FORM_ONLY")
def extract(cx,year):
    train=[m for m in META if m["year"]<year and m["series"]]
    test=[m for m in META if m["year"]==year]
    F=load_fields(cx,train,True)
    T=load_fields(cx,test,False)
    hist=history(cx,{**F,**T},f"{year}-12-26" if test else f"{year}-01-01")
    def make(meta,fields,training):
        out=C.defaultdict(list);missing=[]
        for m in sorted(meta,key=lambda x:(x["date"],x["stage2_race_id"])):
            f=fields.get(m["stage2_race_id"],[])
            if len(f)<2 or len(set(hkey(r) for r in f))!=len(f) or (training and not any(win(r) for r in f)):
                missing.append(dict(meta=m,reason="INVALID_FIELD"));continue
            rr=[]
            for r in f:
                fp,cats,form,n=base_features(r,f,hist)
                rr.append(dict(r=r,fp=fp,cats=cats,form=form,history_n=n,won=win(r) if training else None))
            out[m["series"]].append((m,rr))
        return out,missing
    a,am=make(train,F,True);b,bm=make(test,T,False)
    print("FEATURE_AUDIT",year,len(train),len(test),sum(len(f) for ff in a.values() for _,f in ff),sum(len(f) for ff in b.values() for _,f in ff),len(am),len(bm),flush=True)
    return a,b,bm
def rule_eval(r,k):
    if k in r["fp"]:return r["fp"][k]
    if " = " in k:
        base,val=k.rsplit(" = ",1)
        if base in r["cats"]:return r["cats"][base]==val
    return None
def market_profile(eds):
    a=C.defaultdict(lambda:[0,0,0,0])
    for m,rs in eds:
        if not all(num(r["r"].get("sp_decimal")) for r in rs):continue
        prices=sorted(num(r["r"]["sp_decimal"]) for r in rs)
        w=sum(r["won"] for r in rs)
        for k,fn in [("Favourite",lambda p:p==prices[0]),("First 4 in market",lambda p:p<=prices[min(3,len(prices)-1)]),("3/1 or shorter",lambda p:p<=4),("8/1 or shorter",lambda p:p<=9),("Double figure odds",lambda p:p>=11)]:
            v=a[k];v[0]+=1;v[1]+=sum(r["won"] and fn(num(r["r"]["sp_decimal"])) for r in rs)/w;v[2]+=sum(fn(p) for p in prices);v[3]+=len(rs)
    return {k:dict(editions=v[0],winner_hits=v[1],runner_matches=v[2],runners=v[3]) for k,v in a.items()}
def stats(eds,keys):
    accum={}
    for i,(m,rs) in enumerate(eds):
        # Denominators are the runners with known values; require >=75% coverage and all winners known.
        sums=C.defaultdict(lambda:[0,0,0,0])
        for r in rs:
            for k,v in r["fp"].items():
                if k not in keys:continue
                q=sums[k];q[0]+=1;q[1]+=int(v);q[2]+=int(r["won"]);q[3]+=int(v and r["won"])
            for base,val in r["cats"].items():
                q=sums[base];q[0]+=1;q[2]+=int(r["won"])
                k=base+" = "+val
                if k in keys:
                    q=sums[k];q[1]+=1;q[3]+=int(r["won"] and True)
        catbases={c for r in rs for c in r["cats"]}
        winner_count=sum(r["won"] for r in rs)
        for k in keys:
            base=k.rsplit(" = ",1)[0] if " = " in k else ""
            if base in sums and base in catbases:
                q=sums.get(k,[0,0,0,0]);q=[sums[base][0],q[1],sums[base][2],q[3]]
            else:q=sums.get(k)
            if not q:continue
            n,p,w,h=q
            if n<.75*len(rs) or w!=winner_count:continue
            e=p/n;y=h/w
            a=accum.setdefault(k,[0,0.,0.,0.,0,0,0.,0.,0.,0.,0,0])
            a[0]+=1;a[1]+=y;a[2]+=e;a[3]+=e*(1-e);a[4]+=p;a[5]+=n
            j=0 if i<len(eds)/2 else 1
            a[6+j*2]+=y;a[7+j*2]+=e;a[10+j]+=1
    return accum
def family_group(k):
    f=k.split("|")[0]
    if any(x in f for x in ("career","experience","discipline","starts","wins","season_count","chase","hurdle","bumper")):return "experience"
    if f in ("lto","recent","recent_form","form","streak","season","unbeaten","recency","days","last"):return "form"
    if "trainer" in f or "jockey" in f:return "connections"
    if f in ("course","festival","same_race"):return "course"
    if "grade" in f or "class" in f:return "class"
    if "prep" in f:return "prep"
    if "rating" in f:return "rating"
    if "weight" in f:return "weight"
    if "breed" in f or "pedigree" in f or f in ("sire","dam","country"):return "breeding"
    return f
def profile(eds):
    vocab=C.Counter()
    keys=set()
    for _,rs in eds:
        for r in rs:
            keys.update(r["fp"])
            vocab.update([k+" = "+v for k,v in r["cats"].items()])
    keys.update(k for k,n in vocab.items() if n>=4)
    raw=stats(eds,keys);trends=[]
    for k,a in raw.items():
        n,h,e,var,p,total,ha,ea,hb,eb,na,nb=a
        if n<1 or total==0 or p<1 or p==total:continue
        cov=h/n;ex=e/n;z=(h-e)/math.sqrt(var+1)
        preferred=cov if h>=e else 1-cov
        expected=ex if h>=e else 1-ex
        stable=na>=2 and nb>=2 and (ha-ea)*(h-e)>=0 and (hb-eb)*(h-e)>=0
        # Both high winner coverage and improvement over field prevalence. Penalize small samples.
        eligible=n>=max(5,math.ceil(.65*len(eds))) and p>=5 and total-p>=5 and preferred>=.6 and preferred-expected>=.12 and abs(z)>=1.0 and stable
        sm=(h+4*ex)/(n+4);eps=0.02
        logmatch=math.log(max(eps,sm)/max(eps,ex));logmiss=math.log(max(eps,1-sm)/max(eps,1-ex))
        trends.append(dict(rule=k,group=family_group(k),editions=n,winner_hits=h,winner_coverage=cov,runner_matches=p,runners=total,expected_winner_coverage=ex,z=z,stable=stable,eligible=eligible,polarity="positive" if h>=e else "negative",match_weight=max(-1.5,min(1.5,logmatch)),nonmatch_weight=max(-1.5,min(1.5,logmiss))))
    trends.sort(key=lambda t:(-abs(t["z"]),-t["editions"],t["rule"]))
    selected=[];groups=set()
    for t in trends:
        if t["eligible"] and t["group"] not in groups:
            selected.append(t);groups.add(t["group"])
            if len(selected)==10:break
    return dict(editions=len(eds),years=[m["year"] for m,_ in eds],basis=eds[-1][0]["identity_basis"],selected=selected,trends=trends,market=market_profile(eds),runners=sum(len(rs) for _,rs in eds))
def ranking(rs,p):
    def tscore(r):
        total=0;known=0;signals=[]
        for t in p["selected"]:
            v=rule_eval(r,t["rule"])
            if v is not None:
                z=t["match_weight"] if v else t["nonmatch_weight"]
                total+=z;known+=1;signals.append(dict(rule=t["rule"],matched=v,weight=z))
        return (total/max(known,1),signals)
    rows=[]
    for r in rs:
        t,s=tscore(r);rows.append(dict(horse=r["r"]["horse_name"],horse_key=hkey(r["r"]),form=r["form"],trend=t,signals=s,history_runs=r["history_n"]))
    # Min-max standardization within field gives fixed hybrid weighting, no outcome tuning.
    def norm(x,k):
        lo=min(r[k] for r in rows);hi=max(r[k] for r in rows)
        return (x[k]-lo)/(hi-lo) if hi>lo else .5
    results={}
    for model in MODELS:
        q=[]
        for r in rows:
            sc=norm(r,"form") if model=="FORM_ONLY" or not p["selected"] else (norm(r,"trend") if model=="DEEP_TRENDS" else .65*norm(r,"form")+.35*norm(r,"trend"))
            q.append(dict(**r,score=sc))
        q.sort(key=lambda r:(-r["score"],-r["form"],r["horse_key"]))
        results[model]=dict(rank1=q[0],rank2=q[1],rankings=q)
    return results
def score(year):
    cx=conn();a,b,missing=extract(cx,year);cx.close()
    profiles={k:profile(v) for k,v in a.items()}
    save(OUT/f"training-profiles-{year}.json",profiles)
    selections=[]
    for sid,eds in b.items():
        for m,rs in eds:
            if not sid or sid not in profiles:
                missing.append(dict(meta=m,reason="NO_PRIOR_EDITION_OR_IDENTITY"));continue
            p=profiles[sid]
            selections.append(dict(meta=m,editions=p["editions"],trend_active=bool(p["selected"]),rules=len(p["selected"]),models=ranking(rs,p)))
    pub=dict(year=year,train_through=year-1,selections=selections,missing=missing)
    p=OUT/f"locked-{year}.json";save(p,pub)
    print("LOCKED",year,len(selections),sum(x["trend_active"] for x in selections),len(missing),hashlib.sha256(p.read_bytes()).hexdigest(),flush=True)
def metrics(rows):
    n=len(rows);priced=[x for x in rows if x["pnl"] is not None];w=sum(x["win"] for x in rows);p=sum(x["pnl"] for x in priced)
    return dict(n=n,wins=w,sr=100*w/n if n else None,priced=len(priced),profit=p,roi=100*p/len(priced) if priced else None,rank2_wins=sum(x["rank2_win"] for x in rows),active=sum(x["active"] for x in rows))
def summary(rows):
    return {model:{course:metrics([r for r in rows if r["model"]==model and (course=="Combined" or r["course"]==course)]) for course in ("Kempton","Leopardstown","Combined")} for model in MODELS}
def settle(year):
    p=OUT/f"locked-{year}.json";pub=json.loads(p.read_text());cx=conn();fields=load_fields(cx,[x["meta"] for x in pub["selections"]],True);cx.close()
    rows=[];missing=list(pub["missing"])
    for x in pub["selections"]:
        m=x["meta"];f=fields.get(m["stage2_race_id"],[]);w=[r for r in f if win(r)];h={hkey(r):r for r in f}
        if not w or len(h)!=len(f):
            missing.append(dict(meta=m,reason="SETTLEMENT_MISSING_OR_DUPLICATE"));continue
        for model,v in x["models"].items():
            r=h.get(tuple(v["rank1"]["horse_key"]));second=h.get(tuple(v["rank2"]["horse_key"]))
            if not r:raise ValueError("Selection not in settlement")
            sp=num(r["sp_decimal"]);won=win(r)
            pnl=(sp/len(w)-1 if sp and sp>1 else None) if won else -1
            rows.append(dict(course=m["meeting"],year=year,race=m["race_name"],series=m["series"],basis=m["identity_basis"],editions=x["editions"],model=model,active=x["trend_active"],rules=x["rules"],horse=r["horse_name"],win=int(won),pnl=pnl,rank2_win=int(bool(second and win(second))),sp=sp))
    save(OUT/f"settled-{year}.json",dict(year=year,locked_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),results=rows,missing=missing))
    print("YEAR_RESULT",year,json.dumps(summary(rows)),flush=True)
def final():
    cx=conn();a,b,missing=extract(cx,2026);cx.close()
    prof={k:profile(v) for k,v in a.items()}
    save(OUT/"final-2011-2025-deep-trend-profiles.json",prof)
    save(OUT/"identity-audit.json",META)
    rows=[r for year in (2023,2024,2025) for r in json.loads((OUT/f"settled-{year}.json").read_text())["results"]]
    summaries=dict(all=summary(rows),trend_active=summary([r for r in rows if r["active"]]),named=summary([r for r in rows if r["basis"]=="NAMED_LINEAGE"]),provisional=summary([r for r in rows if r["basis"]=="CONDITIONS_CANDIDATE"]))
    save(OUT/"performance-summary.json",summaries)
    with open(OUT/"all-selections.csv","w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    with open(OUT/"all-final-trends.csv","w",newline="",encoding="utf-8") as f:
        columns=["series","rule","group","editions","winner_hits","winner_coverage","runner_matches","runners","expected_winner_coverage","z","stable","eligible","polarity","match_weight","nonmatch_weight","selected"]
        writer=csv.DictWriter(f,fieldnames=columns);writer.writeheader()
        for k,p in prof.items():
            selected={t["rule"] for t in p["selected"]}
            for t in p["trends"]:writer.writerow(dict(series=k,**t,selected=t["rule"] in selected))
    for k,s in summaries.items():print("TOTAL_RESULT",k,json.dumps(s),flush=True)
    print("FINAL_PROFILE_COUNT",len(prof),sum(p["editions"] for p in prof.values()),sum(bool(p["selected"]) for p in prof.values()),sum(len(p["trends"]) for p in prof.values()),sum(len(p["selected"]) for p in prof.values()),flush=True)
if sys.argv[1]=="score":score(int(sys.argv[2]))
elif sys.argv[1]=="settle":settle(int(sys.argv[2]))
else:final()
