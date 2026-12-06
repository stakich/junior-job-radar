from typing import Annotated

from datetime import datetime
from fastapi import APIRouter, Depends, Query, HTTPException, Path
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, or_
from sqlalchemy.orm import Session


from app.db import get_session
from app.models import Job, JobAnalysis
from app.jobs import MODEL_NAME, PROMPT_VERSION, Seniority, WorkMode
from app.locations import CITY_NAMES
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
    q: Annotated[str | None, Query(max_length=100)] = None,
    city: Annotated[str | None, Query(max_length=100)] = None,
    seniority: Annotated[Seniority | None, Query()] = None,
    work_mode: Annotated[WorkMode | None, Query()] = None,

) -> JobPage:

    filters = [Job.is_active.is_(True)]
    search_term = q.strip() if q else ""

    city_name = city.strip() if city else ""

    if city_name:
        search_city = CITY_NAMES.get(city_name.casefold(), city_name)
        filters.append(func.lower(Job.city) == func.lower(search_city))

    if seniority is not None or work_mode is not None:
        analysis_filters = [
            JobAnalysis.job_id == Job.id,
            JobAnalysis.content_hash == Job.content_hash,
            JobAnalysis.model_version == MODEL_NAME,
            JobAnalysis.prompt_version == PROMPT_VERSION,
        ]

        if seniority is not None:
            analysis_filters.append(JobAnalysis.seniority == seniority)

        if work_mode is not None:
            analysis_filters.append(JobAnalysis.work_mode == work_mode)

        filters.append(
            select(JobAnalysis.id).where(*analysis_filters).exists()
        )

    if search_term:
        filters.append(
            or_(
                Job.title.icontains(search_term, autoescape=True),
                Job.description_text.icontains(search_term, autoescape=True),
            )
        )

    total = session.scalar(
        select(func.count()).select_from(Job).where(*filters)
    ) or 0

    statement = (
        select(Job)
        .where(*filters)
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
    work_mode: WorkMode | None
    work_mode_evidence: str | None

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

