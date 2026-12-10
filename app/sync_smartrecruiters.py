import argparse
import re

from httpx import Client
from sqlalchemy.orm import Session

from app.board_sync import lock_board, save_board_snapshot
from app.it_roles import is_it_title
from app.crawler.job_posting import clean_description
from app.db import engine
from app.import_jobs import CrawledJob
from app.locations import CITY_NAMES


SOURCE = "smartrecruiters"
API_BASE = "https://api.smartrecruiters.com/v1/companies/"


def fetch_posting_ids(client: Client, path: str) -> list[str]:
    ids: list[str] = []
    seen: set[str] = set()
    expected_total = None

    while True:
        response = client.get(path, params={
            "country": "bg",
            "destination": "PUBLIC",
            "limit": 100,
            "offset": len(ids),
        })
        response.raise_for_status()
        page = response.json()
        total = page["totalFound"]
        rows = page["content"]

        if expected_total is None:
            expected_total = total
        if (
            total != expected_total
            or page["offset"] != len(ids)
            or len(ids) + len(rows) > total
            or (not rows and len(ids) < total)
        ):
            raise RuntimeError("The SmartRecruiters posting list changed or is incomplete.")

        for row in rows:
            posting_id = row["id"]
            if not re.fullmatch(r"[a-zA-Z0-9-]+", posting_id) or posting_id in seen:
                raise RuntimeError("The SmartRecruiters list contains an invalid or duplicate ID.")
            ids.append(posting_id)
            seen.add(posting_id)

        if len(ids) == total:
            return ids


def fetch_jobs(client: Client, company: str) -> list[CrawledJob]:
    path = f"{company}/postings"
    jobs = []
    for posting_id in fetch_posting_ids(client, path):
        response = client.get(f"{path}/{posting_id}")
        response.raise_for_status()
        posting = response.json()
        location = posting["location"]
        if posting["id"] != posting_id or location["country"].casefold() != "bg" or not posting["active"]:
            raise RuntimeError(f"SmartRecruiters posting {posting_id} changed during the sync.")

        city = (location.get("city") or "").strip()
        sections = posting["jobAd"]["sections"]
        description = clean_description(" ".join(
            sections.get(name, {}).get("text") or ""
            for name in ("jobDescription", "qualifications", "additionalInformation")
        ))
        title = posting["name"].strip()
        url = posting["postingUrl"]
        if not title or not description or not url:
            raise RuntimeError(f"SmartRecruiters posting {posting_id} is incomplete.")

        jobs.append(CrawledJob(
            source_key=SOURCE,
            source_job_key=f"{company.casefold()}:{posting_id}",
            url=url,
            title=title,
            company=posting["company"]["name"],
            location_raw=location.get("fullLocation") or city or "Bulgaria",
            city=CITY_NAMES.get(city.partition(",")[0].strip().casefold(), city) or None,
            description_text=description,
        ))
    return jobs


def sync_company(company: str, *, dry_run: bool) -> None:
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", company):
        raise ValueError("Provide a valid SmartRecruiters company identifier.")

    with Client(base_url=API_BASE, timeout=20) as client:
        if dry_run:
            jobs = fetch_jobs(client, company)
            print(f"Board: {SOURCE}/{company}, would save: {sum(is_it_title(job.title) is not False for job in jobs)}")
            return

        with Session(engine) as session, session.begin():
            board = company.casefold()
            lock_board(session, SOURCE, board)
            jobs = fetch_jobs(client, company)
            saved, deactivated = save_board_snapshot(session, SOURCE, board, jobs)

    print(f"Board: {SOURCE}/{company}, saved: {saved}, deactivated: {deactivated}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync a public SmartRecruiters board for Bulgaria.")
    parser.add_argument("company")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    sync_company(args.company, dry_run=args.dry_run)
