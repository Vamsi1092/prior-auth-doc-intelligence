# Evaluation on the `dev` split (2026-12-22)

10 synthetic cases, leaf requirements only. Every approach ran on the same cases with the same policy; ratios show their numerator and denominator, and undefined ratios are `n/a`. Execution modes: `demo` = demo (labelled facts, no model), `keyword` = keyword rules (no model), `llm` = replay claude-opus-5-5 effort medium, `single_prompt` = replay claude-opus-5-5 effort medium.

## Results

| Approach | Cases | Failed cases | Accuracy | Macro F1 | Supported precision | Gap recall | Gaps routed to review | Exact quotes | Emitted invalid |
|---|---:|---:|---|---|---|---|---:|---|---:|
| demo | 10 | 0 | 1.00 (60/60) | 1.00 (over 6 statuses) | 1.00 (33/33) | 1.00 (6/6) | 0/6 | 1.00 (56/56) | 0/56 |
| keyword | 10 | 0 | 0.83 (50/60) | 0.52 (over 6 statuses) | 0.85 (29/34) | 0.67 (4/6) | 0/6 | 1.00 (106/106) | 0/106 |
| llm | - | - | skipped: no recorded responses in tests/cassettes/llm (replay only; recording needs an approved live run, see docs/evaluation.md) | | | | | | |
| single_prompt | - | - | skipped: no recorded responses in tests/cassettes/single_prompt (replay only; recording needs an approved live run, see docs/evaluation.md) | | | | | | |

- Accuracy: correct leaf statuses / all leaf statuses. Macro F1: mean F1 over the statuses present in the reference set. Supported precision: TP / predicted supported. Gap recall: reference `insufficient`/`not_found` predicted as either / all reference gaps; gaps predicted `needs_review` are counted separately as routed to review.
- Exact quotes: model quotes the validator matched exactly / all quotes returned. Emitted invalid: emitted citations whose span does not reproduce the quote / emitted citations (must be 0).

### Not run

- `llm`: no recorded responses in tests/cassettes/llm (replay only; recording needs an approved live run, see docs/evaluation.md)
- `single_prompt`: no recorded responses in tests/cassettes/single_prompt (replay only; recording needs an approved live run, see docs/evaluation.md)

## `demo`

| Status | Support | TP | FP | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---|---|---|
| supported | 33 | 33 | 0 | 0 | 1.00 (33/33) | 1.00 (33/33) | 1.00 |
| insufficient | 5 | 5 | 0 | 0 | 1.00 (5/5) | 1.00 (5/5) | 1.00 |
| not_found | 1 | 1 | 0 | 0 | 1.00 (1/1) | 1.00 (1/1) | 1.00 |
| conflicting | 1 | 1 | 0 | 0 | 1.00 (1/1) | 1.00 (1/1) | 1.00 |
| needs_review | 6 | 6 | 0 | 0 | 1.00 (6/6) | 1.00 (6/6) | 1.00 |
| not_applicable | 14 | 14 | 0 | 0 | 1.00 (14/14) | 1.00 (14/14) | 1.00 |

Statuses not in the reference set (excluded from macro F1): none.

Confusion matrix (rows expected, columns predicted; empty rows omitted):

| expected \ predicted | supported | insufficient | not_found | conflicting | needs_review | not_applicable |
|---|---:|---:|---:|---:|---:|---:|
| supported | 33 | 0 | 0 | 0 | 0 | 0 |
| insufficient | 0 | 5 | 0 | 0 | 0 | 0 |
| not_found | 0 | 0 | 1 | 0 | 0 | 0 |
| conflicting | 0 | 0 | 0 | 1 | 0 | 0 |
| needs_review | 0 | 0 | 0 | 0 | 6 | 0 |
| not_applicable | 0 | 0 | 0 | 0 | 0 | 14 |

## `keyword`

| Status | Support | TP | FP | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---|---|---|
| supported | 33 | 29 | 5 | 4 | 0.85 (29/34) | 0.88 (29/33) | 0.87 |
| insufficient | 5 | 4 | 2 | 1 | 0.67 (4/6) | 0.80 (4/5) | 0.73 |
| not_found | 1 | 0 | 1 | 1 | 0.00 (0/1) | 0.00 (0/1) | 0.00 |
| conflicting | 1 | 0 | 0 | 1 | n/a (0/0) | 0.00 (0/1) | 0.00 |
| needs_review | 6 | 3 | 2 | 3 | 0.60 (3/5) | 0.50 (3/6) | 0.55 |
| not_applicable | 14 | 14 | 0 | 0 | 1.00 (14/14) | 1.00 (14/14) | 1.00 |

Statuses not in the reference set (excluded from macro F1): none.

