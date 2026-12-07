# Stage251 Wednesday recovery: 9 December 2026

**Start:** Tuesday 8 December 2026 at 10:00 Europe/Dublin (UTC in December). GitHub controller schedule checks every 15 minutes until Wednesday 11:00, with workflow completion and reviewed evidence push triggers. Runtime date guard prevents any earlier start or another year's run.

## Verified sequence

1. Authenticate the latest Tuesday final private checkpoint, or use pinned verified zero-gap historical batch 47934140947 and verified Monday intake 47939394376. Restore/decrypt with hash validation. Never use a failed checkpoint.
2. Collect current Wednesday declarations, preserve exact census/identities and run retained V135 complete career import, normalization, individual run/complete-field pass in one initial source session. No fresh Kaggle download.
3. Audit both views and all eligible starts/features; if already fully clear, skip a redundant rolling restore.
4. Otherwise start stage250-recovery-session with the authenticated current-target audit/worker receipt. Freeze reviewed evidence at checkout. Up to eight waves of up to 20 historical dates each, with exact affected-field re-audits and final independent census. Never retry identical evidence. Seal once per session.
5. For outstanding gaps inspect next-repair-diagnostics.json, recovery-playbook.json and exact task logs. Verify complete fields externally using at least two independent approved sources; retain all source identities, outcomes, and actual people. Write reviewed evidence using stage239-evidence-v1 with target 2026-12-09; only exact eligible tasks can advance.
6. Final gate requires 100% in both views, zero monthly feature tasks, valid V135 full-career and individual receipts. Require complete Tuesday Stage248 intake (no pending, future, metadata gaps or source errors). Refresh declarations, ingest verified Tuesday races, re-audit, calculate applicable shared HPR only.
7. Stage251 verified people restores certified Sunday/Monday/Tuesday result inputs, reapplies verified historical person repairs, calculates the exact 14-day window and checks every declared trainer and jockey. Missing activity is not a zero. New verified inactivity evidence: data/stage251-people-inactivity-2026-12-09.json, {"target":"2026-12-09","records":[{"role":"trainer or jockey","id":"exact provider ID","name":"exact name","from":"2026-11-25","through":"2026-12-08","status":"EXTERNALLY_CORROBORATED_NO_ACTIVITY","sources":["two actual independent HTTPS result/profile sources"]}]}. Do not populate this with invented examples. Only a complete receipt and actual published strike-rate file hash may advance.
8. Stage251 Wednesday verified score uses the same Stage241/242 specialist/direct scorer, original recipe pins and process budgets, model artifact cache, full-card rankings, final declaration fingerprint and pre-off gates. Publish new Combined 14D first and independently read back the actual app feed. No stale or partial field may count as complete. Scored ranks are retained in the audit artifact for diagnosis; no automatic publication-only retry is claimed.
9. No unsupported score, unverified zero, unapproved HPR exception, or late publication is permitted. Prior-day intake and live declaration changes may hold a stage; diagnose rather than bypass.

## Corrective dispatch

A first infrastructure setup failure may be retried once, and a verified final declaration rate-limit cooldown may be retried once after the exact due time. For other failed jobs, the watchdog must read actual logs and make a precise reviewed correction. A fresh dispatch after a documented fix is authorized by data/stage251-retry-2026-12-09.json:
```json
{"target":"2026-12-09","retries":[{"workflow":"exact workflow stem","failed_run":123,"inputs":{"source_run":456},"diagnosis":"actual verified cause","correction":"actual tested correction","changed_paths":["actual changed executable or evidence path"]}]}
```
IDs and inputs must be actual numbers/strings as supplied by the controller, not the illustrative placeholders. Audit dispatch inputs are {}; rolling recovery inputs target_day and source_run; final inputs source_run and intake_run; people inputs target_day and source_run; scorer input source_run. The controller checks the actual changed paths, exact latest failed run, trusted preceding checkpoint and successful preflight before dispatch. Do not write a retry authorization without a real corrective change. For unresolved HPR or a new declaration, investigate and repair narrowly before a new final run. If a valid scored rank cache exists, preserve it and use a separately verified publication repair rather than blindly scoring all races again.

## Quality assurance

Stage251 preflight runs controller gate regression, evidence/identity/scope tests, YAML and bash syntax checks, embedded Python compilation, handoff contracts, and actual original specialist materialization for Tuesday and Wednesday. Controller will not dispatch against untested changed executable code. First successful preflight 47942077480; subsequent code changes require their own passing preflight. This is not a live end-to-end certification; tomorrow's declarations, providers and results must still pass actual gates. Older model comparison and optional extended commentary are not chained into this new recovery flow.

## Main links

- .github/workflows/stage251-wednesday-controller.yml
- .github/workflows/stage251-preflight.yml
- .github/workflows/stage251-wednesday-form-audit.yml
- .github/workflows/stage250-recovery-session.yml
- .github/workflows/stage251-wednesday-final-inputs.yml
- .github/workflows/stage251-verified-people.yml
- .github/workflows/stage251-wednesday-verified-score.yml
