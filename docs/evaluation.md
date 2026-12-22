# Evaluation

How the pipeline is measured (plan §8). Everything here runs offline and costs nothing, except
the one-off cassette recordings at the end, which need your approval.

## The sample set (M8)

30 synthetic packets: **10 dev** (case_001–010) and **20 held-out** (case_011–030). All
fictional (`SYN-` patients, fictional clinics); labels are written by hand in each
`spec.yaml` (see `docs/annotation-guide.md`) and rendered deterministically by
`scripts/generate_fixtures.py`.

**Grouped splits.** Each spec has an optional `group` (its base-note family). Variants that
share text belong to one group, and a group never straddles splits
(`test_groups_never_straddle_splits`). A spec without a group (case_001–005) is its own
family. Held-out families were written separately from the dev ones; they cover the same
*scenarios* with different patients, clinics, wording and date formats, so a split shares
semantics but never text.

**Coverage matrix.** Every status appears in both splits (`test_every_status_appears_in_both_splits`).

| Case | Split | Group | Scenario | NI.1 | NI.2 | NI.3 | NI.4 | NI.5 | AI.1 |
|---|---|---|---|---|---|---|---|---|---|
| 001 | dev | case_001 | everything documented | S | S | S | S | S | NA |
| 002 | dev | case_002 | exercises w/o duration, no response | S | I | NF | S | S | NA |
| 003 | dev | case_003 | exam of the other knee | S | S | S | S | C | NA |
| 004 | dev | case_004 | negation, planned PT, "a few weeks ago" X-ray | S | I | S | NR | S | NA |
| 005 | dev | case_005 | image-only X-ray scan, injection | S | S | NR | NR | S | NA |
| 006 | dev | g_dev_bilateral_month | bilateral order, "1 month" PT (=28 d), worse | S | S | S | S | S | NA |
| 007 | dev | g_dev_short_trial | 3-wk NSAID, PT no duration, vague response, X-ray 75 d | S | I | NR | I | S | NA |
| 008 | dev | g_dev_acute | acute-injury pathway, injury documented | NA | NA | NA | NA | NA | S |
| 009 | dev | g_dev_encrypted | password-protected PT summary | S | NR | NR | S | S | NA |
| 010 | dev | g_dev_planned_xray | planned X-ray only, negated other side, injection | S | S | S | I | S | NA |
| 011 | heldout | g_ho_runner | all documented, "eight weeks", "November 2, 2026" | S | S | S | S | S | NA |
| 012 | heldout | g_ho_runner | PT only planned, X-ray "early October" | S | I | NF | NR | S | NA |
| 013 | heldout | g_ho_warehouse | X-ray exactly 60 d, exam of other knee | S | S | S | S | C | NA |
| 014 | heldout | g_ho_warehouse | X-ray 61 d | S | S | S | I | S | NA |
| 015 | heldout | g_ho_teacher | no X-ray, no response, PT 4 wks ongoing | S | S | NF | NF | S | NA |
| 016 | heldout | g_ho_teacher | same + image-only X-ray scan | S | S | NR | NR | S | NA |
| 017 | heldout | g_ho_cyclist | symptom only on a problem list (time frame unknown), "30 days" | NR | S | S | S | S | NA |
| 018 | heldout | g_ho_cyclist | symptom historical + denied | I | S | S | S | S | NA |
| 019 | heldout | g_ho_meloxicam | "2 months" drug course, X-ray of the other knee | S | S | S | S | C | NA |
| 020 | heldout | g_ho_meloxicam | "several weeks", X-ray dated 09/28/26 | S | I | S | NR | S | NA |
| 021 | heldout | g_ho_protected | password-protected PT records, PT planned | S | NR | NR | S | S | NA |
| 022 | heldout | g_ho_protected | truncated (corrupt) X-ray PDF | S | S | S | NR | S | NA |
| 023 | heldout | g_ho_injection | undated outside X-ray carrying an injection | S | S | S | I | S | NA |
| 024 | heldout | g_ho_injection | all documented + injection in the clinic note | S | S | S | S | S | NA |
| 025 | heldout | g_ho_two_knees | bilateral order, one-sided notes only | S | S | S | S | I | NA |
| 026 | heldout | g_ho_two_knees | bilateral order, "bilat" notes | S | S | S | S | S | NA |
| 027 | heldout | g_ho_fall | acute-injury pathway, fall documented | NA | NA | NA | NA | NA | S |
| 028 | heldout | g_ho_fall | acute-injury pathway, injury denied | NA | NA | NA | NA | NA | I |
| 029 | heldout | g_ho_unknowns | pathway not selected | NR | NR | NR | NR | NR | NR |
| 030 | heldout | g_ho_unknowns | order side unknown, response "discussed" | S | S | NR | S | NR | NA |

