"""Shared, date-independent declaration policy for recovery workflows.

Historical recovery consumes a fixed, verified declaration census. Live cards
are required at initial/final/publication checkpoints, never per repair batch.
429 is a deferred checkpoint with a durable retry-after receipt, not permission
to publish stale cards or retry in a tight loop.
"""
import datetime as D
import email.utils
import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

UTC=D.timezone.utc
LIVE_PHASES={"initial","final","publication"}
HISTORICAL_PHASES={"historical","external_review"}

def phase_guard(phase=None,workflow=None,workflow_ref=None):
    phase=phase if phase is not None else os.environ.get("RECOVERY_DECLARATION_PHASE","")
    workflow=workflow if workflow is not None else os.environ.get("GITHUB_WORKFLOW","")
    workflow_ref=workflow_ref if workflow_ref is not None else os.environ.get("GITHUB_WORKFLOW_REF","")
    historical=(re.search(r"historical repairs|bounded exact date recovery",workflow,re.I)
                or re.search(r"/stage\d+-(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|daily|recovery)-batch\.yml@",workflow_ref,re.I))
    if not phase:
        if re.search(r"form census and v135 audit|pinned v135 career audit",workflow,re.I):
            phase="initial"
        elif re.search(r"verified integration and applicable hpr",workflow,re.I):
            phase="final"
        elif re.search(r"verified model selections and publication",workflow,re.I):
            phase="publication"
    if phase in HISTORICAL_PHASES or historical:
        raise RuntimeError("HISTORICAL_RECOVERY_MUST_REUSE_VERIFIED_CENSUS")
    if phase and phase not in LIVE_PHASES:
        raise RuntimeError("UNKNOWN_DECLARATION_CHECKPOINT")
    return phase

def retained_census(doc,target,prior_ids,is_active,now=None):
    now=now or D.datetime.now(UTC)
    stamp=D.datetime.fromisoformat(doc["collected_at"].replace("Z","+00:00"))
    day=D.date.fromisoformat(target)
    assert stamp.tzinfo and stamp<=now,"INVALID_HISTORICAL_SNAPSHOT_TIMESTAMP"
    assert stamp.astimezone(ZoneInfo("Europe/Dublin")).date() in (day-D.timedelta(days=1),day),"INVALID_HISTORICAL_SNAPSHOT_DATE"
    ids=set(map(str,prior_ids))
    rows=[r for r in doc["runners"] if r.get("date")==target and str(r.get("horse_id")) in ids]
    assert ids and len(rows)==len(ids) and {str(r["horse_id"]) for r in rows}==ids,"RETAINED_CENSUS_MISSING_OR_DUPLICATE_ID"
    assert all(is_active(r) for r in rows),"RETAINED_CENSUS_STATUS_CONFLICT"
    return rows

def retry_at(header,now):
    # Honor both HTTP Retry-After formats. Conservative minimum 60 minutes
    # because the shared account is used by other jobs.
    minimum=now+D.timedelta(hours=1)
    if not header:return minimum
    try:
        if str(header).strip().isdigit():
            return max(minimum,now+D.timedelta(seconds=int(header)))
        date=email.utils.parsedate_to_datetime(header)
        if date.tzinfo is None:date=date.replace(tzinfo=UTC)
        return max(minimum,date)
    except (ValueError,TypeError,OverflowError):
        return minimum

def open_card_request(request,timeout=40,opener=None,now=None,receipt_path=None):
    phase=phase_guard()
    opener=opener or urllib.request.urlopen
    try:
        return opener(request,timeout=timeout)
    except urllib.error.HTTPError as error:
        if error.code!=429:raise
        now=now or D.datetime.now(UTC)
        receipt={"status":"DECLARATION_REFRESH_DEFERRED_429","http":429,
                 "target":os.environ.get("TARGET_DAY"),
                 "phase":phase or "unclassified",
                 "run_id":os.environ.get("GITHUB_RUN_ID"),
                 "observed_at":now.isoformat(),
                 "retry_after":retry_at(error.headers.get("Retry-After") if error.headers else None,now).isoformat(),
                 "historical_work_may_continue":True,"score_ready":False}
        path=Path(receipt_path or os.environ.get("RECOVERY_DECLARATION_RECEIPT","stage239-output/racecard-cooldown.json"))
        # Only recovery stages publish a cooldown receipt. Other collector
        # callers still stop on the first 429; they do not get fake fresh cards.
        if receipt_path or phase in LIVE_PHASES:
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(receipt,indent=2)+"\n")
        print(json.dumps(receipt),flush=True)
        if receipt_path or phase in LIVE_PHASES:raise SystemExit(75) from error
        raise

