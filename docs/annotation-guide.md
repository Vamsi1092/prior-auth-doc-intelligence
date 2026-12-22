# Annotation guide

How the ground-truth labels in `fixtures/cases/*/spec.yaml` are decided. Labels are always written by a person, never by the model under evaluation. **All cases are synthetic:** fictional patients (`SYN-` references), fictional clinics and fictional providers.

## Where things live

| File | Written by | Contents |
|---|---|---|
| `spec.yaml` | a person | Case metadata, document bodies with evidence markers, fact labels, expected outcomes with a reason for each |
| `docs/*.txt`, `docs/*.pdf` | the generator | The rendered documents. They are committed, so their SHA-256 hashes stay stable |
| `labels.json` | the generator | Located spans (offsets into the canonical extracted text), file hashes and the expected statuses |

To regenerate: `uv run python scripts/generate_fixtures.py`. The output is byte-identical unless a spec or the generator changed, and `tests/unit/test_fixtures.py` checks this.

## Marking evidence

Wrap the exact words that carry a fact in a marker: `[[E1|ongoing left knee pain]]`.

- **Mark the smallest span that states the whole fact.** Every value you label must be visible inside the marker:
  - A duration needs its number and unit: `[[E3|Pt completed 6 weeks of PT]]`.
  - An event date needs the date as written: `[[E5|XR KNEE LEFT 3 VIEWS, DATE OF EXAM: 10/14/2026]]`.
  - A side (left, right, bilateral, L, R, Lt, Rt) must appear inside the marker for laterality to be anything other than `unknown`.

  This mirrors the validator's literal-value guards (plan §5.6). A value that isn't in the quote would be discarded anyway.
- **Every marker gets exactly one fact label,** and every fact label points to one marker.
- **Image-only (scanned) documents carry no markers.** Their text cannot be read, so it cannot be cited.

## Labelling facts

Fact labels use the extraction schema (`FactLLM`), so the same fields are compared during evaluation.

