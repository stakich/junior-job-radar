import argparse
from datetime import timedelta

from httpx import ReadTimeout
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import engine
from app.enrichment import InvalidEvidenceError, analyze_seniority, save_analysis
from app.jobs import MODEL_NAME, PROMPT_VERSION
from app.models import Job, JobAnalysis, JobAnalysisFailure


MAX_FAILURES = 3
TIMEOUT_DELAY = timedelta(minutes=15)
MAX_CONSECUTIVE_TIMEOUTS = 2


def record_failure(job_id: int, content_hash: str) -> int:
    statement = insert(JobAnalysisFailure).values(
        job_id=job_id,
        content_hash=content_hash,
        model_version=MODEL_NAME,
        prompt_version=PROMPT_VERSION,
        failure_count=1,
    )

    statement = statement.on_conflict_do_update(
        index_elements=[
            JobAnalysisFailure.job_id,
            JobAnalysisFailure.content_hash,
            JobAnalysisFailure.model_version,
            JobAnalysisFailure.prompt_version,
        ],
        set_={"failure_count": JobAnalysisFailure.failure_count + 1},
    ).returning(JobAnalysisFailure.failure_count)

    with Session(engine) as session, session.begin():
        return session.execute(statement).scalar_one()


def record_timeout(job_id: int, content_hash: str) -> None:
    retry_after = func.now() + TIMEOUT_DELAY
    statement = insert(JobAnalysisFailure).values(
        job_id=job_id,
        content_hash=content_hash,
        model_version=MODEL_NAME,
        prompt_version=PROMPT_VERSION,
        failure_count=0,
        retry_after=retry_after,
    )

    statement = statement.on_conflict_do_update(
        index_elements=[
            JobAnalysisFailure.job_id,
            JobAnalysisFailure.content_hash,
            JobAnalysisFailure.model_version,
            JobAnalysisFailure.prompt_version,
        ],
        set_={"retry_after": retry_after},
    )

    with Session(engine) as session, session.begin():
        session.execute(statement)


def analysis_state_expressions():
    current_analysis = (
        select(JobAnalysis.id)
        .where(
            JobAnalysis.job_id == Job.id,
            JobAnalysis.content_hash == Job.content_hash,
            JobAnalysis.model_version == MODEL_NAME,
            JobAnalysis.prompt_version == PROMPT_VERSION,
        )
        .exists()
    )

    same_failure_identity = (
        JobAnalysisFailure.job_id == Job.id,
        JobAnalysisFailure.content_hash == Job.content_hash,
        JobAnalysisFailure.model_version == MODEL_NAME,
        JobAnalysisFailure.prompt_version == PROMPT_VERSION,
    )
    failure_count = (
        select(JobAnalysisFailure.failure_count)
        .where(*same_failure_identity)
        .scalar_subquery()
    )
    deferred = (
        select(JobAnalysisFailure.job_id)
        .where(*same_failure_identity, JobAnalysisFailure.retry_after > func.now())
        .exists()
    )

    return current_analysis, func.coalesce(failure_count, 0), deferred


def enrich_pending(limit: int) -> int:
    current_analysis, failure_count, deferred = analysis_state_expressions()
    last_timeout = (
        select(JobAnalysisFailure.retry_after)
        .where(
            JobAnalysisFailure.job_id == Job.id,
            JobAnalysisFailure.content_hash == Job.content_hash,
            JobAnalysisFailure.model_version == MODEL_NAME,
            JobAnalysisFailure.prompt_version == PROMPT_VERSION,
        )
        .scalar_subquery()
    )
    statement = (
        select(Job.id, Job.content_hash, Job.title, Job.description_text)
        .where(
            Job.is_active.is_(True),
            ~current_analysis,
            failure_count < MAX_FAILURES,
            ~deferred,
        )
        # Jobs that timed out go last, so two slow jobs cannot stop every batch.
        .order_by(last_timeout.asc().nulls_first(), Job.id)
        .limit(limit)
    )

    with Session(engine) as session:
        jobs = session.execute(statement).all()

    saved = 0
    failed = 0
    deferred_jobs = 0
    consecutive_timeouts = 0

    for job_id, content_hash, title, description in jobs:
        try:
            analysis = analyze_seniority(title, description)
        except ReadTimeout:
            record_timeout(job_id, content_hash)
            deferred_jobs += 1
            consecutive_timeouts += 1
            print(f"Job {job_id}: Ollama timed out, deferred for {TIMEOUT_DELAY}")
            # Two timeouts in a row point to Ollama itself, not to one job.
            if consecutive_timeouts >= MAX_CONSECUTIVE_TIMEOUTS:
                raise
            continue
        except (ValidationError, InvalidEvidenceError) as error:
            consecutive_timeouts = 0  # An invalid reply is still a reply from Ollama.
            attempts = record_failure(job_id, content_hash)
            failed += 1
            print(
                f"Job {job_id}: analysis failed ({attempts}/{MAX_FAILURES}): "
                f"{type(error).__name__}: {error}"
            )
            continue

        consecutive_timeouts = 0
        save_analysis(job_id, content_hash, analysis)
        saved += 1
        print(f"Job {job_id}: {analysis.seniority}")

    print(f"Selected {len(jobs)}, saved {saved}, failed {failed}, deferred {deferred_jobs}")
    return saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()

    if not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100.")

    enrich_pending(args.limit)