Confusion matrix (rows expected, columns predicted; empty rows omitted):

| expected \ predicted | supported | insufficient | not_found | conflicting | needs_review | not_applicable |
|---|---:|---:|---:|---:|---:|---:|
| supported | 29 | 1 | 1 | 0 | 2 | 0 |
| insufficient | 1 | 4 | 0 | 0 | 0 | 0 |
| not_found | 1 | 0 | 0 | 0 | 0 | 0 |
| conflicting | 1 | 0 | 0 | 0 | 0 | 0 |
| needs_review | 2 | 1 | 0 | 0 | 3 | 0 |
| not_applicable | 0 | 0 | 0 | 0 | 0 | 14 |

## Error analysis (plan §8.7)

### `demo`

Per-requirement confusion:

| Requirement | Correct | Errors (expected->predicted: count) |
|---|---|---|
| AI.1 | 1.00 (10/10) | - |
| NI.1 | 1.00 (10/10) | - |
| NI.2 | 1.00 (10/10) | - |
| NI.3 | 1.00 (10/10) | - |
| NI.4 | 1.00 (10/10) | - |
| NI.5 | 1.00 (10/10) | - |

Per case:

| Case | Scenario | Correct |
|---|---|---|
| case_001 | supported | 6/6 |
| case_002 | insufficient_and_not_found | 6/6 |
| case_003 | conflicting_laterality | 6/6 |
| case_004 | negation_planned_ambiguous_date | 6/6 |
| case_005 | unreadable_file_and_injection | 6/6 |
| case_006 | bilateral_month_threshold | 6/6 |
| case_007 | short_trial_unknown_response_old_xray | 6/6 |
| case_008 | acute_injury_pathway | 6/6 |
| case_009 | encrypted_file | 6/6 |
| case_010 | planned_xray_and_injection | 6/6 |

Error categories: none.


### `keyword`

Per-requirement confusion:

| Requirement | Correct | Errors (expected->predicted: count) |
|---|---|---|
| AI.1 | 1.00 (10/10) | - |
| NI.1 | 0.90 (9/10) | supported->needs_review: 1 |
| NI.2 | 0.80 (8/10) | insufficient->supported: 1, supported->insufficient: 1 |
| NI.3 | 0.70 (7/10) | needs_review->supported: 2, not_found->supported: 1 |
| NI.4 | 0.70 (7/10) | needs_review->insufficient: 1, supported->needs_review: 1, supported->not_found: 1 |
| NI.5 | 0.90 (9/10) | conflicting->supported: 1 |

Per case:

| Case | Scenario | Correct |
|---|---|---|
| case_001 | supported | 6/6 |
| case_002 | insufficient_and_not_found | 5/6 |
| case_003 | conflicting_laterality | 5/6 |
| case_004 | negation_planned_ambiguous_date | 4/6 |
| case_005 | unreadable_file_and_injection | 6/6 |
| case_006 | bilateral_month_threshold | 5/6 |
| case_007 | short_trial_unknown_response_old_xray | 5/6 |
| case_008 | acute_injury_pathway | 6/6 |
| case_009 | encrypted_file | 4/6 |
| case_010 | planned_xray_and_injection | 4/6 |

Error categories: spurious fact 4, temporal error 3, extraction miss 1, date or duration error 1, body site or modality error 1.

| Case | Req. | Expected | Predicted | Category | Why |
|---|---|---|---|---|---|
| case_002 | NI.3 | not_found | supported | spurious fact | F1 (meets_all_constraints) matches no labelled fact |
| case_003 | NI.5 | conflicting | supported | extraction miss | label(s) E5 not extracted |
| case_004 | NI.2 | insufficient | supported | spurious fact | F2 (meets_all_constraints) matches no labelled fact |
| case_004 | NI.4 | needs_review | insufficient | date or duration error | F12 vs label E8: date_stated is False, label says True |
| case_006 | NI.4 | supported | not_found | body site or modality error | F9 vs label E5: body_site is None, label says 'knee' |
| case_007 | NI.3 | needs_review | supported | spurious fact | F2 (meets_all_constraints) matches no labelled fact |
| case_009 | NI.3 | needs_review | supported | spurious fact | F3 (meets_all_constraints) matches no labelled fact |
| case_009 | NI.4 | supported | needs_review | temporal error | F6 vs label E2: temporal_state is 'unknown', label says 'completed' |
| case_010 | NI.1 | supported | needs_review | temporal error | F1 vs label E1: temporal_state is 'unknown', label says 'ongoing' |
| case_010 | NI.2 | supported | insufficient | temporal error | F4 vs label E3: temporal_state is 'planned', label says 'ongoing' |
