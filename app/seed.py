import hashlib
import json

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import engine
from app.models import Job


def main() -> None:
    rows = [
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
        content = json.dumps(
            [row["title"], row["location_raw"], row["description_text"]],
            ensure_ascii=False,
        )
        row["content_hash"] = hashlib.sha256(content.encode("utf-8")).hexdigest()

    statement = insert(Job).values(rows).on_conflict_do_nothing(
        constraint="uq_job_source_key"
    )

    with Session(engine) as session:
        session.execute(statement)
        session.commit()


if __name__ == "__main__":
    main()