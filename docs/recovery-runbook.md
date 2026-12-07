# Hot Pots — daily verified recovery runbook

**Version:** 1.0, 6 December 2026  
**Scope:** UK and Ireland Rules racing, both historical database views, applicable HPR, trainer/jockey form, approved combined model publication.  
**Status:** Operational standard. The individual recovery techniques below have worked in recorded runs. Stage249's complete autonomous chain is not yet certified end-to-end. A workflow conclusion of success is not a coverage or publication certificate.

## 1. Daily acceptance criteria

- Begin next-day recovery at 12:00 Europe/Dublin; aim to publish by 22:00, with pre-off and overnight checks as required. The date-specific Monday controller is not yet a recurring generic noon scheduler.
- Fresh declarations; every active runner audited against both shared and g5-stage167 history and the pinned monthly source. Count missing eligible career starts separately from missing last runs, debutants, scope exclusions and missing model-critical features.
- Zero unresolved required form gaps, including new/changed declarations. Confirm genuine debutants using explicit career evidence; never infer debut from missing data. Exclude genuine point-to-point, French and other overseas form under the current policy; verify any earlier eligible Rules history. A licensed Rules race is not excluded merely because its title mentions point-to-point.
- Complete previous-day field census with known withdrawals, abandonment evidence, final finishing states, identity and actual trainer/jockey. No target-day settlement leakage.
- HPR only for approved models that consume it. Preserve the verified ledger and do not require HPR for non-HPR models. Verify 14-day trainer/jockey coverage, counts and arithmetic.
- New combined first; original combined comparison only after new publication. Confirm complete ranked fields, probability sum, approved model/route, current declarations, pre-off timestamps and actual app feed readback. Record held races, never invent picks or backfill post-off.

## 2. Daily execution sequence

| Step | Action | Exit gate / evidence |
|---|---|---|
| 1 | Restore last verified encrypted checkpoint; collect fresh declarations for target day. | Source run, date cutoff, manifest, archive digest, both SQLite integrity and foreign-key checks. |
| 2 | Run initial census across shared and g5-stage167. | Unique horse IDs, meeting/race counts, exact horse/date tasks, confirmed last eligible start. |
| 3 | Audit all current runners against retained Kaggle V135 (or explicitly approved successor). | Pin version and digest; index complete eligible career events by horse ID/name and both parents. Download once per monthly update, reuse cache; capture missing older starts, feature gaps and unresolved source rows. |
| 4 | Repair local archive and verified cross-view transfer first. | Exact race, full runner identity, outcomes, no collision. Verify each database view after merge. |
| 5 | Run bounded historical-date recovery; use cached complete Kaggle candidate fields plus documented authorised provider results. | Match complete field, eligible region/type, unique IDs, pedigree, known outcomes, actual trainer/jockey, metadata. Seal a new checkpoint and regenerate outstanding worklist. |
| 6 | Switch unresolved cases to the appropriate external evidence method (section 3). | Work other eligible dates; revisit a held date only when new evidence or a genuinely different approved route is available. |
| 7 | In parallel, reconcile previous day's results incrementally. | Complete census; full final results; exact nonfinishers, explicit non-runners, people and identity; no material conflicts or pending fields. |
| 8 | Merge verified prior-day result fields into both restored histories and re-audit current declarations, career sources and overlap runners. | Zero required gaps and unresolved identity/scope conflicts; both database cutoffs strictly before target day. |
| 9 | Determine applicable HPR scope from the approved race classifier and route map. | Ratings only for consumers, verify exact ledger identity/latest eligible start, idempotent replay, no future rows; report non-HPR fields separately. |
| 10 | Rebuild trainer/jockey 14-day form using verified result archive plus approved historical source. | Correct as-of day and full date window; actual identities, wins/runs and arithmetic; no invented zero. |
| 11 | Run approved model families once per verified input snapshot, publish new combined in chronological order. | Fresh declarations/fingerprints, exact model, ranks 1..N, calibrated probabilities sum to one, pre-off validation; preserve prior verified publications. |
| 12 | Run old combined comparison, approved commentary and NAP/NB processing; confirm actual app publication. | Feed race IDs match eligible declaration census, model provenance and odds timestamp correct, no missing/duplicate fields. Report final coverage and compare models; keep failed fields on worklist. |

## 3. Corrective decision playbook

