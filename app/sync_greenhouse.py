import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from scrapy.crawler import CrawlerProcess
from sqlalchemy import text, update
from sqlalchemy.orm import Session

from app.crawler.greenhouse_spider import GreenhouseJobsSpider
from app.db import engine
from app.import_jobs import CrawledJob, save_job
from app.models import Job


def crawl_board(board: str, feed_path: Path) -> list[CrawledJob]:
    process = CrawlerProcess(settings={
        "FEEDS": {feed_path.as_uri(): {"format": "jsonlines"}},
    })
    crawler = process.create_crawler(GreenhouseJobsSpider)
    process.crawl(crawler, board=board, full="true")
    process.start()

    stats = crawler.stats.get_stats()
    if (
        crawler.spider is None
        or not crawler.spider.snapshot_complete
        or stats.get("finish_reason") != "finished"
        or stats.get("feedexport/success_count/FileFeedStorage", 0) != 1
    ):
        raise RuntimeError("The Greenhouse crawl or export did not complete successfully.")

    with feed_path.open(encoding="utf-8") as feed:
        jobs = [CrawledJob.model_validate_json(line) for line in feed if line.strip()]

    unique_keys = {job.source_job_key for job in jobs}
    if not jobs or len(jobs) != stats.get("item_scraped_count", 0):
        raise RuntimeError("The Greenhouse export is empty or incomplete.")
    if len(unique_keys) != len(jobs):
        raise RuntimeError("The Greenhouse export contains duplicate job IDs.")

    return jobs


def sync_board(board: str, *, dry_run: bool) -> None:
    board = board.lower()
    prefix = f"{board}:"

    with TemporaryDirectory() as directory:
        feed_path = Path(directory).resolve() / "jobs.jsonl"

        with Session(engine) as session, session.begin():
            if not dry_run:
                acquired = session.execute(
                    text("SELECT pg_try_advisory_xact_lock(hashtext(:lock_key))"),
                    {"lock_key": f"greenhouse-sync:{board}"},
                ).scalar_one()
                if not acquired:
                    raise RuntimeError(f"A sync for {board!r} is already running.")

            jobs = crawl_board(board, feed_path)
            seen_keys = {job.source_job_key for job in jobs}
            bulgarian_jobs = [
                job for job in jobs
                if any(
                    term in job.location_raw.casefold()
                    for term in ("bulgaria", "българия")
                )
            ]

            missing_jobs = (
                update(Job)
                .where(
                    Job.source_key == "greenhouse",
                    Job.source_job_key.startswith(prefix, autoescape=True),
                    Job.source_job_key.not_in(seen_keys),
                    Job.is_active.is_(True),
                )
                .values(is_active=False)
                .returning(Job.id)
            )

            if dry_run:
                print(f"Board: {board}, seen: {len(jobs)}, would save: {len(bulgarian_jobs)}")
                return

            for job in bulgarian_jobs:
                save_job(session, job)

            deactivated_ids = session.scalars(missing_jobs).all()

    print(
        f"Board: {board}, seen: {len(jobs)}, "
        f"saved: {len(bulgarian_jobs)}, deactivated: {len(deactivated_ids)}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("board")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    sync_board(args.board, dry_run=args.dry_run)