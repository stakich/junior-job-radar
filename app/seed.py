from app.jobs import make_content_hash
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from typing import NotRequired, TypedDict

from app.db import engine
from app.models import Job

class SeedJob(TypedDict):
    source_key: str
    source_job_key: str
    url: str
    title: str
    company: str
    location_raw: str
    city: str | None
    description_text: str
    content_hash: NotRequired[str]

def main() -> None:
    rows: list[SeedJob] = [
        {
            "source_key": "demo",
            "source_job_key": "1",
            "url": "https://example.com/jobs/1",
            "title": "Junior Python Developer",
            "company": "Demo Studio",
            "location_raw": "Plovdiv, Bulgaria",
            "city": "Plovdiv",
            "description_text": "Python and PostgreSQL are required.",
        },
        {
            "source_key": "demo",
            "source_job_key": "2",
            "url": "https://example.com/jobs/2",
            "title": "Backend Developer Intern",
            "company": "Example Tech",
            "location_raw": "Remote within Bulgaria",
            "city": None,
            "description_text": "Internship. Basic Python knowledge is required.",
        },
    ]

    for row in rows:
        row["content_hash"] = make_content_hash(
            row["title"], row["location_raw"], row["description_text"]
        )

    statement = insert(Job).values(rows).on_conflict_do_nothing(
        constraint="uq_job_source_key"
    )

    with Session(engine) as session:
        session.execute(statement)
        session.commit()


if __name__ == "__main__":
    main()