| Blocker | Proven method / corrective rule |
|---|---|
| Recent or older start missing | Check other verified view and local dated archive; then retained V135 complete field and authorised provider. Validate external dated result before reconciliation. |
| Field/course mismatch | Look up exact race by horse/date/course and full published runners. Require unique field, matching identities and known outcomes. Correct only proven equivalent metadata; do not broaden title-based exceptions. |
| Starting price disagreement | Compare the explicit published SP in independent results; convert equivalent fractional/decimal prices. Resolve substantive disagreement only with exact evidence. Preserve other verified fields. |
| Unknown terminal outcome | Use published final result specifying PU/F/UR/BD/REF/etc; never treat unknown as a completed run or disqualification by default. |
| Possible debutant | Inspect exact horse profile/racecard and sire/dam; explicit debut or zero Rules starts, no contradictory eligible career events. |
| Point-to-point / French / overseas | Identify exact excluded race and career scope; validate previous eligible start if one exists. Don't discard entire career because latest start was overseas. |
| Missing trainer/jockey | Use actual final-result people, exact race and full field; do not assume declarations stayed unchanged. Retain proven name aliases; flag substantive conflicts. |
| HTTP 401/402/403/406 | Stop using rejected source for result day, retain provider health across runs; use approved alternative. Revalidate access only after a legitimate change/next day; never evade blocks. |
| HTTP 429 or 5xx | 60-minute / 20-minute cooldown respectively; retain retry time, bound attempts. |
| No progress in a batch | Do not restart entire day or impose arbitrary six-batch cap. Record held horse/date, cause, attempted route, evidence fingerprint; proceed with other unattempted cases. Escalate only exhausted cases. |
| Infrastructure failure | Retry known transient setup failures once with identical inputs; diagnose other errors from logs. Never treat successful process exit as data completeness. |
| Publication conflict | Preserve verified previous feed, re-read main, revalidate declaration fingerprint and pre-off status; retry only safe publication conflict. |

**Source priority:** verified private checkpoints and local archives → retained monthly source → documented authorised APIs → exact public-result corroboration (RacingBrief, Racing Post, Irish Racing, Sporting Life, At The Races and other vetted sources as available). No repeated denied access, no name-only matching, no blanket replacement of prices, outcomes, metadata or exclusions.

## 4. Automation and checkpoint contract

The master controller is a separate workflow. It should make orchestration decisions without rewriting the approved recovery/model recipes. Run on completion and periodic checkpoint; avoid duplicate dispatches and concurrent writes to the same restored database. Independent evidence collection and Sunday results reconciliation may run concurrently, but merge database modifications from a single verified predecessor.

At each handoff require: target date, trusted successful predecessor and artifact digest, manifest/DB integrity, source cutoff and no future rows, refreshed declaration census, counts by database view, exact outstanding worklist, blocker classification and source evidence, provider health, and a validated checkpoint receipt. Record genuine before/after differences; a workflow's green check alone is not enough. For each held case use finite, evidence-based method switching, not repeated identical attempts.

**Controller currently:** date-specific Monday file, event-driven plus scheduled checkpoints (GitHub schedules can be delayed); bounded workers continue unattempted dates and newly evidenced dates. The controller does not yet independently obtain all external evidence for arbitrary conflicts. The final-inputs and scoring chain is configured but not proven in a completed end-to-end execution. Old-model comparison, NAP/NB and full app readback still need explicit automated acceptance tests. The recurring generic noon kickoff is a required future improvement, not a confirmed active feature.

## 5. Verified examples and links

