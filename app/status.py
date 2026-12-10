"""Print the current analysis backlog and last successful refresh per board.

"deferred" is a subset of "pending": jobs still waiting for analysis whose last
attempt hit an Ollama timeout and whose retry_after has not passed yet.
"""

import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import engine
from app.enrich_batch import MAX_FAILURES, analysis_state_expressions
from app.jobs import MODEL_NAME, PROMPT_VERSION
from app.models import BoardSync, Job


def get_status(session: Session) -> dict:
    current_analysis, failure_count, deferred = analysis_state_expressions()
    retryable = failure_count < MAX_FAILURES
    counts = session.execute(
        select(
            func.count().filter(current_analysis).label("analyzed"),
            func.count().filter(~current_analysis, retryable).label("pending"),
            func.count().filter(
                ~current_analysis, retryable, failure_count > 0
            ).label("retry_pending"),
            func.count().filter(~current_analysis, retryable, deferred).label("deferred"),
            func.count().filter(
                ~current_analysis, failure_count >= MAX_FAILURES
            ).label("exhausted"),
        ).select_from(Job).where(Job.is_active.is_(True))
    ).mappings().one()

    boards = session.scalars(select(BoardSync).order_by(BoardSync.source, BoardSync.board))
    return {
        "model": MODEL_NAME,
        "prompt_version": PROMPT_VERSION,
        "analysis": dict(counts),
        "boards": [
            {
                "source": board.source,
                "board": board.board,
                "last_success_at": board.last_success_at.isoformat(),
            }
            for board in boards
        ],
    }


if __name__ == "__main__":
    with Session(engine) as session:
        print(json.dumps(get_status(session), indent=2))
