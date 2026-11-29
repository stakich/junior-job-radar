import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import engine
from app.enrichment import analyze_seniority, save_analysis
from app.jobs import MODEL_NAME, PROMPT_VERSION
from app.models import Job, JobAnalysis


def enrich_pending(limit: int) -> int:
    current_analysis = (
        select(JobAnalysis.id)
        .where(
            JobAnalysis.job_id == Job.id,
            JobAnalysis.content_hash == Job.content_hash,
            JobAnalysis.model_version == MODEL_NAME,
            JobAnalysis.prompt_version == PROMPT_VERSION,
        )
        .exists()
    )

    statement = (
        select(Job.id, Job.content_hash, Job.title, Job.description_text)
        .where(Job.is_active.is_(True), ~current_analysis)
        .order_by(Job.id)
        .limit(limit)
    )

    with Session(engine) as session:
        jobs = session.execute(statement).all()

    for job_id, content_hash, title, description in jobs:
        analysis = analyze_seniority(title, description)
        save_analysis(job_id, content_hash, analysis)
        print(f"Job {job_id}: {analysis.seniority}")

    return len(jobs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()

    if not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100.")

    processed = enrich_pending(args.limit)
    print(f"Analyzed {processed} jobs")