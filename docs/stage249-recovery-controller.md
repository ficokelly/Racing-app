# Stage249 guarded recovery controller — draft / not active

## Operating schedule
Target start 12:00 Europe/Dublin every racing day, for tomorrow's declarations. UTC scheduler slots every 15 minutes from 11:00 through 23:45 UTC handle winter/summer and late generation. A local clock gate and current-day date/race/rank census must pass before recovery. No push trigger. The workflow is on a non-default branch and additionally requires STAGE249_ENABLED=true on main. Do not merge/enable during Sunday selection generation.

## Implemented draft
- Strict full-runner diagnostic audit of both history views, exact historical dates and source IDs, unknown statuses and unresolved identities/scope block; separate required-feature worklist.
- Retained, checksum-verified v135 only. New strict index preserves event-specific ambiguity and narrowly reviewed Rules exceptions.
- Reuse Stage248 identity, local archive, cross-view, exact retained field, reviewed full-field/reference and blank-feature repair helpers. Licensed provider date fallback is bounded; authentication/authorization/rate-limit failures disable it for that run.
- Maximum 25 horses and 10 dates per batch; full re-audit and rollback if new gaps, integrity failure, or row-count regression. No blind retry of a task in the same execution.
- Encrypted checkpoint restore by receipt/hash, candidate-only changes, saved correction registry and batch journal.
- No HPR, trainer/jockey, scoring, publication or live DB writes in this draft.

## Mandatory before production activation
1. Test Python imports, YAML, mock API and offline regression fixtures (not executed yet).
2. Replay original incomplete November 30–December 6 checkpoints in private copies. Compare exact event sets and classifications with independently verified final results. Include synthetic missing IDs, same-name horses, race type conflicts, nonfinishers, SP, voids, partial fields, feature gaps, cutoff mistakes, duplicates and deliberate provider failures. No known unresolved gaps silently pass; no false exclusions; no destructive changes.
3. Certify the full feature policy by model, including HPR eligibility and required metadata. The current all-four feature policy is conservative, not yet calibrated.
4. Implement approved external career/profile and independent results adapters with access rights, durable evidence, exact pedigree and date/full-field cross-checks. The draft reuses already reviewed evidence and the documented provider; it does not automatically prove new debutants or P2P/French-only careers from websites.
5. Connect verified incremental day intake and post-intake re-audit; confirm yesterday's results, overlap, abandonment, and expected history. Scope the HPR gate to applicable races, then trainer/jockey, new Combined first, old comparison and verified app publication. Never bypass these gates.
6. Strengthen scheduler resume/deduplication (no same-input retry loop), shared lock across legacy writers and checkpoint selector scanning/pagination. Wire durable external evidence handoff and event-triggered next stage. Add alert for unresolved exceptions rather than falsely certifying 100%.
7. Check start-gate handling of non-runners, abandoned races, supported model scope and actual publication manifest. Verify the noon gate in both Irish DST seasons. Decide whether publication verification is required in addition to generated selections.
8. Seven-day shadow test, then controlled enablement only after live selections are confirmed and all acceptance criteria pass. Record gap detection, recovery, false clears, regressions, time and manual interventions.

The initial code is untested and not a production-ready autonomous recovery system. The scheduler is deliberately disabled. No 100% guarantee is asserted.
