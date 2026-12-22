# 0005. Demo mode with fixture facts for the bundled cases

- **Status:** Accepted (2026-12-17, plan decision D5)

## Context

The app must run end to end with no API key: for reviewers cloning the repo, for CI, and for development before credentials exist. A keyword extractor could handle any upload but would produce weak, misleading results presented as "the product".

## Decision

`EXECUTION_MODE=demo` (the default) uses `DemoExtractor`, which returns the hand-labelled facts for the five bundled synthetic packets (`fixtures/cases/`). Any other upload fails the run with `DEMO_UNSUPPORTED`. Demo facts still pass through the same evidence validator and rule engine as LLM facts. The keyword approach survives only as an evaluation baseline.

## Consequences

- An honest, deterministic demo: every sample case reproduces its labelled findings.
- CI and tests never need secrets or network access.
- Demo mode cannot analyse new documents; that requires `EXECUTION_MODE=llm` (see ADR 0012).
