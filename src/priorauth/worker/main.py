"""The worker: claims jobs from Postgres and drives the graph (plan §3.3, §5.8-§5.10).

The worker is the only component that runs the graph or calls an extractor. A job is claimed
with `FOR UPDATE SKIP LOCKED` and a lease; if the worker dies, the lease expires and another
worker re-claims the job and continues the same thread from its checkpoint.

Verified in the M4 spike (LangGraph 1.3.4, checkpoint-postgres 3.3.0):
- `search_path=langgraph` puts the checkpoint tables in that schema;
- `.setup()` is safe to repeat in sequence, but not concurrently, hence the advisory lock;
- resuming a finished thread is a silent no-op, and resuming an unknown thread silently
  starts a new run. So nothing is resumed unless the run is `awaiting_review` and its
  checkpoint is paused at `await_review`;
- `invoke(None)` after a crash re-runs only the failed node.
"""

import argparse
import os
import socket
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from psycopg.rows import DictRow, dict_row
from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings, get_settings
from priorauth.db.models import AnalysisRun
from priorauth.domain.enums import JobAction, RunErrorCode, RunStatus
from priorauth.graph.builder import GraphDeps, build_graph, initial_state
from priorauth.llm import factory
from priorauth.llm.anthropic import is_transient_provider_error
from priorauth.llm.base import ExtractionError, FactExtractor
from priorauth.llm.factory import LLMConfigurationError
from priorauth.logging import configure_logging, get_logger
from priorauth.services import jobs, policies, runs

log = get_logger(__name__)

_SETUP_LOCK = 7_301_202_604  # advisory lock key for checkpointer setup


def make_extractor(settings: Settings) -> FactExtractor:
    """Demo or LLM extractor per settings; a configuration problem stops the worker at once."""
    try:
        return factory.make_extractor(settings)
    except LLMConfigurationError as exc:
        raise SystemExit(str(exc)) from None


@contextmanager
def checkpointer(url: str) -> Iterator[PostgresSaver]:
    """A synchronous PostgresSaver with the connection settings the docs require."""
    conn: psycopg.Connection[DictRow] = psycopg.connect(
        url, autocommit=True, prepare_threshold=0, row_factory=dict_row
    )
    try:
        saver = PostgresSaver(conn)
        conn.execute("SELECT pg_advisory_lock(%s)", (_SETUP_LOCK,))
        try:
            saver.setup()
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_SETUP_LOCK,))
        yield saver
    finally:
        conn.close()