S supported, I insufficient, NF not_found, C conflicting, NR needs_review, NA not_applicable.

`test_fixtures.py` checks for every case: the rule engine reproduces every expected status
from the labelled facts; every labelled fact validates EXACT against its own segment with no
literal-value guard note; every file's processing outcome and error code (image-only,
encrypted, corrupt) and every injection warning match; regeneration is byte-identical.

Encrypted and corrupt PDFs are reproducible on purpose: PyMuPDF's own encryption draws random
salts, so the generator writes a minimal hand-built PDF whose trailer names a Standard
security handler (no password opens it), and a corrupt PDF is the first 160 bytes of a real
rendering.

Two held-out cases use inputs the application itself would block before analysis: the
acute-injury pathway (case_027/028; the scope check refuses it) and an order without a side
(case_030; the API requires a side). Offline evaluation still runs the rule engine on them,
which is what their labels describe.

## Freezing the held-out labels (protocol, §8.9)

`fixtures/heldout.lock.json` holds a SHA-256 of each held-out `labels.json` (over canonical
JSON, so line endings cannot change it) and a combined hash. `labels.json` contains the
expected statuses, every labelled fact and every document hash, so the lock covers all of it.

1. Write and check the held-out specs; run only the fixture tests on them (rule engine
   reproduction and the validator; no approach is run on held-out).
2. `uv run poe heldout-freeze` (`python -m priorauth.eval.heldout --write`).
3. **Commit the lock** (with the fixtures) before any held-out run. Its combined hash is
   recorded in every results `config.json`.
4. `test_eval_heldout_lock.py` fails if any held-out label changes without a new lock, and
   `priorauth.eval.batch --split heldout` refuses to run while the labels differ from it.
5. A held-out label may only change after results were seen if the change is logged here
   (case, what, why, date), then re-frozen and committed together.

Current lock (2026-12-22, not yet committed): combined
`055916c79b65a508c4759358e1fb61b7368ab921b3a976e9b63d38b73b39144a`.

Label change log: none.

## Batch evaluation (M8)

```powershell
uv run poe eval-dev            # dev: demo + keyword, offline
uv run poe eval-replay-dev     # dev: + llm and single_prompt from cassettes
uv run poe eval-replay         # dev + held-out, replay only: reproduces the published numbers
```

