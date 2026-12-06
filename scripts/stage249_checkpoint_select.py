"""Choose newest eligible sealed predecessor, fail closed on active writers and invalid receipts."""
import json, os, re, subprocess, tempfile
from pathlib import Path

def api(path):
    return json.loads(subprocess.check_output(["gh","api",path],text=True,timeout=45))

def main():
    repo=os.environ["GITHUB_REPOSITORY"];own=int(os.environ["GITHUB_RUN_ID"])
    target=os.environ["TARGET_DAY"];prev=os.environ["RESULT_DAY"]
    requested=os.environ.get("REQUESTED_SOURCE_RUN","").strip()
    if requested and not requested.isdecimal():raise RuntimeError("INVALID_SOURCE_RUN")
    def output(value,reason):
        print("STAGE249_CHECKPOINT_GATE",value,reason,flush=True)
        with open(os.environ["GITHUB_OUTPUT"],"a") as o:o.write("ready="+str(value).lower()+"\n")
    for status in ("in_progress","queued","pending"):
        response=api(f"repos/{repo}/actions/runs?status={status}&per_page=100")
        if response.get("total_count",0)>100:return output(False,"ACTIVE_RUN_CENSUS_TRUNCATED")
        if any(r["id"]!=own and re.search(r"stage(?:239|247|248|249).*?(?:form|recovery|external|sunday|saturday|checkpoint)",r.get("path",""),re.I) for r in response["workflow_runs"]):
            return output(False,"OTHER_RECOVERY_WRITER_ACTIVE")
    if requested:
        candidates=[api(f"repos/{repo}/actions/runs/{requested}")]
    else:
        response=api(f"repos/{repo}/actions/runs?branch=main&status=success&per_page=100")
        candidates=response["workflow_runs"]
    # Prefer newest completed compatible checkpoint, never an arbitrary older branch.
    for r in sorted(candidates,key=lambda x:x.get("updated_at",""),reverse=True):
        if r.get("status")!="completed" or r.get("conclusion")!="success" or r.get("head_branch")!="main":continue
        if not re.search(r"stage(?:239|247|248|249)",r.get("path","")):continue
        run=r["id"]
        arts=api(f"repos/{repo}/actions/runs/{run}/artifacts?per_page=100")["artifacts"]
        for a in arts:
            name=a["name"]
            if a.get("expired") or "sealed" in name or not re.search(r"stage(?:239|247|248|249)",name):continue
            if not any(d in name for d in (target,prev)):continue
            with tempfile.TemporaryDirectory() as tmp:
                try:subprocess.run(["gh","run","download",str(run),"--repo",repo,"--name",name,"--dir",tmp],check=True,timeout=60,capture_output=True)
                except (subprocess.SubprocessError,OSError):continue
                p=Path(tmp)
                try:
                    manifest=json.loads((p/"checkpoint-manifest.json").read_text())
                    receipt=json.loads((p/"checkpoint-receipt.json").read_text())
                except (OSError,ValueError):continue
                if manifest.get("target_exclusive") not in (prev,target):continue
                if receipt.get("source_run")!=run or receipt.get("status")!="ENCRYPTED_ACTIONS_ARTIFACT_SAVED":continue
                aid=receipt.get("artifact_id");digest=str(receipt.get("artifact_digest","")).removeprefix("sha256:")
                if not isinstance(aid,int) or not re.fullmatch(r"[a-f0-9]{64}",digest):continue
                matches=[x for x in arts if x["id"]==aid and not x.get("expired") and str(x.get("digest","")).removeprefix("sha256:")==digest]
                if len(matches)!=1:continue
                w=Path("stage239-work")
                (w/"prior/checkpoint-manifest.json").write_text(json.dumps(manifest))
                (w/"evidence/manifest.json").write_text(json.dumps(manifest))
                (w/"checkpoint-input-receipt.json").write_text(json.dumps(receipt))
                with open(os.environ["GITHUB_ENV"],"a") as o:o.write(f"CHAIN_SOURCE_RUN={run}\n")
                return output(True,"VERIFIED_RECEIPT:"+str(run))
    output(False,"NO_COMPATIBLE_VERIFIED_CHECKPOINT")

if __name__=="__main__":main()
