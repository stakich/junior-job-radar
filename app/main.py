from fastapi import FastAPI
from app.api.jobs import router as jobs_router
from pathlib import Path

from fastapi.responses import FileResponse

app = FastAPI(title="Junior Job Radar", version="0.1.0")
app.include_router(jobs_router)

@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

@app.get("/", include_in_schema=False)
def jobs_page() -> FileResponse:
    return FileResponse(
        Path(__file__).with_name("jobs.html"),
        media_type="text/html",
    )


@app.get("/jobs/{job_id:int}", include_in_schema=False)
def job_detail_page() -> FileResponse:
    return FileResponse(
        Path(__file__).with_name("job_detail.html"),
        media_type="text/html",
    )