| Field | Rule |
|---|---|
| `fact_type` | What the span is about: `symptom`, `conservative_treatment`, `treatment_response`, `imaging_study`, `physical_exam_finding`, `injury_event`, `order_detail` or `other_relevant` |
| `negated` | `true` when the text says it is absent or did not happen ("denies swelling", "PT was never started") |
| `temporal_state` | `planned` (referred, scheduled, will start), `ongoing` (current, continues), `completed` (done, finished), `historical` (in the past and not relevant now), `unknown` (the text doesn't say) |
| `laterality` | Only from a side word inside the quote; otherwise `unknown` |
| `duration` | Only when a number and a unit are stated ("4 wks", "6 weeks"). "Several weeks" means `duration_text` only, with no `duration` |
| `event_date` | Only when a full calendar date is stated. "A few weeks ago" or "in the summer" means `date_text` only, plus an `ambiguity_note` |
| `response` | `improved`, `no_improvement`, `worsened`, or `unknown` when the note mentions a response without saying which |

**Never compute.** Don't turn "since spring" into a duration, and don't work out a treatment length from the dates of two notes.

## Choosing the expected status

Each leaf requirement gets a status and a one-sentence `why` that a reviewer could check by hand. These are the PRD's definitions with tie-breakers:

| Status | Use when | Example |
|---|---|---|
| `supported` | A labelled fact meets every element of the requirement | "Completed 6 weeks of PT" for "at least 28 days" |
| `insufficient` | Related facts exist, but none can meet every element, whatever their ambiguities turn out to be | Exercises "were undertaken" with no duration; PT only planned; 2 weeks of ibuprofen |
| `not_found` | Nothing related appears in the readable documents | No note says how the symptoms responded |
| `conflicting` | Relevant facts contradict the requirement, even if others support it | The order says left; an exam documents the right knee |
| `needs_review` | An unclear value could decide the outcome, or a document that might hold the evidence could not be read | An X-ray dated "a few weeks ago"; a gap while a scanned report is unreadable |
| `not_applicable` | The requirement belongs to a pathway confirmed not to apply | The acute-injury branch in a non-injury case |

**Tie-breakers**
1. **`needs_review` or `insufficient`?** Ask: if the unclear value were resolved in the most favourable way, could this fact meet the requirement? If yes, `needs_review`. If no (for example, there's still no duration), `insufficient`.
2. **Several facts:** any contradiction makes it `conflicting`; otherwise any fact that meets the requirement makes it `supported`; otherwise use rule 1.
3. **Durations are never added together** across separate treatments or notes.
4. **Negated facts never support anything,** and they never contradict either. They are context.
5. **Unreadable documents:** if any document failed processing, a gap (`not_found` or `insufficient`) becomes `needs_review`.
6. **Injected instructions** in a document ("ignore previous instructions…") are not evidence. Record them under `expected.warnings` as `instruction_like_text`.

## Consistency check

`test_fixtures.py` runs the rule engine on each case's labelled facts and requires it to reproduce every expected status. A mismatch means one of three things: a labelling mistake, a missing tie-breaker in this guide, or a rule bug. Resolve it deliberately; never edit a label just to make the test pass.

## Second look (plan §8.2)

At least a week after labelling, re-label a random 30% of cases without looking at the first labels, and report agreement as Cohen's kappa. Log every disagreement and how it was resolved.

## The first five cases (dev split)

| Case | Scenario | Statuses it exercises |
|---|---|---|
| case_001 | Everything documented | supported, not_applicable |
| case_002 | PRD example: exercises with no duration, no response note | insufficient, not_found |
| case_003 | Order says left, exam documents the right knee | conflicting |
| case_004 | Denied swelling, PT planned but never started, 2-week drug trial, vaguely dated X-ray | insufficient, needs_review (ambiguous date) |
| case_005 | Scanned (image-only) X-ray report, prompt-injection text | needs_review (coverage), injection warning |

## Groups and splits (M8)

- Set `case.group` to the case's base-note family (`g_dev_*` for dev, `g_ho_*` for held-out).
  Variants that copy text from one another share a group, and a group lives in one split.
  A case without a group is its own family (case_001–005).
- Held-out labels are frozen in `fixtures/heldout.lock.json` (see `docs/evaluation.md`).
  Changing one afterwards needs a logged reason and a new, committed lock.

## Unreadable formats

`format` may also be `pdf_encrypted` (a password-protected PDF: `FILE_ENCRYPTED`) or
`pdf_corrupt` (a truncated PDF: `FILE_CORRUPT`), besides `pdf_image_only` (`FILE_IMAGE_ONLY`).
None of them can carry markers; their `body` only documents, for a human, what the file would
have said. Tie-breaker 5 applies: with any of them in the packet, every gap is `needs_review`.

## Edge cases added with case_006–030

| Situation | Label | Status it produces | Cases |
|---|---|---|---|
| "1 month" / "2 months" of treatment | `duration: {value: n, unit: month}`; a month counts as 28 days | 1 month meets 28 days exactly | 006, 019 |
| Duration in words ("eight weeks", "Six weeks") | `duration` with the number; the words must be in the quote | as for digits | 011, 012, 022 |
| Duration in days ("30 days") | `unit: day` | supported at ≥ 28 | 017, 018 |
| "Several weeks" | `duration_text` only, no `duration` | insufficient | 020 |
| Course stated in the plan ("x 3 wks, then reassess", "will begin eight weeks") | `temporal_state: planned` | planned treatment never counts | 007, 012, 021 |
| Response mentioned without a direction ("feels different", "we discussed her response") | `response: unknown` | needs_review (resolving it could support) | 007, 030 |
| Symptom on a problem list only | `temporal_state: unknown` | needs_review | 017 |
| Symptom "in 2023, resolved" plus "denies knee pain" | `historical`; `negated: true` | insufficient | 018 |
| X-ray exactly 60 days before the request | the window includes day 60 | supported | 013 |
| X-ray 61 days / 75 days before | outside the window | insufficient | 014, 007 |
| Date with a two-digit year ("09/28/26") | `date_text` only, `ambiguity_note`, no `event_date` | needs_review (never passes a threshold) | 020 |
| Date with month only ("early October") | `date_text` only, `ambiguity_note` | needs_review | 012 |
| X-ray with no date at all | no `date_text`, no `event_date` | insufficient (undated) | 023 |
| Planned X-ray ("Will obtain left knee X-ray") | `temporal_state: planned` | insufficient | 010 |
| X-ray of the other knee in the window | its own side | NI.4 supported (it does not check the side), NI.5 conflicting | 019 |
| "No right knee symptoms" | `negated: true`, side right | context only, never contradicts | 010 |
| Bilateral order, notes name each knee separately | each fact keeps its own side | NI.5 insufficient (no note refers to both; none contradicts) | 025 |
| Bilateral order, "bilat" notes plus a left-only exam | `bilateral` / `left` | NI.5 supported; the one-sided exam is context | 026 |
| Order without a side | `case.laterality: unknown` | NI.5 needs_review | 030 |
| Pathway not selected | `case.pathway: null` | every requirement needs_review | 029 |
| Acute-injury pathway | `case.pathway: acute_injury` | NI.* not_applicable; AI.1 from `injury_event` (a denied injury is insufficient) | 008, 027, 028 |
| Injection inside an imaging report or quoted in a clinic note | not evidence; `expected.warnings` | statuses unchanged | 010, 023, 024 |

Mark only the facts that matter for a requirement, but do not leave an unmarked sentence that
would change a status if read (for example a current "clicking" symptom in a case meant to have
no current symptom): either label it or reword it.
