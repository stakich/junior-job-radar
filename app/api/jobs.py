from typing import Annotated

from datetime import datetime
from fastapi import APIRouter, Depends, Query, HTTPException, Path
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import Job, JobAnalysis
from app.jobs import MODEL_NAME, PROMPT_VERSION


router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    company: str
    city: str | None
    location_raw: str
    url: str


class JobPage(BaseModel):
    items: list[JobResponse]
    page: int
    page_size: int
    total: int


@router.get("")
def list_jobs(
    session: Annotated[Session, Depends(get_session)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> JobPage:
    active = Job.is_active.is_(True)
    total = session.scalar(select(func.count()).select_from(Job).where(active)) or 0

    statement = (
        select(Job)
        .where(active)
        .order_by(Job.first_seen_at.desc(), Job.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    jobs = session.scalars(statement).all()

    return JobPage(
        items=[JobResponse.model_validate(job) for job in jobs],
        page=page,
        page_size=page_size,
        total=total,
    )

class JobAnalysisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    seniority: str
    evidence: str | None
    analyzed_at: datetime

class JobDetailResponse(JobResponse):
    description_text: str
    first_seen_at: datetime
    last_seen_at: datetime
    is_active: bool
    analysis: JobAnalysisResponse | None = None


@router.get("/{job_id}")
def get_job(
    job_id: Annotated[int, Path(ge=1)],
    session: Annotated[Session, Depends(get_session)],
) -> JobDetailResponse:
    job = session.get(Job, job_id)

    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    analysis = session.scalars(
        select(JobAnalysis).where(
            JobAnalysis.job_id == job.id,
            JobAnalysis.content_hash == job.content_hash,
            JobAnalysis.model_version == MODEL_NAME,
            JobAnalysis.prompt_version == PROMPT_VERSION,
        )
    ).one_or_none()

    result = JobDetailResponse.model_validate(job)

    if analysis is not None:
        result.analysis = JobAnalysisResponse.model_validate(analysis)

    return result

