# LLM cassettes

Recorded provider responses that tests replay in cache mode `read` (plan §5.5). Tests never
call the API: a missing cassette fails or skips the test.

- `llm/<sha256>.json`: one response per call key (provider, model, effort, prompt version,
  schema version and the canonical request). Each file holds the raw response JSON, its token
  usage, a timestamp and the settings it was recorded with; never the request text.
- Synthetic data only: the requests were built from the fictional packets in
  `fixtures/cases/`.
- Recording costs money and needs approval. The command is in `docs/evaluation.md`.
