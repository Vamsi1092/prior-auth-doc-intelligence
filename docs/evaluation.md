# Evaluation

How the pipeline is measured (plan §8). Everything here runs offline and costs nothing, except
the one-off cassette recording at the end, which needs your approval.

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
