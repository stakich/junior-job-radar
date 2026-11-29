import argparse
from pathlib import Path

from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import engine
from app.jobs import make_content_hash
from app.models import Job



class CrawledJob(BaseModel):
    source_key: str
    source_job_key: str
    url: str
    title: str
    company: str
    location_raw: str
    description_text: str
    city: str | None = None

def save_job(session: Session, job: CrawledJob) -> None:
    statement = insert(Job).values(
        **job.model_dump(),
        content_hash=make_content_hash(
            job.title, job.location_raw, job.description_text
        ),
    )
    incoming = statement.excluded

    session.execute(
        statement.on_conflict_do_update(
            constraint="uq_job_source_key",
            set_={
                "url": incoming.url,
                "title": incoming.title,
                "company": incoming.company,
                "location_raw": incoming.location_raw,
                "city": incoming.city,
                "description_text": incoming.description_text,
                "content_hash": incoming.content_hash,
                "last_seen_at": func.now(),
                "is_active": True,
            },
        )
    )

def import_jobs(path: Path) -> int:
    processed = 0

    with path.open(encoding="utf-8") as file, Session(engine) as session, session.begin():
        for line in file:
            if line.strip():
                save_job(session, CrawledJob.model_validate_json(line))
                processed += 1

    return processed


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    print(f"Processed {import_jobs(args.file)} jobs")