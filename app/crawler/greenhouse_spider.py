import re
from html import unescape

import scrapy

from scrapy.exceptions import CloseSpider
from app.crawler.job_posting import clean_description
from app.locations import CITY_NAMES


def extract_city(location: str) -> str | None:
    location = re.sub(
        r"\s*[-–—]\s*(?:hybrid|remote|on[- ]?site)\s*$",
        "",
        location,
        flags=re.IGNORECASE,
    )

    parts = [part.strip().casefold() for part in location.split(",")]

    if len(parts) == 1:
        return CITY_NAMES.get(parts[0])

    if len(parts) == 2 and parts[1] in {"bulgaria", "българия"}:
        return CITY_NAMES.get(parts[0])

    return None

def resolve_city(location: str, description: str) -> str | None:
    if location.strip().casefold() not in {"bulgaria", "българия"}:
        return extract_city(location)

    labels = re.split(
        r"\b(?:location|локация|местоположение)\s*:\s*",
        description,
        flags=re.IGNORECASE,
    )
    if len(labels) != 2:
        return None

    match = re.match(
        r"(?P<city>[^\W\d_]+)\s*,\s*(?:Bulgaria|България)\b"
        r"(?:\s*[-–—]\s*(?:hybrid|onsite|on-site|remote)\b)?"
        r"(?=\s*(?:$|[.;]|\bWorking hours\s*:))",
        labels[1],
        flags=re.IGNORECASE,
    )
    if match is None:
        return None

    return extract_city(match.group("city"))

class GreenhouseJobsSpider(scrapy.Spider):
    name = "greenhouse_jobs"
    allowed_domains = ["boards-api.greenhouse.io"]
    custom_settings = {"ROBOTSTXT_OBEY": True}

    def __init__(
        self,
        board: str,
        location: str = "",
        limit: str | None = None,
        full: str = "false",
        **kwargs,
    ):
        super().__init__(**kwargs)
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", board):
            raise ValueError("Provide a valid Greenhouse board token.")

        self.board = board.lower()

        location_filter = location.strip().casefold()
        if location_filter in {"bulgaria", "българия"}:
            self.location_terms = ("bulgaria", "българия")
        else:
            self.location_terms = (location_filter,) if location_filter else ()

        full = full.strip().casefold()
        if full not in {"true", "false"}:
            raise ValueError("full must be true or false.")

        self.full = full == "true"
        self.snapshot_complete = False
        if self.full and (self.location_terms or limit is not None):
            raise ValueError("A full crawl cannot use a location filter or a limit.")

        self.limit = None if self.full else int(limit if limit is not None else "5")
        if self.limit is not None and self.limit < 1:
            raise ValueError("limit must be at least 1.")

        self.start_urls = [
            f"https://boards-api.greenhouse.io/v1/boards/{self.board}/jobs?content=true"
        ]

    def parse(self, response):
        exported = 0

        for entry in response.json()["jobs"]:
            location = (entry.get("location") or {}).get("name") or ""
            location_text = location.casefold()

            if self.location_terms and not any(
                term in location_text for term in self.location_terms
            ):
                continue

            job_id = entry.get("id")
            title = entry.get("title") or ""
            url = entry.get("absolute_url") or ""
            description = clean_description(unescape(entry.get("content") or ""))

            if job_id is None or not title.strip() or not url or not description:
                if self.full:
                    raise CloseSpider(reason="invalid_greenhouse_job")
                continue

            yield {
                "source_key": "greenhouse",
                "source_job_key": f"{self.board}:{job_id}",
                "url": url,
                "title": title.strip(),
                "company": entry.get("company_name") or self.board,
                "location_raw": location,
                "city": resolve_city(location, description),
                "description_text": description,
            }

            exported += 1
            if self.limit is not None and exported >= self.limit:
                break

        self.snapshot_complete = self.full