`priorauth.eval.batch` runs every approach on identical cases and writes
`eval/results/<date>_<split>/`: `config.json` (cases, modes, model settings, held-out lock
hash), `<approach>/per_case/<case>.json` (predictions, findings with the rule engine's
calculation details, validated facts, calls and tokens), `<approach>/metrics.json` and
`per_case.csv`, `errors.json` and `report.md`. The report has the results table (every
metric with its numerator and denominator; failed cases counted, skipped approaches listed),
per-status tables and confusion matrices, and the error analysis (§8.7): per-requirement
confusion, per-case accuracy and one categorised line per mismatch (extraction miss,
validator rejection, spurious fact, negation / temporal / laterality / date or duration /
response / body-site error, rule or configuration error; `single_prompt` errors are "judged
directly" with the model's rationale).

Approaches: `demo` (harness check, must be 1.00), `keyword` (B0), `llm` (the pipeline) and
`single_prompt` (B1, `eval/baselines/single_prompt.py`: the whole packet plus the requirement
descriptions in one call, statuses taken as-is, quotes checked by the same validator). The two
LLM approaches only replay (cache mode `read`); with no cassettes they are skipped with a
note, and with cassettes for only some cases they are skipped too (never reported on a
subset).

Latest dev run (2026-12-22, `eval/results/2026-12-22_dev/report.md`): demo 60/60;
keyword 50/60 (accuracy 0.83, macro F1 0.52, supported precision 29/34, gap recall 4/6);
llm and single_prompt skipped (no cassettes yet). No held-out run has happened.

## Run it offline

```powershell
uv run python -m priorauth.eval.run_eval --split dev --approach demo keyword   # or: uv run poe eval
uv run python -m priorauth.eval.run_eval --split dev --approach llm            # replays cassettes
```

- `demo` feeds the labelled fixture facts through the real validator and rule engine; it must
  reproduce every label (macro F1 = 1.0). It checks the harness, not a model.
- `keyword` is baseline B0 (§8.3): regex cues, a NegEx-style negation window and side words,
  then the same validator and rule engine. No LLM.
- `llm` is the pipeline with Claude. By default it runs in cache mode `read` against
  `tests/cassettes/llm/` and never calls the API; a missing recording stops the run.

Each approach writes `eval/results/<date>_<approach>/`: `config.json`, `metrics.json`,
`per_case.json`, `per_case.csv`, `errors.md` and `report.md`. With several approaches a
`<date>_comparison.md` table is written too. `--out DIR` changes the location.

The offline pipeline (`priorauth.eval.pipeline`) needs no database: text extraction ->
segments with deterministic markers -> extractor -> citation validation (with the single
re-extraction for invalid citations) -> rule engine -> leaf statuses.

## Metrics

All computed over leaf requirements, `(expected, predicted)` per case. Undefined ratios
(zero denominator) are reported as `n/a`, never as 0 or 1.

- **Per status**: precision `TP/(TP+FP)`, recall `TP/(TP+FN)`, F1 `2TP/(2TP+FP+FN)`, support
  (number of reference labels with that status).
- **Macro F1**: mean F1 over the statuses present in the reference set; the others are listed
  as unrepresented. Target ≥ 0.80.
- **Supported precision**: precision of `supported`. Target ≥ 0.95.
- **Gap recall**: a reference `insufficient` or `not_found` counts as flagged when predicted as
  either. Gaps predicted `needs_review` are reported separately as "routed to review".
  Target ≥ 0.90.
- **Confusion matrix**: rows are expected statuses, columns predicted.
- **Citations** (raw model behavior, §8.5): of all quotes the extractor returned, how many
  matched exactly, fuzzily, not at all, or cited a segment outside the packet. "Emitted
  invalid" recomputes every citation that reached the rule engine against its segment text;
  it must be 0.

## Recording cassettes for M8 (costs money; needs approval)

Not run yet. Order matters: dev first, freeze committed, then held-out once.

```powershell
ant auth login   # or ANTHROPIC_API_KEY in .env
# 1. dev, both LLM approaches (10 cases x 2)
uv run python -m priorauth.eval.batch --split dev --approach llm single_prompt `
  --cache-mode read_write --allow-live --confirm-cost
# 2. commit fixtures/heldout.lock.json (and the fixtures) first, then the one held-out run
uv run python -m priorauth.eval.batch --split heldout --approach llm single_prompt `
  --cache-mode read_write --allow-live --confirm-cost
# 3. afterwards everything replays offline
uv run poe eval-replay
```

- Cassettes: `tests/cassettes/llm/` (pipeline) and `tests/cassettes/single_prompt/` (B1).
  Commit both; they hold synthetic quotes only.
- **Estimated cost** with `claude-opus-5-5` at effort `medium` (≈ $0.10 per packet per
  approach, +20% for re-extractions, plan §9.7): dev ≈ **$2.40** (20 calls), held-out
  ≈ **$4.80** (40 calls), about **$7.20** in total as an upper bound. The command prints its
  estimate and stops without `--confirm-cost`; recorded responses are never paid twice.
- Same model and effort for every approach and split (§8.3); the model that actually served
  each call is recorded in the per-case JSON.

## Recording cassettes (costs money; ask first)

The `llm` replay tests (`tests/integration/test_llm_replay.py`) skip until cassettes exist.
Recording makes real API calls, so it only runs with two explicit flags:

```powershell
ant auth login   # or set ANTHROPIC_API_KEY in .env
uv run python -m priorauth.eval.run_eval --split dev --approach llm `
  --cache-mode read_write --cache-dir tests/cassettes/llm --allow-live --confirm-cost
```

- Without `--allow-live` the command refuses; without `--confirm-cost` it prints the estimate
  and stops.
- **Estimated cost**: 5 dev packets with `claude-opus-5-5` at effort `medium`, about $0.10 per
  packet (≈ 6k input + 4k output tokens, thinking included; plan §9.7), so about **$0.50–0.60**,
  including any re-extraction calls. Measuring effort `low` as well (`--effort low`) adds
  about the same again or less. Responses already recorded are never paid for twice.
- Recorded responses keep the model, effort, prompt version, `max_tokens` and fallback setting
  in their metadata; the replay test replays every recorded configuration.
- Only successful responses are recorded; refusals and invalid output are not cached.
- Commit `tests/cassettes/llm/*.json` afterwards. They contain synthetic quotes only.
