import scrapy
from urllib.parse import urlsplit

class FakeJobsSpider(scrapy.Spider):
    name = "fake_python_jobs"
    allowed_domains = ["realpython.github.io"]
    start_urls = ["https://realpython.github.io/fake-jobs/"]
    custom_settings = {"ROBOTSTXT_OBEY": True}

    def parse(self, response):
        for card in response.css("div.card-content"):
            title = card.css("h2.title::text").get(default="").strip()
            company = card.css("h3.company::text").get(default="").strip()
            location = card.css("p.location::text").get(default="").strip()
            detail_url = card.css('a[href*="/fake-jobs/jobs/"]::attr(href)').get()

            if not title or not detail_url:
                self.logger.warning("Skipping a card without a title or link")
                continue

            job = {
                "title": title,
                "company": company,
                "location_raw": location,
                "url": response.urljoin(detail_url),
            }

            yield response.follow(
                job["url"],
                callback=self.parse_detail,
                cb_kwargs={"job": job},
            )

    def parse_detail(self, response, job):
        parts = response.css(
            "div.box div.content > p:not([id])::text"
        ).getall()
        description = " ".join(" ".join(parts).split())

        if not description:
            self.logger.warning("Missing description at %s", response.url)
            return

        source_job_key = urlsplit(job["url"]).path.rsplit("/", 1)[-1]

        yield {
            **job,
            "source_key": self.name,
            "source_job_key": source_job_key,
            "description_text": description,
        }