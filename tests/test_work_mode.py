from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session


def test_work_mode_filter_ignores_stale_analysis(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path / 'work-mode.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)

    from app.db import Base, get_session
    from app.jobs import MODEL_NAME, PROMPT_VERSION, make_content_hash
    from app.main import app
    from app.models import Job, JobAnalysis

    test_engine = create_engine(database_url)

    def get_test_session():
        with Session(test_engine) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, get_test_session)

    title = "Python Developer"
    location = "Sofia"
    original_description = "Internship. Sofia, Bulgaria - hybrid."
    updated_description = "Junior Python developer. Onsite in Sofia."
    evidence = "Sofia, Bulgaria - hybrid"
    filters = {"work_mode": "hybrid", "seniority": "intern"}

    try:
        Base.metadata.create_all(test_engine)

        with Session(test_engine) as session:
            job = Job(
                source_key="test",
                source_job_key="1",
                url="https://example.com/jobs/1",
                title=title,
                company="Demo Studio",
                location_raw=location,
                city=location,
                description_text=original_description,
                content_hash=make_content_hash(
                    title, location, original_description
                ),
            )
            session.add(job)
            session.flush()
            job_id = job.id

            session.add(
                JobAnalysis(
                    job_id=job_id,
                    content_hash=job.content_hash,
                    model_version=MODEL_NAME,
                    prompt_version=PROMPT_VERSION,
                    seniority="intern",
                    evidence="Internship.",
                    work_mode="hybrid",
                    work_mode_evidence=evidence,
                )
            )
            session.commit()

        with TestClient(app) as client:
            detail_url = f"/api/v1/jobs/{job_id}"

            before = client.get(detail_url)
            assert before.status_code == 200
            assert before.json()["analysis"]["work_mode"] == "hybrid"
            assert before.json()["analysis"]["work_mode_evidence"] == evidence

            matching = client.get("/api/v1/jobs", params=filters)
            assert matching.status_code == 200
            assert [item["id"] for item in matching.json()["items"]] == [job_id]
            assert matching.json()["total"] == 1

            with Session(test_engine) as session:
                job = session.get(Job, job_id)
                assert job is not None
                job.description_text = updated_description
                job.content_hash = make_content_hash(
                    title, location, updated_description
                )
                session.commit()

            after = client.get(detail_url)
            assert after.status_code == 200
            assert after.json()["description_text"] == updated_description
            assert after.json()["analysis"] is None

            missing = client.get("/api/v1/jobs", params=filters)
            assert missing.status_code == 200
            assert missing.json()["items"] == []
            assert missing.json()["total"] == 0
    finally:
        test_engine.dispose()