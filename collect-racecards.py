"""Collect UK/Irish racecards for Racing Hot Pots using the free Racing API.

Preserves the existing 'runners' schema and adds optional race metadata for
race headings. No credentials are written into the published JSON.
"""
import os
import json
import base64
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scripts.recovery_declaration_policy import phase_guard, open_card_request
phase_guard()

USERNAME = os.environ["RACING_API_USERNAME"]
PASSWORD = os.environ["RACING_API_PASSWORD"]
BASE = "https://api.theracingapi.com/v1/racecards/free"
credentials = base64.b64encode(f"{USERNAME}:{PASSWORD}".encode()).decode()

all_runners = []
comment_count = 0
verdict_races = set()
RACE_FIELDS = (
    "race_id", "race_name", "race_class", "pattern", "prize", "distance",
    "distance_f", "distance_round", "going", "going_detailed", "age_band",
    "field_size", "rating_band", "race_status", "sex_restriction",
    "verdict", "tip", "race_comment", "analysis",
)
RUNNER_FIELDS = (
    "form", "age", "lbs", "draw", "number", "ofr", "headgear",
    "owner", "sex", "last_run", "sire", "dam", "silk_url", "silks",
    "comment", "spotlight", "performance_rating", "speed_rating",
    "course_wins", "distance_wins", "course_distance_wins", "course_and_distance_wins",
    "cd_wins", "aw_wins", "turf_wins", "last_handicap_winning_mark",
    "course_winner", "distance_winner", "course_distance_winner", "cd_winner",
    "runner_status", "status", "is_non_runner", "is_withdrawn",
    "is_reserve", "reserve_pending", "reserve_status", "reserve_number",
)

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scripts.stage209_dated_going import apply as apply_stage209_going

coverage_start = datetime.now(ZoneInfo("Europe/Dublin")).date()
fixture_coverage = {}
for day in ("today", "tomorrow"):
    coverage_date = (coverage_start + timedelta(days=int(day == "tomorrow"))).isoformat()
    domestic_fixtures = 0
    coverage_valid = True
    skip = 0
    while True:
        query = urllib.parse.urlencode({"day": day, "limit": 500, "skip": skip})
        request = urllib.request.Request(
            BASE + "?" + query,
            headers={"Authorization": "Basic " + credentials, "Accept": "application/json"},
        )
        with open_card_request(request, timeout=40) as response:
            data = json.load(response)
        racecards = data.get("racecards", [])
        if not isinstance(data.get("racecards"), list) or any(k in data for k in ("error", "errors", "message", "detail")):
            coverage_valid = False
        for race in racecards:
            if not isinstance(race, dict) or not isinstance(race.get("region"), str) or not race["region"].strip():
                coverage_valid = False
            if race.get("region") not in ("GB", "IRE"):
                continue
            domestic_fixtures += 1
            if str(race.get("date"))[:10] != coverage_date:
                coverage_valid = False
            metadata = {field: race.get(field) for field in RACE_FIELDS}
            # Preserve an externally confirmed abandonment even when the API is stale.
            if str(race.get("date"))[:10] == "2026-12-12" and str(race.get("course") or "").strip().casefold() == "doncaster":
                metadata["race_status"] = "abandoned"
            elif str(race.get("race_status") or race.get("status") or "").strip().casefold() in {"abandoned", "cancelled", "canceled", "void"}:
                metadata["race_status"] = "abandoned"
            for runner in race.get("runners", []):
                item = {
                    "date": race.get("date"),
                    "course": race.get("course"),
                    "race_time": race.get("off_dt"),
                    "type": race.get("type"),
                    "surface": race.get("surface"),
                    "horse": runner.get("horse"),
                    "horse_id": runner.get("horse_id"),
                    "trainer": runner.get("trainer"),
                    "trainer_id": runner.get("trainer_id"),
                    "jockey": runner.get("jockey"),
                    "jockey_id": runner.get("jockey_id"),
                }
                item.update(metadata)
                item.update({field: runner.get(field) for field in RUNNER_FIELDS})
                apply_stage209_going(item)
                all_runners.append(item)
                if isinstance(item.get("comment"), str) and item["comment"].strip():
                    comment_count += 1
                if any(isinstance(item.get(k), str) and item[k].strip() for k in ("verdict", "race_comment")):
                    verdict_races.add(str(item.get("race_id")))
        if len(racecards) < 500:
            break
        skip += 500
        time.sleep(2)
    if coverage_valid:
        fixture_coverage[coverage_date] = domestic_fixtures
    time.sleep(2)

output = {
    "collected_at": datetime.now(timezone.utc).isoformat(),
    "source": "The Racing API",
    "fixture_coverage": fixture_coverage,
    "runners": all_runners,
}
Path("data").mkdir(exist_ok=True)
# Stage130: runpy.run_path() starts with scripts/ as sys.path[0].
# Restore the repository root so the shared package imports.
import sys as _rhp_stage130_sys
_rhp_stage130_sys.path.insert(0, str(Path(__file__).resolve().parent))
from scripts.rhp_runner_eligibility import apply_to_racecards
apply_to_racecards(output)
Path("data/racecards.json").write_text(json.dumps(output, indent=2), encoding="utf-8")
print(f"Saved {len(all_runners)} UK/Ireland racecard runners with race metadata")
print(f"API written comments: {comment_count} runners; race verdicts: {len(verdict_races)} races (availability depends on endpoint/plan)")


# Preserve published current and prior-day runner profiles without overwriting older
# rich records with result-only placeholders. Seven-day rolling archive for mobile use.
ARCHIVE = Path("data/racecards-archive.json")
old_rows = []
if ARCHIVE.exists():
    try:
        old_payload = json.loads(ARCHIVE.read_text(encoding="utf-8"))
        old_rows = old_payload.get("runners", []) if isinstance(old_payload, dict) else []
    except (ValueError, OSError) as exc:
        raise SystemExit(f"Refusing to replace unreadable archive: {exc}")
from datetime import timedelta
from zoneinfo import ZoneInfo
cutoff = (datetime.now(ZoneInfo("Europe/Dublin")).date() - timedelta(days=7)).isoformat()
def row_key(r):
    return (str(r.get("date") or ""), str(r.get("course") or "").strip().casefold(),
            str(r.get("race_time") or ""), str(r.get("horse_id") or r.get("horse") or "").strip().casefold())
merged = {row_key(r): r for r in old_rows if isinstance(r, dict) and str(r.get("date") or "") >= cutoff}
for r in all_runners:
    k = row_key(r)
    older = merged.get(k, {})
    merged[k] = {**older, **{name: value for name, value in r.items() if value not in (None, "")}}
archive_payload = {"updated_at": datetime.now(timezone.utc).isoformat(), "source": "The Racing API",
                   "runners": sorted(merged.values(), key=lambda r: (str(r.get("date") or ""), str(r.get("race_time") or ""), str(r.get("horse") or "")))}
tmp = ARCHIVE.with_suffix('.json.tmp')
tmp.write_text(json.dumps(archive_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
tmp.replace(ARCHIVE)
print(f"Racecard archive: {len(archive_payload['runners'])} runner records retained")
