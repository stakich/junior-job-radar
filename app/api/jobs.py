from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.jobs import MODEL_NAME, PROMPT_VERSION, Seniority, WorkMode
from app.locations import CITY_NAMES
from app.models import Job, JobAnalysis


router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    company: str
    city: str | None
    location_raw: str
    url: str


class JobListItem(JobResponse):
    # Null while the job has no analysis for the current content, model and prompt.
    seniority: str | None = None
    work_mode: str | None = None


class JobPage(BaseModel):
    items: list[JobListItem]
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
    q_scope: Annotated[Literal["all", "title"], Query()] = "all",
    seniority: Annotated[Seniority | None, Query()] = None,
    work_mode: Annotated[WorkMode | None, Query()] = None,
) -> JobPage:
    filters = [Job.is_active.is_(True)]
    search_term = (q or "").strip()
    city_name = (city or "").strip()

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

        if seniority in ("intern", "junior"):
            analysis_filters.append(JobAnalysis.seniority.in_((seniority, "both")))
        elif seniority is not None:
            analysis_filters.append(JobAnalysis.seniority == seniority)

        if work_mode is not None:
            analysis_filters.append(JobAnalysis.work_mode == work_mode)

        # correlate(Job): the list query also joins JobAnalysis, which must not leak into this subquery.
        filters.append(select(JobAnalysis.id).where(*analysis_filters).correlate(Job).exists())

    if search_term:
        title_match = Job.title.icontains(search_term, autoescape=True)

        if q_scope == "title":
            filters.append(title_match)
        else:
            filters.append(
                or_(
                    title_match,
                    Job.description_text.icontains(search_term, autoescape=True),
                )
            )

    total = session.scalar(
        select(func.count()).select_from(Job).where(*filters)
    ) or 0

    current_analysis = and_(
        JobAnalysis.job_id == Job.id,
        JobAnalysis.content_hash == Job.content_hash,
        JobAnalysis.model_version == MODEL_NAME,
        JobAnalysis.prompt_version == PROMPT_VERSION,
    )
    statement = (
        select(Job, JobAnalysis.seniority, JobAnalysis.work_mode)
        .outerjoin(JobAnalysis, current_analysis)
        .where(*filters)
        .order_by(Job.first_seen_at.desc(), Job.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = session.execute(statement).all()

    return JobPage(
        items=[
            JobListItem(
                **JobResponse.model_validate(job).model_dump(),
                seniority=job_seniority,
                work_mode=job_work_mode,
            )
            for job, job_seniority, job_work_mode in rows
        ],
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