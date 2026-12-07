"""Exercise the actual HPR linking code on mixed abandonment evidence and
the three exact reviewed field shapes, without restoring private history."""
import sqlite3,tempfile
from pathlib import Path
from unittest.mock import patch
from scripts import stage239_trial_hpr as H

def main():
    proofs=H.reviewed_unrun_fields("2026-12-08")
    ids=("940943","945547","945545")
    selected={p["source_race_id"]:p for p in proofs.values() if p["source_race_id"] in ids}
    assert set(selected)==set(ids)
    fields=[];refs={};keys=set()
    for source,horse in zip(ids,("Ebony King","Lyrical Park","Pink Sheet Pony")):
        p=selected[source];rid=p["race_id"]
        field=[dict(race_id=rid,date=p["date"],course=p["course"],horse=n,sire="Sire",dam="Dam",runner_key=str(i),finish_pos=None,outcome="UNKNOWN") for i,n in enumerate([horse]+p.get("official_starters",[]))]
        refs[rid]={"stage2_race_id":rid,"source_race_id":source,"date":p["date"],"course":p["course"]}
        fields.append(field);key=H.identity(field[0]);keys.add(key)
        sk=H.slot(key,p["date"],p["course"]);hit=[(field[0],key,sk,"UNKNOWN",None)]
        assert H.verified_unrun_field(p,rid,field,refs[rid],hit,set())
        assert not H.verified_unrun_field(p,rid,field,refs[rid],hit,{sk})
        assert not H.verified_unrun_field(p,rid,field,{**refs[rid],"source_race_id":"wrong"},hit,set())
        assert not H.verified_unrun_field(p,rid,[{**field[0],"finish_pos":1,"outcome":"FINISHED"}]+field[1:],refs[rid],hit,set())
    ev={"fields":[],"abandoned":[{"date":"2026-10-26","course":"Wexford"},{"date":"2026-05-23","course":"Haydock","time":"14:00"}]}
    with tempfile.TemporaryDirectory() as d:
        db=Path(d)/"test.sqlite"
        with sqlite3.connect(db) as con:
            con.execute("create table historical_races (race_date text)")
            con.executemany("insert into historical_races values (?)",[(p["date"],) for p in selected.values()])
        with patch.object(H,"evidence",return_value=ev),patch.object(H,"refmap",return_value=refs),patch.object(H.G,"from_db",return_value=iter(fields)):
            links,careers,bad,counts=H.link_candidates(db,Path(d)/"unused.csv","2026-12-08",keys,set())
        assert not links and not careers and not bad and counts.get("externally_verified_unrun_fields")==3,counts
    print("HPR_REGRESSION_OK: mixed meeting/race evidence, three exact exclusions, wrong IDs, completed outcomes and existing rating slots")

if __name__=="__main__":main()
