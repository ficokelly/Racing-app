#!/usr/bin/env python3
"""Approved canonical history resolver. No Kaggle network downloads, no stale fallback."""
import hashlib,json,os,shutil,sqlite3,subprocess,tempfile
from pathlib import Path
POINTER=Path("data/canonical-history-source.json")
def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def read_pointer():
    p=json.loads(POINTER.read_text())
    assert p["schema"]=="canonical-history-source-pointer-v1" and p["state"]=="APPROVED_FOR_NEW_RECOVERY"
    assert p["baseline_ready_for_recovery"] is True and p["score_ready"] is False
    assert isinstance(p["version"],int) and p["version"]>0
    assert p["source_handle"]=="deltaromeo/horse-racing-results-ukireland-2015-2025/versions/"+str(p["version"])
    assert isinstance(p["baseline_release_id"],int) and isinstance(p["raw_source_release_id"],int)
    for k in ("database_sha256","reference_sha256","baseline_manifest_sha256","raw_source_manifest_sha256"):
        assert len(p[k])==64 and all(x in "0123456789abcdef" for x in p[k])
    return p
def restore_baseline(dest,target):
    """Restore immutable approved master into new private shared workspace.

    The restored database is a BASELINE, not a score-ready daily checkpoint.
    Fresh daily recovery and verified rolling-rate gates must run next.
    """
    p=read_pointer();dest=Path(dest);repo=os.environ["GITHUB_REPOSITORY"]
    assert p["through"]<target
    assert not (dest/"shared/candidate.sqlite").exists() and not (dest/"shared/candidate-reference.csv").exists()
    assert len(os.environ.get("HISTORY_BACKUP_PASSPHRASE",""))>=32
    release=json.loads(subprocess.check_output(["gh","api",f"repos/{repo}/releases/{p['baseline_release_id']}"],text=True,timeout=60))
    assert release["draft"] is True and release["tag_name"]==p["baseline_release_tag"]
    assets={a["name"]:a for a in release["assets"]}
    parts=sorted(n for n in assets if n.startswith("candidate.tar.gz.gpg.part-"))
    names=parts+["canonical-manifest.json","SHA256SUMS"]
    assert parts and set(names)==set(assets)
    dest.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="canonical-history-",dir=os.environ.get("RUNNER_TEMP")) as t:
        root=Path(t);sealed=root/"sealed";private=root/"private";gpg=root/"gpg"
        for x in (sealed,private,gpg):x.mkdir(mode=0o700)
        for n in names:
            with (sealed/n).open("wb") as f:
                subprocess.run(["gh","api",f"repos/{repo}/releases/assets/{assets[n]['id']}","-H","Accept: application/octet-stream"],stdout=f,check=True,timeout=600)
            assert (sealed/n).stat().st_size==assets[n]["size"] and "sha256:"+sha(sealed/n)==assets[n]["digest"]
        subprocess.run(["sha256sum","--check","--strict","SHA256SUMS"],cwd=sealed,check=True,timeout=180)
        assert sha(sealed/"canonical-manifest.json")==p["baseline_manifest_sha256"]
        m=json.loads((sealed/"canonical-manifest.json").read_text())
        assert m["status"]=="APPROVED_KAGGLE_FIRST_BASELINE" and m["version"]==p["version"] and m["through"]==p["through"]
        assert m["database_sha256"]==p["database_sha256"] and m["reference_sha256"]==p["reference_sha256"]
        assert m["shadow_run"]==p["shadow_run"] and m["score_ready"] is False and m["baseline_ready_for_recovery"] is True
        assert {a["name"] for a in m["archive_parts"]}==set(parts)
        for a in m["archive_parts"]:assert sha(sealed/a["name"])==a["sha256"]
        env=dict(os.environ,GNUPGHOME=str(gpg),CANONICAL_SEALED=str(sealed),CANONICAL_PRIVATE=str(private))
        subprocess.run(["bash","-c",'set -euo pipefail; cat "$CANONICAL_SEALED"/candidate.tar.gz.gpg.part-* | gpg --batch --yes --no-symkey-cache --pinentry-mode loopback --passphrase-fd 3 --decrypt 3<<<"$HISTORY_BACKUP_PASSPHRASE" | tar -xz -C "$CANONICAL_PRIVATE"'],env=env,check=True,timeout=600)
        subprocess.run(["sha256sum","--check","--strict","SHA256SUMS"],cwd=private,check=True,timeout=180)
        db=private/"candidate.sqlite";ref=private/"candidate-reference.csv"
        assert sha(db)==m["database_sha256"] and sha(ref)==m["reference_sha256"]
        with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as c:
            assert c.execute("pragma quick_check").fetchone()==("ok",)
            assert c.execute("select max(race_date),count(*) from historical_races").fetchone()==(p["through"],m["historical_races"])
        shared=dest/"shared";shared.mkdir(exist_ok=True)
        shutil.move(db,shared/"candidate.sqlite");shutil.move(ref,shared/"candidate-reference.csv")
        # Carry the exact provenance and review evidence, not the old score gate.
        (dest/"canonical-baseline-manifest.json").write_text(json.dumps(m,indent=2,sort_keys=True)+"\n")
        for n in ("acceptance-summary.json","alias-summary.json","targeted-summary.json","sp-correction-summary.json","review-post-sp-correction.jsonl"):
            if (private/n).exists():shutil.copy2(private/n,dest/n)
        (dest/"manifest.json").write_text(json.dumps({"target":target,"target_exclusive":target,"source_version":p["version"],"canonical_baseline_release":p["baseline_release_id"],"canonical_baseline_through":p["through"],"views":{"shared":{"through":p["through"],"races":m["historical_races"],"database_sha256":m["database_sha256"],"reference_sha256":m["reference_sha256"]}},"score_ready":False,"production_changed":False},indent=2)+"\n")
    print("CANONICAL_MASTER_RESTORED",json.dumps({"version":p["version"],"through":p["through"],"baseline_release":p["baseline_release_id"],"target":target,"score_ready":False}),flush=True)
    return p
if __name__=="__main__":
    import argparse
    a=argparse.ArgumentParser();a.add_argument("destination");a.add_argument("target");args=a.parse_args();restore_baseline(args.destination,args.target)
