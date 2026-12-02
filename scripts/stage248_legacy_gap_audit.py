"""Read-only comparison of current monthly audit gaps with earlier retained history.
Reports only exact identities, date/course/source IDs and transfer eligibility.
"""
import collections as C, csv, json, os, sqlite3, shutil, subprocess
from pathlib import Path
from scripts import stage239_trial_recovery as T
T.TARGET=os.environ["TARGET_DAY"]
ROOT=Path("legacy-check")
def read(p):return json.loads(Path(p).read_text())
def gh(*args):return subprocess.check_output(["gh",*args],text=True,timeout=90)
def restore(run,report,release_id,tag,label):
    root=ROOT/label;sealed=root/"sealed";restored=root/"restored";e=root/"evidence"
    for p in (sealed,restored,e):p.mkdir(parents=True,exist_ok=True)
    repo=os.environ["GITHUB_REPOSITORY"]
    runmeta=json.loads(gh("api",f"repos/{repo}/actions/runs/{run}"))
    assert runmeta["status"]=="completed" and runmeta["conclusion"]=="success" and runmeta["head_branch"]=="main"
    subprocess.run(["gh","run","download",str(run),"--repo",repo,"--name",report,"--dir",str(e)],check=True,timeout=90)
    receipt=read(e/"backup-receipt.json");manifest=read(e/"manifest.json")
    assert receipt["release_id"]==release_id and receipt["tag"]==tag
    rel=json.loads(gh("api",f"repos/{repo}/releases/{release_id}"))
    assert rel["draft"] is True and rel["tag_name"]==tag
    assert {a["name"]:a["size"] for a in rel["assets"]}==receipt["encrypted_assets"]
    for a in rel["assets"]:
        with (sealed/a["name"]).open("wb") as f:
            subprocess.run(["gh","api",f"repos/{repo}/releases/assets/{a['id']}","-H","Accept: application/octet-stream"],stdout=f,check=True,timeout=420)
        assert (sealed/a["name"]).stat().st_size==a["size"]
    subprocess.run(["sha256sum","--check","--strict","SHA256SUMS"],cwd=sealed,check=True)
    env={**os.environ,"SEALED":str(sealed.resolve()),"RESTORED":str(restored.resolve())}
    subprocess.run(["bash","-c",'set -euo pipefail; cat "$SEALED"/history.tar.gz.gpg.part-* | gpg --batch --yes --no-symkey-cache --pinentry-mode loopback --passphrase-fd 3 --decrypt 3<<<"$HISTORY_BACKUP_PASSPHRASE" | tar -xz -C "$RESTORED"'],env=env,check=True,timeout=420)
    assert read(restored/"manifest.json")==manifest
    shutil.rmtree(sealed)
    for view,m in manifest["views"].items():
        db=restored/view/"candidate.sqlite";ref=restored/view/"candidate-reference.csv"
        assert T.sha(db)==m["database_sha256"] and T.sha(ref)==m["reference_sha256"]
        with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as c:
            assert c.execute("pragma quick_check").fetchone()==("ok",)
            assert c.execute("select max(race_date),count(*) from historical_races").fetchone()==(m["through"],m["races"])
    print("LEGACY_SNAPSHOT_VERIFIED",label,flush=True)
    return root,manifest

