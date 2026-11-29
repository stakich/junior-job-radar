from typing import Literal
import argparse

from sqlalchemy.orm import Session
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from ollama import Client
from pydantic import BaseModel

from app.db import engine
from app.models import Job, JobAnalysis
from app.jobs import MODEL_NAME, PROMPT_VERSION


client = Client(timeout=120)

class SeniorityAnalysis(BaseModel):
    seniority: Literal["intern", "junior", "both", "other", "unknown"]
    evidence: str | None


def analyze_seniority(description : str) -> SeniorityAnalysis:
    response = client.chat(
        model=MODEL_NAME,
        think=False,
        format=SeniorityAnalysis.model_json_schema(),
        options={"temperature": 0},
        messages=[
            {
                "role": "system",
                "content": (
                    "Classify the job's seniority from the description.\n"
                    "- intern: the role is an internship or an intern position.\n"
                    "- junior: the role is explicitly junior or entry-level.\n"
                    "- both: the role explicitly accepts both interns and junior candidates.\n"
                    "- other: the role states another level, such as mid-level or senior.\n"
                    "- unknown: the description gives no clear indication of the level.\n"
                    "For a known level, return a short exact quote from the description. "
                    "For unknown, return null evidence.\n"
                    'Example: "We offer a software engineering internship." means '
                    'seniority="intern" and evidence="We offer a software engineering internship."'
                ),
            },
            {"role": "user", "content": description},
        ],
    )

    result = SeniorityAnalysis.model_validate_json(response.message.content or "")

    if result.seniority != "unknown" and (
            not result.evidence or result.evidence not in description
    ):
        raise ValueError("Evidence must be an exact quote from the job description.")

    return result

def save_analysis(
    job_id: int, content_hash: str, analysis: SeniorityAnalysis
) -> None:
    statement = insert(JobAnalysis).values(
        job_id=job_id,
        content_hash=content_hash,
        model_version=MODEL_NAME,
        prompt_version=PROMPT_VERSION,
        seniority=analysis.seniority,
        evidence=analysis.evidence,
    )

    statement = statement.on_conflict_do_update(
        constraint="uq_job_analysis_version",
        set_={
            "seniority": statement.excluded.seniority,
            "evidence": statement.excluded.evidence,
            "analyzed_at": func.now(),
        },
    )

    with Session(engine) as session:
        session.execute(statement)
        session.commit()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("job_id", type=int)
    args = parser.parse_args()

    with Session(engine) as session:
        job = session.get(Job, args.job_id)
        if job is None:
            parser.error(f"Job with ID {args.job_id} was not found.")

        description = job.description_text
        content_hash = job.content_hash

    analysis = analyze_seniority(description)
    save_analysis(args.job_id, content_hash, analysis)
    print(analysis.model_dump_json(indent=2))