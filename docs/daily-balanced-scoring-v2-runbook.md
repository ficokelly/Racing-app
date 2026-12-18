# Daily Balanced scoring v2 — recovery and release runbook

## Incident review (13–18 December 2026)

Audited the initial scoring receipts/logs for stages 357, 375, 401, 414 and 425.

| Date | Eligible | Initially scored | Missing route | Exact form identity hold |
|---|---:|---:|---:|---:|
| 13 Dec | 27 | 25 | 0 | 2 |
| 14 Dec | 33 | 26 | 6 | 1 |
| 16 Dec | 40 | 36 | 3 | 1 |
| 17 Dec | 45 | 45 | 0 | 0 |
| 18 Dec | 40 | 38 | 2 | 0 |
| Total | 185 | 170 | 11 | 4 |

Initial score coverage 91.9%. Of 15 held races, 11 (73.3%) were missing a Balanced route. The previous runner copied the category list from a single earlier published feed rather than the complete December research evidence, so it only covered that day's race types. A verified form review also did not necessarily mean the scorer's exact historical keys were unambiguous. Thursday's 45/45 initial score was separate from the 44/45 first publication caused by pedigree formatting (Necronaut at Ffos Las); source-confirmed release subsequently restored 45/45.

## Permanent changes

- `data/december-balanced-route-registry.json`: 39 explicit routes from Stage340 V2 pre-target evidence and the approved 63ed675abf2f282e522a41768f395516bde23752 snapshot. Preserve the Stage35 and Stage99 overrides and prior approved pooled/grouped categories. New in-scope sparse categories receive a **labelled** AW or jumps discipline fallback, never fictitious category-specific stats.
- `scripts/daily_balanced_preflight.py`: shared route, scope, jurisdiction, exact scorer identity and release formatting policy. The registry refuses unrecognised models. No overseas/P2P or unsupported race scope is force-routed. Identity conflicts remain a hold, not a fabricated history.
- `scripts/daily_balanced_recovery_preflight.py`: early read-only route and identity worklist from declarations and candidate checkpoint. Exact candidate archive rows are provided for external review. 
- `.github/workflows/daily-balanced-scoring-v2.yml`: reusable/manual workflow. Restore authenticated verified checkpoint and immediately check every target field and horse using the same scorer identity logic. A failed preflight uploads the specific hold list and prevents expensive model-state builds. A first-pass score is successful only when every eligible race has both selections and the archive was verified. Push regressions are preflight-only.
- `.github/workflows/daily-balanced-publication-v2.yml`: reusable/manual release. Complete score receipt required. Every remaining horse must have a finite normalised probability. Verified withdrawals removed; new declarations, contradictory pedigree country, meaningful identity/scope changes and incomplete fields held. Cosmetic country suffix and known course aliases are differentiated from true changes.

## Daily order (replace per-date cloned scoring recipes)

1. Immediately after collecting target-day active declarations, run:

   `PYTHONPATH=.:scripts python -m scripts.daily_balanced_recovery_preflight --target YYYY-MM-DD --cards <declarations.json> --out <worklist.json> --strict`

2. Complete V135-first form recovery and external targeted reconciliation. Before rebuilding trainer/jockey rates, repeat the same command with `--db <candidate.sqlite> --review <shared-form-review.json>`. Resolve every real identity hold using evidence, including conflicting archive keys. Do not waive identity because form recovery is reported as 100%.
3. Reconcile all previous-day results, rebuild and externally verify the 14-day trainer/jockey rates. Seal a verified stage239-layout checkpoint, including the final rate receipt. 
4. Call or dispatch the reusable daily scoring workflow with target_day, checkpoint_run, checkpoint_artifact and checkpoint_sha256 from that authenticated receipt. Do not regenerate a date-specific scoring script or reconstruct routes from yesterday's live feed. Optional preflight_only is for read-only diagnostics.
5. Check receipt: eligible == selected, no blocked form races. Use the reusable publication workflow with target_day, scoring_run, scoring_artifact and scoring_sha256. Check remote readback of today's race count, horse count, probabilities and pending races. No forced NAP/NB.
6. If a truly new or changed declaration or model-family error happens, retain verified rankings and repair only the affected fields. Record both **first-pass scoring coverage** and **publication coverage** separately; genuine scope/conflict is a hold not a success.

## Validation

- Local replay of all 185 race metadata rows from the five audit dates: 185/185 routed. No model changes among the 170 already successfully scored races.
- 11 historical route examples and 10 identity-format/real-change cases passed the local regression after fixing the ambiguous bare suffix DEN (Potters Den).
- Both reusable workflow YAML documents parsed; all embedded Python blocks compiled locally.
- Stage428 completed the separate 18 December release: 40/40 races, 428 remaining horses, no pending races after five verified withdrawals. This does not claim that the initial score was 40/40.
- The remote full-checkpoint preflight regression is deliberately read-only. Verify its receipt before the first full v2 use. True missing or ambiguous external form cannot be automatically guaranteed away.

