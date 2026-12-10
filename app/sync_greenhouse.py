import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from scrapy.crawler import CrawlerProcess
from sqlalchemy.orm import Session

from app.crawler.greenhouse_spider import GreenhouseJobsSpider
from app.db import engine
from app.import_jobs import CrawledJob
from app.locations import CITY_NAMES
from app.board_sync import lock_board, save_board_snapshot
from app.it_roles import is_it_title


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

    with TemporaryDirectory() as directory:
        feed_path = Path(directory).resolve() / "jobs.jsonl"

        with Session(engine) as session, session.begin():
            if not dry_run:
                lock_board(session, "greenhouse", board)

            jobs = crawl_board(board, feed_path)
            bulgarian_jobs = [
                job for job in jobs
                if job.city in CITY_NAMES.values() or any(
                    term in job.location_raw.casefold()
                    for term in ("bulgaria", "българия")
                )
            ]

            if dry_run:
                print(f"Board: {board}, seen: {len(jobs)}, would save: {sum(is_it_title(job.title) is not False for job in bulgarian_jobs)}")
                return

            saved, deactivated = save_board_snapshot(
                session, "greenhouse", board, bulgarian_jobs
            )

    print(
        f"Board: {board}, seen: {len(jobs)}, "
        f"saved: {saved}, deactivated: {deactivated}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("board")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    sync_board(args.board, dry_run=args.dry_run)
