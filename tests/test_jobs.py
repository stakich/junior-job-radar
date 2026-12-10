from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import Base, get_session
from app.jobs import MODEL_NAME, PROMPT_VERSION, make_content_hash
from app.main import app
from app.models import Job, JobAnalysis


def test_search_returns_one_page_and_counts_all_matches(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path / 'jobs.db'}"
    test_engine = create_engine(database_url)

    def get_test_session():
        with Session(test_engine) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, get_test_session)

    examples = [
        ("Backend Developer Intern", "Python internship.", True),
        ("Software Engineer", "Build backend APIs.", True),
        ("Senior Backend Developer", "Build web services.", False),
    ]

    try:
        Base.metadata.create_all(test_engine)

        with Session(test_engine) as session:
            for number, (title, description, active) in enumerate(examples, start=1):
                session.add(
                    Job(
                        source_key="test",
                        source_job_key=str(number),
                        url=f"https://example.com/jobs/{number}",
                        title=title,
                        company="Example Studio",
                        location_raw="Plovdiv",
                        city="Plovdiv",
                        description_text=description,
                        content_hash=make_content_hash(title, "Plovdiv", description),
                        is_active=active,
                    )
                )
            session.commit()

        with TestClient(app) as client:
            first = client.get(
                "/api/v1/jobs",
                params={"q": "BACKEND", "page_size": 1},
            )
            second = client.get(
                "/api/v1/jobs",
                params={"q": "BACKEND", "page_size": 1, "page": 2},
            )
            no_match = client.get(
                "/api/v1/jobs",
                params={"q": "no-matching-job"},
            )
            title_only = client.get(
                "/api/v1/jobs",
                params={"q": "BACKEND", "q_scope": "title", "page_size": 1},
            )

        assert first.status_code == second.status_code == no_match.status_code == 200

        first_page = first.json()
        second_page = second.json()
        assert first_page["total"] == second_page["total"] == 2
        assert len(first_page["items"]) == len(second_page["items"]) == 1
        assert {first_page["items"][0]["title"], second_page["items"][0]["title"]} == {
            "Backend Developer Intern",
            "Software Engineer",
        }
        assert no_match.json()["items"] == []
        assert no_match.json()["total"] == 0

        assert title_only.status_code == 200
        title_page = title_only.json()
        assert title_page["total"] == 1
        assert [job["title"] for job in title_page["items"]] == [
            "Backend Developer Intern"
        ]
    finally:
        test_engine.dispose()


def test_job_detail_hides_analysis_after_description_changes(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path / 'analysis.db'}"
    test_engine = create_engine(database_url)

    def get_test_session():
        with Session(test_engine) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, get_test_session)

    try:
        Base.metadata.create_all(test_engine)
        title = "Python Developer"
        location = "Plovdiv"
        description = "Internship."

        with Session(test_engine) as session:
            job = Job(
                source_key="test",
                source_job_key="1",
                url="https://example.com/jobs/1",
                title=title,
                company="Demo Studio",
                location_raw=location,
                city=location,
                description_text=description,
                content_hash=make_content_hash(title, location, description),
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
                )
            )
            session.commit()

        with TestClient(app) as client:
            before = client.get(f"/api/v1/jobs/{job_id}")
            assert before.status_code == 200
            assert before.json()["analysis"]["seniority"] == "intern"
            listed = client.get("/api/v1/jobs").json()["items"]
            assert [(item["seniority"], item["work_mode"]) for item in listed] == [("intern", None)]
            filtered = client.get("/api/v1/jobs?seniority=intern")
            assert filtered.status_code == 200
            assert filtered.json()["total"] == 1

            with Session(test_engine) as session:
                job = session.get(Job, job_id)
                assert job is not None
                job.description_text = "Junior Python developer."
                job.content_hash = make_content_hash(
                    title, location, job.description_text
                )
                session.commit()

            after = client.get(f"/api/v1/jobs/{job_id}")
            assert after.status_code == 200
            assert after.json()["description_text"] == "Junior Python developer."
            assert after.json()["analysis"] is None
            listed = client.get("/api/v1/jobs").json()["items"]
            assert [(item["seniority"], item["work_mode"]) for item in listed] == [(None, None)]
    finally:
        test_engine.dispose()


def test_city_filter_matches_aliases_and_preserves_other_cities(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'city-filter.db'}")

    def get_test_session():
        with Session(engine) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, get_test_session)

    try:
        Base.metadata.create_all(engine)

        with Session(engine) as session:
            for job_id, city in [(1, "Sofia"), (2, "Plovdiv"), (3, "Varna")]:
                title = "Python Developer"
                description = "Build APIs with Python."

                session.add(
                    Job(
                        id=job_id,
                        source_key="test",
                        source_job_key=str(job_id),
                        url=f"https://example.com/jobs/{job_id}",
                        title=title,
                        company="Example",
                        city=city,
                        location_raw=city,
                        description_text=description,
                        content_hash=make_content_hash(title, city, description),
                    )
                )
            session.commit()

        cases = [
            ("София", [1]),
            ("Sofia", [1]),
            (" СОФИЯ ", [1]),
            ("Пловдив", [2]),
            ("varna", [3]),
            ("Berlin", []),
        ]

        with TestClient(app) as client:
            for query, expected_ids in cases:
                response = client.get("/api/v1/jobs", params={"city": query})
                assert response.status_code == 200, query

                page = response.json()
                assert [job["id"] for job in page["items"]] == expected_ids, query
                assert page["total"] == len(expected_ids), query
    finally:
        engine.dispose()