"""Apply independently reviewed final-result person corrections locally.
Require exact field, source race ID, outcome and original status; no fabricated rides."""
import datetime as D,json,os,re
from pathlib import Path
from urllib.parse import urlparse
from scripts import stage32_form_rebuild as F
from scripts.stage201_recent_history import state

def read(p):return json.loads(Path(p).read_text())
def save(p,d):Path(p).write_text(json.dumps(d,ensure_ascii=False)+"\n")
def main():
    target=D.date.fromisoformat(os.environ["TARGET_DAY"])
    prev=(target-D.timedelta(days=1)).isoformat();first=(target-D.timedelta(days=14)).isoformat()
    doc=read("data/stage251-verified-person-field-repairs.json")
    assert doc["schema"]=="stage251-exact-person-field-repair-v1"
    reg=Path("data/stage210-verified-person-identities.json");registry=read(reg)
    assert registry["schema"]=="stage210-dated-final-identities-v1"
    pool={e["key"]:e for e in registry["records"]};assert len(pool)==len(registry["records"])
    for spec in doc["fields"]:
        day=spec["date"]
        if not first<=day<=prev:continue
        assert len({urlparse(u).hostname for u in spec["sources"] if urlparse(u).scheme=="https"})>=2
        p=F.RESULTS_DIR/(day+".json");z=read(p)
        matches=[r for r in z["results"] if r.get("status")=="final" and F.course_key(r["course"])==F.course_key(spec["course"]) and F.off_key(r.get("off_dt") or r.get("race_time") or r.get("off"))==spec["time"] and str(r.get("external_verification",{}).get("source_race_id"))==spec["source_race_id"]]
        assert len(matches)==1,("FIELD_NOT_UNIQUE",day,spec["course"],spec["time"])
        r=matches[0];rows={F.horse_key(h["horse"]):h for h in r["runners"]}
        expected={F.horse_key(n):(s,pos) for n,pos,s in spec["outcomes"]}
        assert len(rows)==len(r["runners"]) and set(rows)==set(expected),("FIELD_CENSUS_CHANGED",day,spec["time"])
        repair={F.horse_key(x["horse"]):x for x in spec["repairs"]}
        for k,h in rows.items():
            e=repair.get(k)
            if not e:
                assert state(h)==expected[k],("NON_TARGET_OUTCOME_MISMATCH",day,h["horse"],state(h),expected[k])
                continue
            assert h.get("position")==e["old_position"] or str(h.get("position"))==str(e["old_position"]),("POSITION_CHANGED",h)
            assert str(h.get("status")).lower()==e["old_status"].lower() or state(h)==expected[k],("OUTCOME_CHANGED",h)
            for role in ("trainer","jockey"):
                if h.get(role) and F.person_key(h[role])!=F.person_key(e[role]):
                    assert role=="jockey" and e.get("old_jockey") and F.person_key(h[role])==F.person_key(e["old_jockey"]),("PERSON_CONFLICT",h,e)
                    h.pop(role+"_id",None)
                h[role]=e[role]
            if e.get("new_status"):h["status"]=e["new_status"]
            assert state(h)==expected[k] and F.is_starter(h),("STARTER_NOT_VERIFIED",h,state(h))
            key=F.runner_key(day,r["course"],r.get("off_dt") or r.get("race_time") or r.get("off"),h["horse"])
            record={"key":key,"horse":h["horse"],"position":str(h.get("position")).upper(),"trainer":h["trainer"],"jockey":h["jockey"],"source":spec["sources"][0],"corroborating_source":spec["sources"][1],"status":state(h)[0]}
            assert key not in pool or pool[key]==record,("PRIOR_REVIEW_CONFLICT",key)
            pool[key]=record
            h.setdefault("person_evidence",{}).update(trainer=spec["sources"][0],jockey=spec["sources"][0])
            print("EXACT_FINAL_PERSON_FIELD_REPAIR",json.dumps(record),flush=True)
        assert all(state(h)==expected[k] for k,h in rows.items())
        save(p,z)
    registry["records"]=list(pool.values());save(reg,registry)
    p=Path("scripts/stage210_verified_persons.py")
    src,n=re.subn(r"==len\(doc\['records'\]\)==\d+","==len(doc['records'])=="+str(len(pool)),p.read_text())
    assert n==1;p.write_text(src)
    print("EXACT_PERSON_REGISTRY_READY",len(pool),flush=True)

if __name__=="__main__":main()
