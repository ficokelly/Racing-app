"""Read-only activation gate; no recovery before noon Dublin or current selections."""
import datetime as D
import json, os
from pathlib import Path
from zoneinfo import ZoneInfo

def publication_ready(cards, forecasts, today):
    if forecasts.get("day")!=today:return False,"STALE_SELECTION_DATE"
    active={}
    for h in cards.get("runners",[]):
        if h.get("date")!=today:continue
        if h.get("non_runner") or str(h.get("status","")).lower() in ("nr","non-runner","nonrunner","withdrawn","abandoned","cancelled"):continue
        rid=h.get("race_id");hid=h.get("horse_id")
        if not rid or not hid:return False,"INVALID_CURRENT_DECLARATION"
        active.setdefault(str(rid),set()).add(str(hid))
    if not active:return False,"NO_CURRENT_DECLARATION_CENSUS"
    if forecasts.get("pending_race_ids"):return False,"PENDING_SELECTIONS"
    seen={}
    for r in forecasts.get("races",[]):
        if r.get("date")!=today:continue
        rid=str(r.get("race_id"))
        if rid in seen:return False,"DUPLICATE_SELECTION_RACE"
        ranked=[h for h in r.get("runners",[]) if h.get("rank") in (1,2)]
        if len({h.get("rank") for h in ranked})!=len(ranked):return False,"DUPLICATE_RANK"
        seen[rid]=ranked
    for rid,hids in active.items():
        ranked=seen.get(rid,[])
        ranks={h["rank"]:str(h.get("horse_id")) for h in ranked}
        if set(ranks)!=(set(range(1,min(2,len(hids))+1))) or not set(ranks.values())<=hids:return False,"MISSING_OR_STALE_SELECTION:"+rid
    return True,"CURRENT_SELECTIONS_GENERATED"

def main():
    now=D.datetime.now(ZoneInfo("Europe/Dublin"));today=now.date().isoformat()
    ready=False;reason="BEFORE_NOON_DUBLIN"
    if now.hour>=12:
        cards=json.loads(Path("data/racecards.json").read_text())
        forecasts=json.loads(Path("data/strategy-combined-14d.json").read_text())
        ready,reason=publication_ready(cards,forecasts,today)
    print("STAGE249_START_GATE",today,ready,reason,flush=True)
    with open(os.environ["GITHUB_OUTPUT"],"a") as out:out.write("ready="+str(ready).lower()+"\n")
    if ready:
        with open(os.environ["GITHUB_ENV"],"a") as out:
            target=(now.date()+D.timedelta(days=1)).isoformat()
            out.write(f"TARGET_DAY={target}\nASKED_DATE={target}\nRESULT_DAY={today}\n")

if __name__=="__main__":main()