def examine(root,manifest,requests,cards,label):
    out=[]
    wanted={(x["date"],T.venue(x["course"]),str(x["source_race_id"])) for x in requests}
    raw={x[2] for x in wanted}
    for view in manifest["views"]:
        db=root/"restored"/view/"candidate.sqlite";ref=root/"restored"/view/"candidate-reference.csv"
        refs=T.refmap(ref)
        byslot=C.defaultdict(list);byraw=C.defaultdict(list)
        for rid,r in refs.items():
            rawid=str(r.get("source_race_id") or "").rsplit(":",1)[-1]
            if rawid in raw:byraw[rawid].append(rid)
            slot=(r.get("date"),T.venue(r.get("course")))
            if any(slot==x[:2] for x in wanted):byslot[slot].append(rid)
        with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as c:
            cache={}
            for x in requests:
                slot=(x["date"],T.venue(x["course"]));rid0=str(x["source_race_id"])
                card=cards.get(str(x["horse_id"]));matches=[]
                for rid in sorted(set(byraw[rid0]+byslot[slot])):
                    if rid not in cache:cache[rid]=T.get_full(c,rid)
                    full=cache[rid]
                    if not full:continue
                    race,runs=full;refrow=refs[rid]
                    for h in runs:
                        if T.V.n(h[3])!=T.V.n(x["horse"]):continue
                        if T.V.st(h)[0] in ("UNKNOWN","NR"):continue
                        exact=bool(card and T.E.exact(card,T.V.aid(h)))
                        same_slot=(race[1],T.venue(race[2]))==slot
                        exact_source_id=str(refrow.get("source_race_id") or "").rsplit(":",1)[-1]==rid0
                        data=(race,[u for u in runs if T.V.st(u)[0]!="NR"],refrow.get("race_name"),refrow.get("source_race_id"))
                        matches.append({"historical_race_id":rid,"date":race[1],"course":race[2],"exact_identity":exact,"same_slot":same_slot,"same_source_race_id":exact_source_id,"eligible":T.eligible_ref(refrow),"complete_field":T.valid_field(data),"field_signature":T.digest(data) if exact and same_slot and T.eligible_ref(refrow) and T.valid_field(data) else None})
                safe=[m for m in matches if m["exact_identity"] and m["same_slot"] and m["same_source_race_id"] and m["eligible"] and m["complete_field"]]
                out.append({**x,"backup":label,"source_view":view,"status":"TRANSFER_CANDIDATE" if len(safe)==1 else "REVIEW_MATCH" if matches else "NOT_FOUND","matches":matches})
    return out

def main():
    report=ROOT/"latest";cards={str(r["horse_id"]):r for r in read("data/racecards.json")["runners"] if r.get("date")==T.TARGET}
    requests=[]
    for view in T.VIEWS:
        for r in read(report/(view+"-monthly-source-after.json")):
            requests.extend({"destination_view":view,"horse":r["horse"],"horse_id":r["horse_id"],**x} for x in r["missing_starts"])
    sources=[(46292321767,"stage238d-three-refusal-repairs-46292321767",462549521,"stage238d-history-46292321767-1","previous_reconciled"),(46175390561,"stage218-backup-audit-46175390561",461765965,"stage218-history-46175390561-1","v132_seed")]
    allrows=[];errors=[]
    for run,report,rid,tag,label in sources:
        try:
            root,m=restore(run,report,rid,tag,label)
            rows=examine(root,m,requests,cards,label)
            allrows.extend(rows)
            print("LEGACY_GAP_AUDIT",json.dumps({"backup":label,"rows":len(rows),"counts":dict(C.Counter(r["status"] for r in rows))}),flush=True)
        except (OSError,ValueError,KeyError,RuntimeError,AssertionError,subprocess.SubprocessError) as e:
            errors.append({"backup":label,"error":type(e).__name__})
            print("LEGACY_AUDIT_HELD",label,type(e).__name__,flush=True)
        finally:shutil.rmtree(ROOT/label,ignore_errors=True)
        T.dump(ROOT/"report"/"matches.json",allrows)
    found={(r["destination_view"],str(r["horse_id"]),r["date"],r["source_race_id"]) for r in allrows if r["status"]=="TRANSFER_CANDIDATE"}
    T.dump(ROOT/"report"/"summary.json",{"target":T.TARGET,"requests":len(requests),"unique_transfer_candidates":len(found),"by_destination":dict(C.Counter(x[0] for x in found)),"errors":errors,"production_changed":False})
    print("LEGACY_GAP_SUMMARY",json.dumps(read(ROOT/"report"/"summary.json")),flush=True)
    assert len(errors)<len(sources),"NO_VERIFIED_BACKUP_AUDIT"
if __name__=="__main__":main()
