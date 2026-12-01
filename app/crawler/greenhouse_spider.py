import re
from html import unescape

import scrapy

from app.crawler.job_posting import clean_description


class GreenhouseJobsSpider(scrapy.Spider):
    name = "greenhouse_jobs"
    allowed_domains = ["boards-api.greenhouse.io"]
    custom_settings = {"ROBOTSTXT_OBEY": True}

    def __init__(
        self, board: str, location: str = "", limit: str = "5", **kwargs
    ):
        super().__init__(**kwargs)
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", board):
            raise ValueError("Provide a valid Greenhouse board token.")

        self.board = board.lower()
        self.location_filter = location.strip().casefold()
        self.limit = int(limit)
        if self.limit < 1:
            raise ValueError("limit must be at least 1.")

        self.start_urls = [
            f"https://boards-api.greenhouse.io/v1/boards/{self.board}/jobs?content=true"
        ]

    def parse(self, response):
        exported = 0

        for entry in response.json()["jobs"]:
            location = (entry.get("location") or {}).get("name") or ""
            if self.location_filter not in location.casefold():
                continue

            job_id = entry.get("id")
            title = entry.get("title") or ""
            url = entry.get("absolute_url") or ""
            description = clean_description(unescape(entry.get("content") or ""))
            if job_id is None or not title.strip() or not url or not description:
                continue

            yield {
                "source_key": "greenhouse",
                "source_job_key": f"{self.board}:{job_id}",
                "url": url,
                "title": title.strip(),
                "company": entry.get("company_name") or self.board,
                "location_raw": location,
                "city": None,
                "description_text": description,
            }

            exported += 1
            if exported >= self.limit:
                break