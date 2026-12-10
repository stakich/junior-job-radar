import argparse

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import engine
from app.enrichment import InvalidEvidenceError, analyze_seniority, save_analysis
from app.jobs import MODEL_NAME, PROMPT_VERSION
from app.models import Job, JobAnalysis, JobAnalysisFailure


MAX_FAILURES = 3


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

    failure_count = (
        select(JobAnalysisFailure.failure_count)
        .where(
            JobAnalysisFailure.job_id == Job.id,
            JobAnalysisFailure.content_hash == Job.content_hash,
            JobAnalysisFailure.model_version == MODEL_NAME,
            JobAnalysisFailure.prompt_version == PROMPT_VERSION,
        )
        .scalar_subquery()
    )

    return current_analysis, func.coalesce(failure_count, 0)


def enrich_pending(limit: int) -> int:
    current_analysis, failure_count = analysis_state_expressions()
    statement = (
        select(Job.id, Job.content_hash, Job.title, Job.description_text)
        .where(Job.is_active.is_(True), ~current_analysis, failure_count < MAX_FAILURES)
        .order_by(Job.id)
        .limit(limit)
    )

    with Session(engine) as session:
        jobs = session.execute(statement).all()

    saved = 0
    failed = 0

    for job_id, content_hash, title, description in jobs:
        try:
            analysis = analyze_seniority(title, description)
        except (ValidationError, InvalidEvidenceError) as error:
            attempts = record_failure(job_id, content_hash)
            failed += 1
            print(f"Job {job_id}: invalid analysis ({attempts}/{MAX_FAILURES}): {error}")
            continue

        save_analysis(job_id, content_hash, analysis)
        saved += 1
        print(f"Job {job_id}: {analysis.seniority}")

    print(f"Selected {len(jobs)}, saved {saved}, failed {failed}")
    return saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()

    if not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100.")

    enrich_pending(args.limit)