def cooldown_due(receipt,target,now,attempt,run_id):
    return (receipt.get("status")=="DECLARATION_REFRESH_DEFERRED_429"
            and receipt.get("http")==429 and receipt.get("target")==target
            and str(receipt.get("run_id"))==str(run_id)
            and attempt==1 and D.datetime.fromisoformat(receipt["retry_after"])<=now)

def selftest():
    from tempfile import TemporaryDirectory
    from email.message import Message
    now=D.datetime(2026,12,7,18,tzinfo=UTC)
    for workflow,ref in [("Stage250 Tuesday - Targeted verified historical repairs",""),("Future recovery","org/repo/.github/workflows/stage251-wednesday-batch.yml@refs/heads/main")]:
        try:phase_guard("",workflow,ref)
        except RuntimeError:pass
        else:raise AssertionError("HISTORICAL_NETWORK_GUARD_FAILED")
    for p in LIVE_PHASES:assert phase_guard(p,"initial/final","")==p
    assert phase_guard("","Stage251 Wednesday - Verified form census and V135 audit","")=="initial"
    assert phase_guard("","Stage251 Wednesday - Verified integration and applicable HPR","")=="final"
    assert phase_guard("","Stage251 Wednesday - Verified model selections and publication","")=="publication"
    assert not phase_guard("","Unrelated odds refresh","")
    for target in ("2026-12-08","2026-12-09"):
        d=D.date.fromisoformat(target)-D.timedelta(days=1)
        stamp=D.datetime.combine(d,D.time(12),UTC)
        card={"collected_at":stamp.isoformat(),"runners":[{"date":target,"horse_id":"a"}]}
        assert len(retained_census(card,target,{"a"},lambda r:True,stamp))==1
        for ids in ({"b"},{"a","b"}):
            try:retained_census(card,target,ids,lambda r:True,stamp)
            except AssertionError:pass
            else:raise AssertionError("INCOMPLETE_CENSUS_ACCEPTED")
    assert retry_at("120",now)==now+D.timedelta(hours=1)
    assert retry_at("7200",now)==now+D.timedelta(hours=2)
    assert retry_at("Mon, 07 Dec 2026 21:00:00 GMT",now)==now+D.timedelta(hours=3)
    calls=[]
    def reject(*args,**kw):
        calls.append(1)
        h=Message();h["Retry-After"]="7200"
        raise urllib.error.HTTPError("https://example.invalid",429,"rate limited",h,None)
    with TemporaryDirectory() as d:
        path=Path(d)/"hold.json"
        old={k:os.environ.get(k) for k in ("TARGET_DAY","RECOVERY_DECLARATION_PHASE","GITHUB_RUN_ID")}
        os.environ.update(TARGET_DAY="2026-12-08",RECOVERY_DECLARATION_PHASE="final",GITHUB_RUN_ID="123")
        try:
            try:open_card_request(None,opener=reject,now=now,receipt_path=path)
            except SystemExit as e:assert e.code==75
            else:raise AssertionError("429_NOT_HELD")
            r=json.loads(path.read_text())
            assert len(calls)==1 and not r["score_ready"] and r["historical_work_may_continue"]
            assert not cooldown_due(r,"2026-12-08",now,1,123)
            assert cooldown_due(r,"2026-12-08",now+D.timedelta(hours=2),1,123)
            assert not cooldown_due(r,"2026-12-08",now+D.timedelta(hours=2),2,123)
            assert not cooldown_due(r,"2026-12-09",now+D.timedelta(hours=2),1,123)
        finally:
            for k,v in old.items():
                if v is None:os.environ.pop(k,None)
                else:os.environ[k]=v
    print("RECOVERY_DECLARATION_POLICY_OK: historical guard, date rollover, census integrity, Retry-After, zero immediate retries, stale-publication prevention")

if __name__=="__main__":selftest()
