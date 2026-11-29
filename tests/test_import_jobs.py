import json
import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

import app.import_jobs as importer
from app.models import Job


def test_import_updates_existing_job(tmp_path, monkeypatch):
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to a migrated PostgreSQL test database")

    monkeypatch.setenv("DATABASE_URL", database_url)


    test_engine = create_engine(database_url)
    monkeypatch.setattr(importer, "engine", test_engine)

    source_key = f"test_{uuid4().hex}"
    row = {
        "source_key": source_key,
        "source_job_key": "1",
        "url": "https://example.com/jobs/1",
        "title": "Backend Developer Intern",
        "company": "Demo Studio",
        "location_raw": "Plovdiv",
        "description_text": "This is a backend internship.",
    }
    path = tmp_path / "jobs.jsonl"
    statement = select(Job).where(Job.source_key == source_key)

    try:
        path.write_text(json.dumps(row) + "\n", encoding="utf-8")
        assert importer.import_jobs(path) == 1

        with Session(test_engine) as session:
            original = session.scalars(statement).one()
            original_id = original.id
            original_hash = original.content_hash

        row["description_text"] = "This is a backend internship using Python."
        path.write_text(json.dumps(row) + "\n", encoding="utf-8")
        assert importer.import_jobs(path) == 1

        with Session(test_engine) as session:
            updated = session.scalars(statement).one()
            assert updated.id == original_id
            assert updated.description_text == row["description_text"]
            assert updated.content_hash != original_hash
    finally:
        with test_engine.begin() as connection:
            connection.execute(delete(Job).where(Job.source_key == source_key))
        test_engine.dispose()