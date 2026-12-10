from sqlalchemy import func, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.import_jobs import CrawledJob, save_job
from app.it_roles import is_it_title
from app.models import BoardSync, Job


def lock_board(session: Session, source: str, board: str) -> None:
    acquired = session.execute(
        text("SELECT pg_try_advisory_xact_lock(hashtext(:lock_key))"),
        {"lock_key": f"{source}-sync:{board}"},
    ).scalar_one()
    if not acquired:
        raise RuntimeError(f"A sync for {source}/{board} is already running.")


def save_board_snapshot(
    session: Session, source: str, board: str, jobs: list[CrawledJob]
) -> tuple[int, int]:
    """Save the IT jobs of one board snapshot; return (saved, deactivated)."""
    # A job whose title marks it as non-IT is left out, so an existing one is deactivated below.
    jobs = [job for job in jobs if is_it_title(job.title) is not False]
    for job in jobs:
        save_job(session, job)

    eligible_keys = {job.source_job_key for job in jobs}
    deactivate_jobs = (
        update(Job)
        .where(
            Job.source_key == source,
            Job.source_job_key.startswith(f"{board}:", autoescape=True),
            Job.source_job_key.not_in(eligible_keys),
            Job.is_active.is_(True),
        )
        .values(is_active=False)
        .returning(Job.id)
    )
    deactivated_ids = session.scalars(deactivate_jobs).all()

    success = insert(BoardSync).values(
        source=source, board=board, last_success_at=func.clock_timestamp()
    )
    session.execute(success.on_conflict_do_update(
        index_elements=[BoardSync.source, BoardSync.board],
        set_={"last_success_at": success.excluded.last_success_at},
    ))
    return len(jobs), len(deactivated_ids)
