import argparse
import re

from httpx import Client
from sqlalchemy.orm import Session

from app.board_sync import lock_board, save_board_snapshot
from app.crawler.job_posting import clean_description
from app.db import engine
from app.import_jobs import CrawledJob
from app.it_roles import is_it_title
from app.locations import CITY_NAMES


SOURCE = "recruitee"


def fetch_jobs(client: Client, company: str) -> list[CrawledJob]:
    # One request returns every published offer, so the list is a complete snapshot.
    response = client.get(f"https://{company}.recruitee.com/api/offers/")
    response.raise_for_status()

    jobs = []
    seen: set[int] = set()
    for offer in response.json()["offers"]:
        offer_id = offer["id"]
        if not isinstance(offer_id, int) or offer_id in seen:
            raise RuntimeError("The Recruitee list contains an invalid or duplicate ID.")
        seen.add(offer_id)
        if offer["country_code"] != "BG" or offer["status"] != "published":
            continue

        title = offer["title"].strip()
        description = clean_description(
            f"{offer.get('description') or ''} {offer.get('requirements') or ''}"
        )
        url = offer["careers_url"]
        if not title or not description or not url:
            raise RuntimeError(f"Recruitee offer {offer_id} is incomplete.")

        city = (offer.get("city") or "").strip()
        jobs.append(CrawledJob(
            source_key=SOURCE,
            source_job_key=f"{company}:{offer_id}",
            url=url,
            title=title,
            company=offer["company_name"],
            location_raw=offer.get("location") or city or "Bulgaria",
            city=CITY_NAMES.get(city.casefold(), city) or None,
            description_text=description,
        ))
    return jobs


def sync_company(company: str, *, dry_run: bool) -> None:
    # The name goes into the host name, so only a plain subdomain is allowed.
    if not re.fullmatch(r"[a-z0-9-]+", company):
        raise ValueError("Provide a valid Recruitee company subdomain.")

    with Client(timeout=20) as client:
        if dry_run:
            jobs = fetch_jobs(client, company)
            print(f"Board: {SOURCE}/{company}, would save: {sum(is_it_title(job.title) is not False for job in jobs)}")
            return

        with Session(engine) as session, session.begin():
            lock_board(session, SOURCE, company)
            jobs = fetch_jobs(client, company)
            saved, deactivated = save_board_snapshot(session, SOURCE, company, jobs)

    print(f"Board: {SOURCE}/{company}, saved: {saved}, deactivated: {deactivated}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync a public Recruitee board for Bulgaria.")
    parser.add_argument("company")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    sync_company(args.company, dry_run=args.dry_run)
