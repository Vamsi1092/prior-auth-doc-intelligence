-- Runs once, when the data volume is first initialised, connected to POSTGRES_DB (priorauth)
-- as POSTGRES_USER. To re-run: `docker compose down -v` (this deletes all local data).

-- LangGraph checkpoints live in their own schema, apart from application tables (plan §4.8).
CREATE SCHEMA IF NOT EXISTS langgraph;

-- Separate database for integration tests, with the same layout.
CREATE DATABASE priorauth_test;

\connect priorauth_test
CREATE SCHEMA IF NOT EXISTS langgraph;
