# Prior Authorization Documentation Intelligence

![CI](https://github.com/Vamsi1092/prior-auth-doc-intelligence/actions/workflows/ci.yml/badge.svg)

> **Status:** early development (milestone M0, Foundation). **Synthetic data only:** this project never handles real patient information.

This project checks a synthetic knee-MRI prior-authorization packet against a versioned policy that a human has confirmed. Every finding cites exact evidence. Each run pauses for human review, and the result is a reproducible report.

- **The LLM only reads.** It extracts facts and quotes the source verbatim.
- **Python judges.** It verifies every citation and applies the policy rules deterministically.
- **A human decides.** Review actions are append-only, and history is never overwritten.

## Quick start (Windows / PowerShell)

Prerequisites: [uv](https://docs.astral.sh/uv/) and Docker Desktop.

```powershell
uv python install 3.13
uv sync --all-groups
Copy-Item .env.example .env
docker compose up -d db          # PostgreSQL 18 on 127.0.0.1:5433
uv run alembic upgrade head
uv run poe api                   # http://127.0.0.1:8000/health and /docs
```

## Development

```powershell
uv run poe check                 # ruff, format check, mypy, pytest (needs the db)
uv run poe test-fast             # unit tests only
uv run pre-commit install        # once per clone
```

## Documentation

- [Product requirements](docs/PRD.md)
- [Technical plan](docs/TECHNICAL_PLAN.md)

## License

[AGPL-3.0-only](LICENSE). PyMuPDF is AGPL-licensed, and this project uses the same license (decision D3).
