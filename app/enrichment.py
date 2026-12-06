import argparse
import re


from ollama import Client
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from typing import Literal

from app.db import engine
from app.jobs import MODEL_NAME, PROMPT_VERSION, Seniority
from app.models import Job, JobAnalysis

client = Client(timeout=120)


class SeniorityAnalysis(BaseModel):
    seniority: Seniority
    evidence: str | None
    work_mode: Literal["onsite", "hybrid", "remote", "unknown"]
    work_mode_evidence: str | None

class InvalidEvidenceError(ValueError):
    """The model returned evidence that does not occur in the job text."""

def analyze_seniority(title: str, description: str) -> SeniorityAnalysis:
    response = client.chat(
        model=MODEL_NAME,
        think=False,
        format=SeniorityAnalysis.model_json_schema(),
        options={"temperature": 0},
        messages=[
            {
                "role": "system",
                "content": (
                    "Classify the advertised job's seniority using its title "
                    "and description.\n"
                    "- intern: the role is an internship or an intern position.\n"
                    "- junior: the role is explicitly junior or entry-level.\n"
                    "- both: the role explicitly accepts both intern and junior candidates.\n"
                    "- other: the role states another level, such as mid-level or senior.\n"
                    "- unknown: the title and description give no clear indication of level.\n"
                    "For a known level, return a short exact quote from the title "
                    "or description. For unknown, return null evidence.\n"
                    'Example: the title "Python Intern" means seniority="intern" '
                    'and evidence="Python Intern".\n'
                    "Apply the same rules to Bulgarian job ads. "
                    "'Младши Python разработчик' indicates junior. "
                    "'Python стажант' indicates intern. "
                    "Classify the advertised role itself. For example, 'ще обучаваш стажанти' "
                    "describes a responsibility and does not establish an internship.\n"
                    "Quote the original wording, without translating it.\n"
                    "Company-specific grades such as Engineer I, Engineer II, or L2 "
                    "do not establish seniority by themselves. Years of experience alone "
                    "do not establish seniority either.\n"
                    'Example: for the title "Customer Support Engineer II" and the '
                    'description "Location: Sofia, Bulgaria - hybrid", return:\n'
                    '{"seniority": "unknown", "evidence": null, '
                    '"work_mode": "hybrid", '
                    '"work_mode_evidence": "Sofia, Bulgaria - hybrid"}\n'
                    "For a known level, quote the exact words that explicitly establish it.\n"
                    "\nClassify the work mode independently of seniority. "
                    "Use hybrid for an explicit hybrid label or a stated mix of office and remote work. "
                    "Use remote for a fully remote role and onsite for a role explicitly based on site. "
                    "A city alone is insufficient. If unclear, return work_mode='unknown' "
                    "with null work_mode_evidence. Otherwise, copy a short exact quote "
                    "from the title or description that establishes the work mode."
                ),
            },
            {
                "role": "user",
                "content": f"Title: {title}\nDescription: {description}",
            },
        ],
    )

    result = SeniorityAnalysis.model_validate_json(response.message.content or "")

    evidence = result.evidence
    if result.seniority == "unknown":
        result.evidence = None
    elif not evidence or (evidence not in title and evidence not in description):
        raise InvalidEvidenceError("Evidence must be an exact quote from the title or description.")

    elif result.seniority == "junior" and not re.search(
            r"\b(?:junior|entry[- ]level|младш(?:и|а|ият|ата|ите))\b",
            evidence,
            flags=re.IGNORECASE,
    ):
        result.seniority = "unknown"
        result.evidence = None

    mode_evidence = result.work_mode_evidence
    if result.work_mode == "unknown":
        result.work_mode_evidence = None
    elif not mode_evidence or (
            mode_evidence not in title and mode_evidence not in description
    ):
        raise InvalidEvidenceError("Work mode evidence must be an exact quote from the job.")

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
        work_mode=analysis.work_mode,
        work_mode_evidence=analysis.work_mode_evidence,
    )

    statement = statement.on_conflict_do_update(
        constraint="uq_job_analysis_version",
        set_={
            "seniority": statement.excluded.seniority,
            "evidence": statement.excluded.evidence,
            "analyzed_at": func.now(),
            "work_mode": statement.excluded.work_mode,
            "work_mode_evidence": statement.excluded.work_mode_evidence,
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

        title = job.title
        description = job.description_text
        content_hash = job.content_hash

    analysis = analyze_seniority(title, description)
    save_analysis(args.job_id, content_hash, analysis)
    print(analysis.model_dump_json(indent=2))