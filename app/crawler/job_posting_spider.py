from urllib.parse import urldefrag, urlsplit
import scrapy

from app.crawler.job_posting import find_job_posting, normalize_job_posting

class JobPostingSpider(scrapy.Spider):
    name = "job_posting"
    custom_settings = {"ROBOTSTXT_OBEY": True}

    def __init__(self, url: str, mode: str = "detail", limit: str = "10", **kwargs):
        super().__init__(**kwargs)

        parsed_url = urlsplit(url)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
            raise ValueError("Provide a valid HTTP or HTTPS URL.")
        if mode not in {"detail", "list"}:
            raise ValueError("mode must be detail or list.")

        self.limit = int(limit)
        if self.limit < 1:
            raise ValueError("limit must be at least 1.")

        self.mode = mode
        self.start_urls = [url]
        self.allowed_domains = [parsed_url.hostname]

    def parse_detail(self, response):
        posting = find_job_posting(response)
        if posting is None:
            self.logger.info("No JobPosting JSON-LD at %s", response.url)
            return

        job = normalize_job_posting(posting, response.url)
        if job is None:
            self.logger.warning("Incomplete JobPosting at %s", response.url)
            return

        yield job

    def parse(self, response):
        if self.mode == "list":
            yield from self.parse_listing(response)
        else:
            yield from self.parse_detail(response)

    def parse_listing(self, response):
        listing_url = urldefrag(response.url).url
        seen = set()
        job_sections = {"jobs", "careers", "vacancies", "positions"}

        for href in response.css("a[href]::attr(href)").getall():
            try:
                url = urldefrag(response.urljoin(href)).url
                parsed_url = urlsplit(url)
            except ValueError:
                continue

            if parsed_url.scheme not in {"http", "https"}:
                continue
            if parsed_url.hostname not in self.allowed_domains:
                continue
            if url == listing_url or url in seen:
                continue

            segments = [part.lower() for part in parsed_url.path.split("/") if part]
            if not any(part in job_sections for part in segments[:-1]):
                continue

            seen.add(url)
            yield response.follow(url, callback=self.parse_detail)

            if len(seen) >= self.limit:
                break