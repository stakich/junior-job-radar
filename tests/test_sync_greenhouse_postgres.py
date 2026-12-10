import os
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

import app.sync_greenhouse as sync
from app.import_jobs import CrawledJob, save_job
from app.models import BoardSync, Job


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


def test_sync_reconciles_eligible_jobs_only_from_its_board(monkeypatch):
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to run the PostgreSQL integration test")

    engine = create_engine(database_url)
    monkeypatch.setattr(sync, "engine", engine)

    board = f"sync-test-{uuid4().hex}"
    job_a, job_b, job_c, relocated_job = [
        make_job(board, job_id) for job_id in (1, 2, 3, 4)
    ]
    job_c.location_raw = "Sofia - Hybrid"
    moved_abroad = relocated_job.model_copy(
        update={"location_raw": "Berlin, Germany", "city": None}
    )
    other_job = make_job(f"{board}-other", 1)
    keys = [
        job.source_job_key for job in (job_a, job_b, job_c, relocated_job, other_job)
    ]

    test_jobs = (
        Job.source_key == "greenhouse",
        Job.source_job_key.in_(keys),
    )

    snapshots = iter([
        [job_a, job_b, relocated_job],
        [job_a, job_c, moved_abroad],
        [job_a, job_c, relocated_job],
    ])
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
                relocated_job.source_job_key: True,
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
                relocated_job.source_job_key: False,
                other_job.source_job_key: True,
            }

        sync.sync_board(board, dry_run=False)

        with Session(engine) as session:
            is_active = session.scalar(
                select(Job.is_active).where(
                    Job.source_key == "greenhouse",
                    Job.source_job_key == relocated_job.source_job_key,
                )
            )
            assert is_active is True
            last_success = session.get(BoardSync, ("greenhouse", board)).last_success_at

        monkeypatch.setattr(
            sync,
            "crawl_board",
            Mock(side_effect=RuntimeError("Invalid snapshot")),
        )
        with pytest.raises(RuntimeError, match="Invalid snapshot"):
            sync.sync_board(board, dry_run=False)

        with Session(engine) as session:
            assert session.get(BoardSync, ("greenhouse", board)).last_success_at == last_success
    finally:
        with Session(engine) as session, session.begin():
            session.execute(delete(Job).where(*test_jobs))
            session.execute(delete(BoardSync).where(
                BoardSync.source == "greenhouse",
                BoardSync.board == board,
            ))
        engine.dispose()

def test_sync_leaves_out_and_deactivates_non_it_jobs(monkeypatch):
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to run the PostgreSQL integration test")

    engine = create_engine(database_url)
    monkeypatch.setattr(sync, "engine", engine)
    board = f"sync-test-{uuid4().hex}"
    developer, retitled, sales = [make_job(board, job_id) for job_id in (1, 2, 3)]
    sales.title = "Sales Representative"
    test_jobs = (Job.source_key == "greenhouse", Job.source_job_key.startswith(f"{board}:"))

    snapshots = iter([
        [developer, retitled, sales],
        [developer, retitled.model_copy(update={"title": "HR Associate"})],
    ])
    monkeypatch.setattr(sync, "crawl_board", lambda board, feed_path: next(snapshots))

    try:
        # Run 1: the sales job is never saved.
        sync.sync_board(board, dry_run=False)
        # Run 2: a saved job retitled as HR is deactivated, not deleted.
        sync.sync_board(board, dry_run=False)

        with Session(engine) as session:
            rows = session.execute(select(Job.source_job_key, Job.is_active).where(*test_jobs))
            assert dict(rows.all()) == {
                developer.source_job_key: True,
                retitled.source_job_key: False,
            }
    finally:
        with Session(engine) as session, session.begin():
            session.execute(delete(Job).where(*test_jobs))
            session.execute(delete(BoardSync).where(BoardSync.board == board))
        engine.dispose()
