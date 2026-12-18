# Canonical historical form and Kaggle source policy

Status: V143 migration initiated on 18 December 2026; no production promotion until the acceptance gates below pass.

## One logical source of historical truth

All live scoring model adapters, standalone models, combined routing, form coverage
audits and trainer/jockey historical feature calculation must read the same approved
model-format historical SQLite snapshot and its race reference. Pin each scoring
run to the exact database/reference hashes and target date. No model-specific
copy of historical form may independently override it. Historical replay pins an
as-of snapshot/cutoff and must not consume later results or corrected future
information. Model parameters, probability calibration and routing artifacts are
not historical form databases and are separately versioned.

The retained raw Kaggle archive is upstream evidence, not a second scoring
database. Retain each newly approved version once as a private encrypted immutable
source, with version, dataset handle, file hashes, release ID and actual verified
UK/IE result coverage. Daily recovery never fetches Kaggle again. A new Kaggle
version is reviewed as an incremental source refresh.

## Field authority and reconciliation

1. Inside the UK/Ireland Rules racing scope, prefer the latest verified Kaggle
   runner/result record and nonblank richer fields (comments, ratings, detailed
   form, etc.) over manually entered historical equivalents. Match race and
   horse identity first; preserve established canonical keys, course aliases,
   and race-reference relations. Never identify horses by name alone.
2. Keep externally verified supplemental runs where the latest approved Kaggle
   source does not yet include them. Keep independently verified supplemental
   fields where Kaggle is blank. Do not lose genuine older starts.
3. Do not silently overwrite contradictory finish positions, field membership,
   odds, identities, or essential race metadata. Hold and externally reconcile
   those cases. Avoid duplicate horse starts and duplicate venues/races.
4. Track source version, evidence, reconciliation status, withdrawals,
   source-covered/supplemental fields, and source cutoff. Existing race-level
   source labels are not sufficient to establish every runner field's provenance;
   the audit must consider manual corrections inside previously Kaggle-sourced
   fields, too. Never describe a race as complete solely because it exists.
5. On daily recovery, check the approved canonical DB first, then recover only
   verified uncovered prior starts/fields. Complete form before recalculating
   trainer/jockey rates and generating selections. Verify prior-day date
   coverage and no future/date-of-race result leakage. Preserve the existing
   P2P/French exclusion and verified debutant policy.

## V143 acceptance and promotion

- Current verified rollback checkpoint: Stage424 run 50162007808 artifact
  17166755717, archive SHA256
  8d419fd656ee8ace652f2574146d3afe3292b79261e2eb8ff0d18ad642946e6b;
  history through 17 December 2026.
- Stage430 retains the exact V143 archive and verifies hashes. Stage431 restores
  these immutable inputs and audits whole-field overlap, horse identity, outcome,
  SP and added/differing form fields across the checkpoint. It does not merge or
  promote. Stage431's identity/roster gate is conservative: partial, ungrouped,
  duplicate or ambiguous fields and different course spellings require a targeted
  second pass. Its source-label counts are not definitive manual row-level counts.
- Build a new candidate database, apply the reconciliation rules, and retain the
  old checkpoint. Quantify added races/starts, replaced/enriched manual
  fields, remaining supplemental starts, unresolved conflicts, and unmatched
  source records. Validate dataset coverage, matching, integrity and foreign
  keys, canonical race uniqueness, source hashes and no result leakage.
- Audit data wiring for ALL adapters (including standalone and research/replay
  pipelines). Verify on a frozen scoring cohort; review any changed features and
  scores, with no automatic change to model routes or weights. After acceptance,
  promote the new canonical snapshot explicitly and update every recovery/scoring
  consumer to resolve its version/hash from one approved manifest. Fail closed if
  the selected checkpoint is absent or mismatched; do not silently fall back to
  V135 or another stale history source.
- Do not alter already published selections, historical evaluation receipts,
  or routine production schedules during the migration.

This document defines the desired operating policy, not evidence that the
migration or consumer cutover has already completed.