- [Sunday 6 Dec priority HPR checkpoint](https://github.com/ficokelly/Racing-app/actions/runs/47644186804): sealed historical/HPR baseline; reuse the verified private checkpoint, not an arbitrary live snapshot.
- [Saturday exact external results recovery](https://github.com/ficokelly/Racing-app/actions/workflows/stage248-sunday-saturday-exact-intake.yml): exact public result-field method, including independent RacingBrief corroboration.
- [Monday initial census](https://github.com/ficokelly/Racing-app/actions/runs/47660996890): 30 races, 313 active runners, 48 initial gaps.
- [V135 career audit](https://github.com/ficokelly/Racing-app/actions/runs/47662079419): 63 gaps after deeper all-runner audit; additional career gaps were correctly surfaced.
- [Batches 1–6](https://github.com/ficokelly/Racing-app/actions/runs/47669580322): 63 → 49 outstanding horses; verified progress was made. The fixed batch limit was a design error and was removed.
- [Batch 7](https://github.com/ficokelly/Racing-app/actions/runs/47694042966): no progress, Jaccours field/course mismatch and Watcha Snoop historical SP disagreement. The correct response is targeted external review and continuation of unrelated tasks, not indefinite repetition.
- [Provider safeguards and fallback test](https://github.com/ficokelly/Racing-app/actions/runs/47694194318): persistent 403/406 denial state, fallback tests passed, three fields had missing people recovered. Day completeness was still 16/22.
- [Latest read-only worklist](https://github.com/ficokelly/Racing-app/actions/runs/47716627494): lists exact remaining horse/date pairs and prior pending race IDs. Latest Sunday result run [47716270906](https://github.com/ficokelly/Racing-app/actions/runs/47716270906) surfaced 10 held fields, 12 verified, no missing metadata. The decrease reflects conflicts, not data loss; reconcile those conflicts before promotion.
- [Independent controller](https://github.com/ficokelly/Racing-app/actions/workflows/stage249-monday-controller.yml), [bounded worker](https://github.com/ficokelly/Racing-app/actions/workflows/stage249-monday-batch.yml), [final inputs](https://github.com/ficokelly/Racing-app/actions/workflows/stage249-monday-final-inputs.yml), [verified scoring](https://github.com/ficokelly/Racing-app/actions/workflows/stage249-monday-verified-score.yml).
- [Monday reviewed evidence](https://github.com/ficokelly/Racing-app/blob/main/data/stage249-evidence-2026-12-07.json): source-specific records, subject to database readback. [Sunday reviewed result evidence](https://github.com/ficokelly/Racing-app/blob/main/data/stage249-sunday-results-review.json): exact reviewed terminal states and missing field.

## 6. Regression test and daily sign-off

Test every new recovery correction against a previously successful case and an intentionally conflicting/invalid case before marking it permanent. Required tests: duplicate runner and conflicting pedigree, non-runner/terminal outcome, equal and unequal SP, provider denial persistence, source cooldown, fresh declaration delta, no-progress with remaining eligible work, new evidence reopening a held case, checkpoint integrity, HPR dependency classification, 14-day people coverage, model route parity, declaration fingerprint change, pre-off gate, and full publication readback. Retain the successful run IDs and before/after coverage.

Daily sign-off report: target date; number of races/active runners; coverage and missing starts in each database; number and reasons for held/excluded/debut cases; prior-day results verified/declared; HPR applicable and completed races; trainer/jockey coverage; new combined races published/expected; old combined comparison status; app readback; provider health; run links. **Only label recovery complete when all applicable acceptance gates pass.** If the 22:00 target is missed, show exactly why and what safe corrective work remains rather than asserting completion.

## 7. Sunday 6 December incident: result-conflict regression

[Exact diagnostics](https://github.com/ficokelly/Racing-app/actions/runs/47717637529) showed six fields held for SP representation and four for outcome/withdrawal representation; three actual rider discrepancies were also identified. Normalize equivalent fractional prices and compare validated starter sets rather than treating an explicitly withdrawn horse omitted by one source as an outcome disagreement. Never equate rounded decimal reconstructions such as 40/29 with the published 11/8 merely by tolerance. Use a uniquely matched complete external field to select the explicitly published SP, and preserve the original competing values in the resolution audit. The three date/race-specific actual rider corrections (Touch Me Not, Tradonthebay, Atlantic Gamble) are backed by multiple final-result sources in [review evidence](https://github.com/ficokelly/Racing-app/blob/main/data/stage249-sunday-results-review.json). Do not apply a global jockey substitution. [First normalization test](https://github.com/ficokelly/Racing-app/actions/runs/47717818854) completed with 14/22 races verified; remaining eight fields require the exact published-value correction path. [Corrective run](https://github.com/ficokelly/Racing-app/actions/runs/47718149089) achieved VERIFIED_DAY_INTAKE with 22/22, zero pending fields, zero metadata conflicts and zero missing metadata at 23:49 on 6 December. [04:42 overnight recheck](https://github.com/ficokelly/Racing-app/actions/runs/47750849346) confirmed the same 22/22 result; persistent 403/406 safeguards stayed active. The entire previous-day census must be verified before final integration.

## 8. Monday 7 December incident: empty recovery batch loop

**Incident:** At 08:04, batch 62 completed with 18 outstanding horses, 52 exact-task entries across both views, zero target dates, zero actions and zero requests. The same 18 outstanding horses were already reported at 04:52 (batch 41). The worker nevertheless returned CONTINUE_BOUNDED_REPAIR and launched batch 63. The controller reported BATCH_RUNNING at its checks rather than detecting the absence of real work. The overnight goal was missed: the current census was 308 active runners across 30 races, 290 cleared (94.2%), 9 missing form and 9 missing older monthly career form in the more incomplete view. No HPR or selections had been generated by this chain. Sunday result intake was already 22/22 verified and was not the cause of the historical-form loop.

**Root cause:** The initial repair scope was computed from raw horse-form reviews and actual missing dates in the monthly source audit. The continuation scope was computed differently: monthly_tasks created a shallow copy of the review lists, then monthly_gate modified the shared row objects in place to mark horses MISSING_MONTHLY_CAREER. Consequently a horse's already verified latest start could become a spurious missing date in the continuation queue. Batch 62 advertised six supposedly unattempted dates (29 Oct; 9, 18, 25, 27 and 29 Nov), but selected no genuine repair scope. A nonempty continuation list alone triggered the next worker; neither worker nor controller checked that the list represented actual missing starts. Removing the earlier arbitrary six-batch cap without correcting this inconsistency allowed repeated empty batches. This was an orchestration defect, not a provider outage or successful form recovery.

**Corrective changes deployed:**

- Use one shared queue function to calculate both the initial and remaining date scope from raw missing-form reviews and explicit monthly missing-start records, before the reporting gate can mutate labels. Keep exact tasks separate from reporting status.
- Require real eligible dates and selected horses before starting a nonempty repair queue. Empty batches may report the remaining external-evidence requirements but cannot self-dispatch another batch. Do not equate elapsed execution or a green job with progress.
- Retain attempted date and reviewed-evidence fingerprints. Only genuinely unattempted dates or dates with new evidence are eligible for further automated repairs; preserve all held cases for targeted review. No arbitrary total-batch cap; no identical empty retry.
- Controller honours the versioned finite-worklist decision, validates the direct predecessor and receipt, permits a legacy checkpoint migration, and avoids repeatedly downloading the entire long predecessor chain. It reports NO_REAL_ELIGIBLE_WORK with the exact residual cases if exhausted, not a misleading successful recovery.
- Preserve the latest verified sealed history and independently verified Sunday intake. Do not restart the full census, bypass unresolved required form, or change model criteria.

**Regression acceptance:** Shared queue self-test covers a horse with a verified latest start and a missing older start; already attempted cases with no new evidence; untouched dates still eligible after one case stalls; new evidence reopening a held date once; unchanged evidence remaining held; and legacy queue migration. The worker runs this self-test before restoring the encrypted checkpoint. Production acceptance requires a fixed worker's real readback, no repeated empty successor, and controller agreement on the held worklist. External-evidence acquisition remains incomplete and the subsequent historical repair and model stages must still be verified; do not declare full recovery merely because the loop is stopped.

**Evidence:** [Batch 41](https://github.com/ficokelly/Racing-app/actions/runs/47751227724), [batch 62](https://github.com/ficokelly/Racing-app/actions/runs/47775946773), [controller check](https://github.com/ficokelly/Racing-app/actions/runs/47775509633). Implementation: [shared queue and regression tests](https://github.com/ficokelly/Racing-app/blob/main/scripts/stage249_recovery_queue.py), [worker correction](https://github.com/ficokelly/Racing-app/commit/3b2d6d314b6e2505806a9ea0d5503facb7f844ea), [controller correction](https://github.com/ficokelly/Racing-app/commit/1afac667cb494f4db04b63f0ad7bdd302aadfc0d).

**Live validation, 08:33 on 7 December:** [Batch 65](https://github.com/ficokelly/Racing-app/actions/runs/47779819016) passed the finite queue regression tests and returned EXTERNAL_EVIDENCE_OR_DEBUT_REVIEW_REQUIRED, with zero unattempted dates, zero new-evidence dates, and no empty successor dispatch. The exact-task count fell from 52 to 35 by removing phantom entries; this is a queue correction, not recovered form. The 18 genuine horse gaps across 308 active runners remain (9 recent, 9 older career in g5-stage167), and 11 historical dates require targeted external review. Sunday intake remains independently verified at 22/22. Full end-to-end recovery is still incomplete.
