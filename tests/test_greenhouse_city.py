import json

import pytest
from scrapy.http import TextResponse
from scrapy.exceptions import CloseSpider

from app.crawler.greenhouse_spider import GreenhouseJobsSpider, resolve_city


@pytest.mark.parametrize(
    ("location", "expected_city"),
    [
        ("Plovdiv, Bulgaria", "Plovdiv"),
        (" Пловдив, България ", "Plovdiv"),
        ("Sofia", "Sofia"),
        ("Sofia - Hybrid", "Sofia"),
        ("Remote, Bulgaria", None),
        ("Sofia / Plovdiv", None),
        ("", None),
        ("Bulgaria", None),
        ("България", None),
        ("Sofia, Bulgaria - Hybrid", "Sofia"),
        ("Sofia / Plovdiv, Bulgaria - Hybrid", None),
    ],
)
def test_spider_exports_city_and_preserves_original_location(location, expected_city):
    spider = GreenhouseJobsSpider(board="demo")
    payload = {
        "jobs": [
            {
                "id": 42,
                "title": "Python Intern",
                "absolute_url": "https://example.com/jobs/42",
                "content": "<p>Build APIs with Python.</p>",
                "location": {"name": location},
            }
        ]
    }
    response = TextResponse(
        url=spider.start_urls[0],
        body=json.dumps(payload).encode("utf-8"),
        encoding="utf-8",
    )

    [job] = list(spider.parse(response))

    assert job["city"] == expected_city
    assert job["location_raw"] == location


@pytest.mark.parametrize("country_filter", ["Bulgaria", "България"])
def test_country_filter_accepts_both_spellings(country_filter):
    spider = GreenhouseJobsSpider(board="demo", location=country_filter)

    locations = ["Пловдив, България", "Sofia, Bulgaria", "Berlin, Germany"]
    jobs = [
        {
            "id": number,
            "title": "Python Intern",
            "absolute_url": f"https://example.com/jobs/{number}",
            "content": "<p>Build APIs with Python.</p>",
            "location": {"name": location},
        }
        for number, location in enumerate(locations, start=1)
    ]
    response = TextResponse(
        url=spider.start_urls[0],
        body=json.dumps({"jobs": jobs}).encode("utf-8"),
        encoding="utf-8",
    )

    exported = list(spider.parse(response))

    assert [job["city"] for job in exported] == ["Plovdiv", "Sofia"]

@pytest.mark.parametrize(
    ("location", "description", "expected_city"),
    [
        (
            "Bulgaria",
            "Reports to : Manager. Location : Sofia, Bulgaria - hybrid "
            "Working hours : Monday to Friday.",
            "Sofia",
        ),
        ("България", "Местоположение: Пловдив, България.", "Plovdiv"),
        ("Bulgaria", "You will collaborate with our team in Sofia.", None),
        ("Bulgaria", "Location: Sofia, Bulgaria / Plovdiv, Bulgaria.", None),
        ("Plovdiv, Bulgaria", "Location: Sofia, Bulgaria.", "Plovdiv"),
    ],
)
def test_resolve_city(location, description, expected_city):
    assert resolve_city(location, description) == expected_city

def test_full_crawl_stops_when_job_has_no_url():
    spider = GreenhouseJobsSpider(board="conga", full="true")
    response = TextResponse(
        url=spider.start_urls[0],
        body=json.dumps({
            "jobs": [{
                "id": 42,
                "title": "Python Intern",
                "content": "<p>Build APIs with Python.</p>",
                "location": {"name": "Bulgaria"},
            }],
        }).encode("utf-8"),
        encoding="utf-8",
    )

    with pytest.raises(CloseSpider) as error:
        list(spider.parse(response))

    assert error.value.reason == "invalid_greenhouse_job"

    assert spider.snapshot_complete is False

def test_full_crawl_exports_more_than_the_default_limit():
    spider = GreenhouseJobsSpider(board="conga", full="true")
    jobs = [
        {
            "id": number,
            "title": f"Python Developer {number}",
            "absolute_url": f"https://example.com/jobs/{number}",
            "content": "<p>Build APIs with Python.</p>",
            "location": {"name": "Bulgaria" if number % 2 else "Remote Germany"},
        }
        for number in range(1, 7)
    ]
    response = TextResponse(
        url=spider.start_urls[0],
        body=json.dumps({"jobs": jobs}).encode("utf-8"),
        encoding="utf-8",
    )

    exported = list(spider.parse(response))

    assert [job["source_job_key"] for job in exported] == [
        f"conga:{number}" for number in range(1, 7)
    ]

    assert spider.snapshot_complete is True