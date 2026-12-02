# Stage248 daily recovery runbook

## Objective
100% verified eligible form and required HPR coverage for the next UK/Irish racing day. A verified partial checkpoint (e.g. 97%) is preferable to a failed all-or-nothing run. Never label partial coverage as complete, infer outcomes, treat missing history as proof of debut, or modify model features/weights to make a race score. French, overseas and point-to-point scope exclusions require documented evidence.

## Order and handoffs (Irish local time)
1. Current day declarations and results intake: `.github/workflows/stage248-incremental-results.yml`. Hourly from 11:00, additional 15:40/19:35 sweeps and 15-minute evening/overnight retries. Census retained, official full-field result validation, conflict queue. Results artifact `stage248-intake-<result_day>` includes checkpoint.json, state.json, verified-results.json. Workflow success means intake executed, NOT all results verified.
2. Rolling form/HPR: `.github/workflows/stage248-form-hpr.yml`. Hourly at :12 plus evening retries. Target is next local racing date. Discover completed successful matching-date checkpoint report and encrypted archive, verify artifact digest, manifest, SQLite, dates. Prefer same-target checkpoint, otherwise previous-target checkpoint. One-time December 3 seed from Stage247AM only. Never quietly restore an old baseline on subsequent dates.
3. Audit next-day active runners against both Shared and G5 through the day BEFORE current-day racing. Current-day overlaps need a retained earlier expected-run date and a separate pending-result status. Unproven debutants and scope exceptions stay pending.
4. Target form gaps only: verified local declaration/result archives, exact identity and cross-view mirror, rotating date batches from PuntersEdge, authorised Racing API route where available, pinned source plus exact corroboration. Record denial and pinned dataset availability so subsequent attempts do not waste repeated calls. No raw history upload.
5. Apply verified current-day result fields individually to both private databases; only verified identities and actual people metadata. Partial current-day history is not a complete-day marker. Isolate unresolved fields and recheck when new verified intake arrives.
6. Replay HPR per eligible horse in chronological order using unchanged engine, exact history linkage and prior candidate ledger. Existing ratings must be preserved; new or revised records must be idempotent. Missing history/contradictory careers stay quarantined. Verified full-field ties/terminal evidence can discharge issues, not name-only matching.
7. Save a reusable encrypted checkpoint, even when some form or HPR gaps remain. Report with explicit stage status, gap counts and operational errors. `stage248-form-report-<target>` plus `stage248-form-sealed-<run_id>` receipt, manifest, data hashes. Never carry invalid/unverified integrity state forward. A recoverable provider/operational error is not equivalent to a corrupt archive or database. Hard integrity failures must still stop.
8. **Pending implementation:** final 14-day trainer/jockey reconciliation; completeness/coverage audit for today's results and tomorrow's declarations; race-level dependency gate, scoring and stale-protected publication of new Combined 14D first, old combined second. Do not claim automatic end-to-end readiness until tested. Continue valid race-level outputs while holding only races with missing REQUIRED model inputs. No unapproved fallback. Verify live output independently and only retry publication if valid scoring already exists.

## December 2 baseline (first Thursday recovery, run 46881722447)
44 races, 382 active runners. Shared: 53 -> 51 pending; G5: 65 -> 52 pending. 38 distinct missing-form horses across both views, 14 possible debutants (not verified). HPR: 255 verified, 75 exceptions, 52 form-blocked. 403 inserted and 48 revised HPR records. First intake at 12:23: 39 races (14 jumps, 25 AW), 2 elapsed awaiting results, 37 not off, no source errors. Two overlaps: Our Planet and Phidias Ovation. First pinned Kaggle fetch failed with KaggleApiHTTPError; local/source corroboration and cross-view repairs continued. Encrypted checkpoint saved; no production data changed.

## Operational failure policy
- Preserve verified results, previous valid revisions and exact identities. Do not overwrite conflicts; queue them with reasons and source/date.
- Operational provider failures: continue other routes, retain successful work, bound retries. Prioritize untried dates, then revisit pending dates.
- Recoverable form/intake/HPR stage exceptions: retain validated work from other stages; HPR candidate rollback to prior ledger on operational exception.
- Do not bypass hard integrity errors (digest, SQLite corruption, foreign keys, contradictory evidence, future data).
- A green workflow with gaps is `VERIFIED_PARTIAL`, not full readiness; reporting must distinguish run status from coverage.
- No hardcoded previous-day full-race count in daily controller. Record separate discipline census and independently validate coverage.
- Next successful run must verify the latest compatible receipt before using it. Retain reports and encrypted artifacts for 7 days.
- Track unresolved previous-day results at date rollover. **Pending:** automated carryover of old result queues across dates, restart from partial stage on runner timeout, event-based triggering and non-redundant HPR scans. Until tested, scheduled runs may repeat audits and some restores. GitHub cron can be delayed; avoid describing it as guaranteed exact timing.

## Acceptance checks before production handoff
- No missing eligible form per verified race, or explicit hold for affected races.
- Required HPR coverage per actual approved model; no-HPR models are independent of HPR exceptions, not of required form.
- Current-day final result completeness verified against retained census, terminal/abandoned evidence. Actual 14-day people stats validated.
- Every next-day race classified to approved route; no silent drop or duplicate selection.
- Correct output date, valid pre-off declaration fingerprint, new Combined 14D publication first. Verify live app counts, then old combined. If coverage is 97%, publish only genuinely ready races and report remaining 3% clearly once race-level gate is implemented.
- Log all stage starts, completions, gaps, held reasons, repairs, checkpoint and downstream run IDs. Failures must be actionable, not hidden by green status.

## Monthly raw Kaggle source retention (Stage248K)
- Existing history checkpoints preserve imported Kaggle data, but the prior v134 staging release is only a delta, not the full raw source.
- The new `.github/workflows/stage248-kaggle-retention.yml` creates a durable encrypted draft release `stage248-kaggle-source-v134` from exactly version 134, with per-file hashes and archive checksums. Re-running the retention workflow reuses an existing release instead of redownloading. No raw records in public files or artifacts.
- Rolling recovery overrides the former KaggleHub download call with private retained-source restore only when targeted gaps require it. If the source has not yet been retained, alternate routes continue and the source remains explicitly pending. This change is scoped to Stage248, not legacy workflows.
- Stage219A monitors version metadata without downloading. A new monthly version requires a separate pinned retention/import/validation decision; never auto-promote a changed version into live scoring without parity checks. Keep the prior encrypted source until its replacement is verified. Full raw retention and restore are awaiting first successful live validation.

### December 2 Kaggle access exception
Stage248K run 46888230218 returned HTTP 404 for v134. Stage219B run 46175394150 successfully imported v134 on November 28, so the version was previously available. Current public listing still resolves; live version metadata and access need validation. Retention now checks v134 and v132 independently, logs metadata and exact HTTP status, keeps separately named encrypted archives, and never substitutes an unverified version. Daily recovery prefers verified v134; if only v132 is retained, source parsing is limited to the approved v132 date scope through November 20, and actual version is logged. Existing v134 delta and richer DB records remain preserved. A fallback is not proof of v134 availability or full current-month coverage.
