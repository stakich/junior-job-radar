import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

import app.sync_greenhouse as sync
from app.import_jobs import CrawledJob, save_job
from app.models import Job


def make_job(board: str, job_id: int) -> CrawledJob:
    return CrawledJob(
        source_key="greenhouse",
        source_job_key=f"{board}:{job_id}",
        url=f"https://example.com/{board}/jobs/{job_id}",
        title="Python Developer",
        company="Example",
        location_raw="Bulgaria",
        city="Sofia",
        description_text="Build APIs with Python.",
    )


def test_sync_deactivates_missing_jobs_only_from_its_board(monkeypatch):
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to run the PostgreSQL integration test")

    engine = create_engine(database_url)
    monkeypatch.setattr(sync, "engine", engine)

    board = f"sync-test-{uuid4().hex}"
    job_a, job_b, job_c = [make_job(board, job_id) for job_id in (1, 2, 3)]
    other_job = make_job(f"{board}-other", 1)
    keys = [job.source_job_key for job in (job_a, job_b, job_c, other_job)]

    test_jobs = (
        Job.source_key == "greenhouse",
        Job.source_job_key.in_(keys),
    )

    snapshots = iter([[job_a, job_b], [job_a, job_c]])
    monkeypatch.setattr(sync, "crawl_board", lambda board, feed_path: next(snapshots))

    try:
        with Session(engine) as session, session.begin():
            save_job(session, other_job)

        sync.sync_board(board, dry_run=False)

        with Session(engine) as session:
            rows = session.execute(
                select(Job.source_job_key, Job.is_active).where(*test_jobs)
            )
            assert {job_key: is_active for job_key, is_active in rows} == {
                job_a.source_job_key: True,
                job_b.source_job_key: True,
                other_job.source_job_key: True,
            }

        sync.sync_board(board, dry_run=False)

        with Session(engine) as session:
            rows = session.execute(
                select(Job.source_job_key, Job.is_active).where(*test_jobs)
            )
            assert {job_key: is_active for job_key, is_active in rows} == {
                job_a.source_job_key: True,
                job_b.source_job_key: False,
                job_c.source_job_key: True,
                other_job.source_job_key: True,
            }
    finally:
        with Session(engine) as session, session.begin():
            session.execute(delete(Job).where(*test_jobs))
        engine.dispose()