class Worker:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        settings: Settings,
        saver: PostgresSaver,
        extractor: FactExtractor,
        *,
        owner: str | None = None,
        lease_seconds: int = 600,
    ) -> None:
        self.sf = session_factory
        self.settings = settings
        self.owner = owner or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self.lease_seconds = lease_seconds
        self.graph = build_graph(GraphDeps(session_factory, settings, extractor), saver)

    def run_once(self) -> bool:
        """Claim and process one job. Returns False when the queue is empty."""
        job = jobs.claim_next_job(self.sf, self.owner, lease_seconds=self.lease_seconds)
        if job is None:
            return False
        log.info(
            "worker.job_claimed",
            job_id=str(job.id),
            run_id=str(job.run_id),
            action=job.action.value,
            attempt=job.attempts,
        )
        if job.attempts > job.max_attempts:
            runs.mark_failed(
                self.sf,
                job.run_id,
                RunErrorCode.RECOVERY_EXHAUSTED,
                "The job was retried too many times after worker failures.",
            )
            jobs.fail_job(self.sf, job, RunErrorCode.RECOVERY_EXHAUSTED.value)
            return True
        try:
            self._process(job)
        except ExtractionError as exc:
            runs.mark_failed(self.sf, job.run_id, exc.code, exc.message)
            jobs.fail_job(self.sf, job, exc.code.value)
            log.warning("worker.run_failed", run_id=str(job.run_id), code=exc.code.value)
        except Exception as exc:  # every failure must land on the run
            if is_transient_provider_error(exc):
                # The checkpoint is kept, so a later recover job can continue the thread.
                runs.mark_failed(
                    self.sf,
                    job.run_id,
                    RunErrorCode.PROVIDER_UNAVAILABLE,
                    "The LLM provider stayed unavailable after bounded retries; "
                    "recover the run to retry.",
                )
                jobs.fail_job(self.sf, job, RunErrorCode.PROVIDER_UNAVAILABLE.value)
                log.warning(
                    "worker.run_failed", run_id=str(job.run_id), code="PROVIDER_UNAVAILABLE"
                )
                return True
            runs.mark_failed(
                self.sf,
                job.run_id,
                RunErrorCode.INTERNAL,
                f"Unexpected {type(exc).__name__} in the pipeline.",
            )
            jobs.fail_job(self.sf, job, f"INTERNAL:{type(exc).__name__}")
            log.error("worker.run_failed", run_id=str(job.run_id), error_type=type(exc).__name__)
        else:
            jobs.complete_job(self.sf, job)
        return True

    def run_until_idle(self, max_jobs: int = 1000) -> int:
        done = 0
        while done < max_jobs and self.run_once():
            done += 1
        return done

    def _config(self, run_id: uuid.UUID) -> RunnableConfig:
        return {"configurable": {"thread_id": str(run_id)}}

    def _process(self, job: jobs.ClaimedJob) -> None:
        with self.sf() as session:
            run = session.get(AnalysisRun, job.run_id)
            if run is None:
                raise ExtractionError(RunErrorCode.INTERNAL, "Run not found for job.")
            status = run.status
        config = self._config(job.run_id)
        snapshot = self.graph.get_state(config)
        has_checkpoint = snapshot.created_at is not None

        if job.action is JobAction.START:
            if status is RunStatus.AWAITING_REVIEW and snapshot.next not in ((), ("await_review",)):
                # Crashed between persist_findings' commit and its checkpoint: run the rest of
                # the step again (idempotent) so the thread reaches the review pause.
                self._check_compatible(job.run_id, snapshot.values)
                self.graph.invoke(None, config, durability="sync", version="v2")
                return
            if status not in (RunStatus.QUEUED, RunStatus.RUNNING):
                return  # already paused or finished: nothing to do (idempotent re-delivery)
            if has_checkpoint:
                self._check_compatible(job.run_id, snapshot.values)
                self.graph.invoke(None, config, durability="sync", version="v2")
            else:
                self.graph.invoke(
                    initial_state(job.run_id, self.sf), config, durability="sync", version="v2"
                )
            return

        if job.action is JobAction.RESUME:
            self._resume(job, status, snapshot.next)
            return

        if not has_checkpoint:  # RECOVER
            raise ExtractionError(RunErrorCode.CHECKPOINT_INCOMPATIBLE, "No checkpoint to recover.")
        self._check_compatible(job.run_id, snapshot.values)
        self.graph.invoke(None, config, durability="sync", version="v2")

    def _resume(self, job: jobs.ClaimedJob, status: RunStatus, next_nodes: tuple[str, ...]) -> None:
        """Resume a paused run, or continue a resume that a crashed worker left half done.

        Never resumes a thread that is not paused at `await_review` (see the module docstring):
        - paused at the interrupt: `Command(resume=payload)`;
        - the resume was consumed but `finalize_report`/`terminate_run` did not finish (the
          lease expired and this is a re-claim): `invoke(None)` re-runs only that node;
        - already completed or cancelled: nothing to do (idempotent re-delivery).
        """
        config = self._config(job.run_id)
        if status in (RunStatus.COMPLETED, RunStatus.CANCELLED) and not next_nodes:
            return
        if status is RunStatus.AWAITING_REVIEW and next_nodes == ("await_review",):
            self._check_compatible(job.run_id, self.graph.get_state(config).values)
            self.graph.invoke(Command(resume=job.payload), config, durability="sync", version="v2")
            return
        if status is RunStatus.AWAITING_REVIEW and next_nodes in (
            ("finalize_report",),
            ("terminate_run",),
        ):
            self._check_compatible(job.run_id, self.graph.get_state(config).values)
            self.graph.invoke(None, config, durability="sync", version="v2")
            return
        raise ExtractionError(RunErrorCode.RESUME_INCOMPATIBLE, "The run is not paused for review.")

    def _check_compatible(self, run_id: uuid.UUID, values: dict[str, Any]) -> None:
        """A checkpoint may only continue under the pipeline and policy it started with."""
        with self.sf() as session:
            run = runs.get_run(session, run_id)
            policy_hash = policies.get_version(session, run.policy_version_id).config_hash
        if (
            values.get("pipeline_version") != runs.PIPELINE_VERSION
            or values.get("policy_config_hash") != policy_hash
        ):
            raise ExtractionError(
                RunErrorCode.CHECKPOINT_INCOMPATIBLE,
                "The checkpoint was written by a different pipeline or policy version.",
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="priorauth.worker")
    parser.add_argument("--once", action="store_true", help="process queued jobs, then exit")
    parser.add_argument("--poll", type=float, default=2.0, help="seconds between empty polls")
    args = parser.parse_args(argv)

    from priorauth.db.session import get_sessionmaker

    settings = get_settings()
    configure_logging(
        settings.log_level,
        json_output=settings.app_env != "local",
        log_document_text=settings.log_document_text,
    )
    with checkpointer(settings.checkpoint_db_url.get_secret_value()) as saver:
        worker = Worker(get_sessionmaker(), settings, saver, make_extractor(settings))
        log.info("worker.started", owner=worker.owner, mode=settings.execution_mode)
        if args.once:
            log.info("worker.idle", processed=worker.run_until_idle())
            return 0
        try:
            while True:
                if not worker.run_once():
                    time.sleep(args.poll)
        except KeyboardInterrupt:
            log.info("worker.stopped")
    return 0
