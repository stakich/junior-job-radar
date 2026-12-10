import os
from uuid import uuid4

import pytest
from httpx import ReadTimeout
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.orm import Session

import app.enrich_batch as batch
import app.enrichment as enrichment
from app.db import Base
from app.jobs import make_content_hash
from app.models import Job, JobAnalysis, JobAnalysisFailure
from app.status import get_status


@pytest.fixture
def batch_database(monkeypatch):
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to run the PostgreSQL integration test")

    engine = create_engine(database_url)
    schema = f"test_batch_{uuid4().hex}"

    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
                connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
                Base.metadata.create_all(connection)

                monkeypatch.setattr(batch, "engine", connection)
                monkeypatch.setattr(enrichment, "engine", connection)
                yield connection
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


def test_batch_skips_exhausted_job_and_retries_changed_content(
    batch_database, monkeypatch
):
    original_text = "Provide customer support."
    updated_text = "This is a hybrid internship."
    original_hash = make_content_hash("Support Engineer", "Sofia", original_text)

    with Session(batch_database) as session:
        session.add_all([
            Job(
                id=15,
                source_key="test",
                source_job_key="15",
                url="https://example.com/jobs/15",
                title="Support Engineer",
                company="Example",
                location_raw="Sofia",
                description_text=original_text,
                content_hash=original_hash,
            ),
            Job(
                id=16,
                source_key="test",
                source_job_key="16",
                url="https://example.com/jobs/16",
                title="Python Intern",
                company="Example",
                location_raw="Sofia",
                description_text=updated_text,
                content_hash=make_content_hash("Python Intern", "Sofia", updated_text),
            ),
        ])
        session.commit()

    def fake_analyze(title, description):
        if description == original_text:
            raise enrichment.InvalidEvidenceError("Invalid quote")

        return enrichment.SeniorityAnalysis(
            seniority="intern",
            evidence="internship",
            work_mode="hybrid",
            work_mode_evidence="hybrid",
        )

    monkeypatch.setattr(batch, "analyze_seniority", fake_analyze)

    for expected_count in range(1, batch.MAX_FAILURES + 1):
        assert batch.enrich_pending(limit=1) == 0

        with Session(batch_database) as session:
            count = session.scalars(
                select(JobAnalysisFailure.failure_count).where(
                    JobAnalysisFailure.job_id == 15,
                    JobAnalysisFailure.content_hash == original_hash,
                )
            ).one()
            assert count == expected_count
            assert get_status(session)["analysis"] == {
                "analyzed": 0,
                "pending": 2 if expected_count < batch.MAX_FAILURES else 1,
                "retry_pending": int(expected_count < batch.MAX_FAILURES),
                "exhausted": int(expected_count == batch.MAX_FAILURES),
                "deferred": 0,
            }

    assert batch.enrich_pending(limit=1) == 1

    with Session(batch_database) as session:
        assert session.scalars(select(JobAnalysis.job_id)).all() == [16]

        job = session.get(Job, 15)
        job.description_text = updated_text
        job.content_hash = make_content_hash(job.title, job.location_raw, updated_text)
        updated_hash = job.content_hash
        session.commit()

    assert batch.enrich_pending(limit=1) == 1

    with Session(batch_database) as session:
        saved_hash = session.scalars(
            select(JobAnalysis.content_hash).where(JobAnalysis.job_id == 15)
        ).one()
        assert saved_hash == updated_hash
        assert get_status(session)["analysis"] == {
            "analyzed": 2,
            "pending": 0,
            "retry_pending": 0,
            "exhausted": 0,
            "deferred": 0,
        }

    assert batch.enrich_pending(limit=1) == 0


def add_jobs(connection, *job_ids):
    with Session(connection) as session:
        for job_id in job_ids:
            description = f"Junior role {job_id}."
            session.add(Job(
                id=job_id,
                source_key="test",
                source_job_key=str(job_id),
                url=f"https://example.com/jobs/{job_id}",
                title="Junior Developer",
                company="Example",
                location_raw="Sofia",
                description_text=description,
                content_hash=make_content_hash("Junior Developer", "Sofia", description),
            ))
        session.commit()


def fake_ollama(monkeypatch, timeouts):
    """Time out for job descriptions in `timeouts`, answer every other one."""
    def analyze(title, description):
        if description in timeouts:
            raise ReadTimeout("Ollama is slow")
        return enrichment.SeniorityAnalysis(
            seniority="junior", evidence="Junior", work_mode="unknown", work_mode_evidence=None
        )
    monkeypatch.setattr(batch, "analyze_seniority", analyze)


