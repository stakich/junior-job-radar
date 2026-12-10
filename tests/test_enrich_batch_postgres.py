import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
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
        }

    assert batch.enrich_pending(limit=1) == 0