def failure_row(connection, job_id):
    with Session(connection) as session:
        return session.execute(
            select(JobAnalysisFailure.failure_count, JobAnalysisFailure.retry_after)
            .join(Job, (Job.id == JobAnalysisFailure.job_id) & (Job.content_hash == JobAnalysisFailure.content_hash))
            .where(JobAnalysisFailure.job_id == job_id)
        ).one()


def test_timed_out_job_is_deferred_without_blocking_the_next_job(batch_database, monkeypatch):
    add_jobs(batch_database, 15, 16)
    with Session(batch_database) as session:
        job = session.get(Job, 15)
        session.add(JobAnalysisFailure(
            job_id=15,
            content_hash=job.content_hash,
            model_version=batch.MODEL_NAME,
            prompt_version=batch.PROMPT_VERSION,
            failure_count=2,
        ))
        session.commit()

    fake_ollama(monkeypatch, {"Junior role 15."})

    # Refresh 1: job 15 times out and is deferred; earlier failures are kept.
    assert batch.enrich_pending(limit=1) == 0
    assert failure_row(batch_database, 15).failure_count == 2
    assert failure_row(batch_database, 15).retry_after is not None

    # Refresh 2: job 15 is skipped before LIMIT, so job 16 moves forward.
    assert batch.enrich_pending(limit=1) == 1
    with Session(batch_database) as session:
        assert session.scalars(select(JobAnalysis.job_id)).all() == [16]
        assert get_status(session)["analysis"] == {
            "analyzed": 1, "pending": 1, "retry_pending": 1, "exhausted": 0, "deferred": 1,
        }
    assert batch.enrich_pending(limit=1) == 0

    # Let the delay expire without sleeping; Ollama now answers.
    batch_database.execute(
        update(JobAnalysisFailure).values(retry_after=text("now() - interval '1 second'"))
    )
    fake_ollama(monkeypatch, set())
    assert batch.enrich_pending(limit=1) == 1
    with Session(batch_database) as session:
        assert sorted(session.scalars(select(JobAnalysis.job_id))) == [15, 16]
        assert get_status(session)["analysis"]["deferred"] == 0
    assert failure_row(batch_database, 15).failure_count == 2


def test_changed_content_is_retried_before_the_old_retry_after(batch_database, monkeypatch):
    add_jobs(batch_database, 15)
    fake_ollama(monkeypatch, {"Junior role 15."})

    assert batch.enrich_pending(limit=1) == 0
    assert failure_row(batch_database, 15).failure_count == 0
    assert batch.enrich_pending(limit=1) == 0  # Still deferred.

    with Session(batch_database) as session:
        job = session.get(Job, 15)
        job.description_text = "Junior role 15, updated."
        job.content_hash = make_content_hash(job.title, job.location_raw, job.description_text)
        session.commit()

    assert batch.enrich_pending(limit=1) == 1


def test_two_timeouts_in_a_row_abort_and_keep_earlier_analysis(batch_database, monkeypatch):
    add_jobs(batch_database, 15, 16, 17, 18)
    fake_ollama(monkeypatch, {"Junior role 16.", "Junior role 17."})

    with pytest.raises(ReadTimeout):
        batch.enrich_pending(limit=4)

    with Session(batch_database) as session:
        assert session.scalars(select(JobAnalysis.job_id)).all() == [15]
        assert get_status(session)["analysis"]["deferred"] == 2
    for job_id in (16, 17):
        assert failure_row(batch_database, job_id).failure_count == 0


def test_jobs_that_keep_timing_out_do_not_block_later_jobs(batch_database, monkeypatch):
    add_jobs(batch_database, 3, 4, 5, 6)
    fake_ollama(monkeypatch, {"Junior role 3.", "Junior role 4."})

    # Run 1: jobs 3 and 4 time out in a row, so the batch stops.
    with pytest.raises(ReadTimeout):
        batch.enrich_pending(limit=2)

    # The 15-minute delay expires, but jobs 3 and 4 still time out.
    batch_database.execute(
        update(JobAnalysisFailure).values(retry_after=text("now() - interval '1 second'"))
    )

    # Run 2: jobs that never timed out go first, so 5 and 6 are analyzed.
    assert batch.enrich_pending(limit=2) == 2
    with Session(batch_database) as session:
        assert sorted(session.scalars(select(JobAnalysis.job_id))) == [5, 6]
