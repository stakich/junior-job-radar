import httpx
import pytest

from app.sync_recruitee import fetch_jobs


def offer(offer_id, country_code="BG", **fields):
    return {
        "id": offer_id,
        "title": "Junior QA Engineer",
        "status": "published",
        "careers_url": f"https://example.recruitee.com/o/job-{offer_id}",
        "company_name": "Example",
        "country_code": country_code,
        "city": "Sofia",
        "location": "Sofia, Bulgaria",
        "description": "<p>Hybrid role.</p>",
        "requirements": "<ul><li>Python</li></ul>",
        **fields,
    }


def fetch(offers):
    def handle(request):
        assert request.url == "https://example.recruitee.com/api/offers/"
        return httpx.Response(200, json={"offers": offers})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        return fetch_jobs(client, "example")


def test_keeps_only_bulgarian_offers_and_joins_description_and_requirements():
    jobs = fetch([offer(1), offer(2, country_code="NL")])

    assert [job.source_job_key for job in jobs] == ["example:1"]
    assert jobs[0].source_key == "recruitee"
    assert jobs[0].city == "Sofia"
    assert jobs[0].description_text == "Hybrid role. Python"


def test_rejects_duplicate_offer_in_snapshot():
    with pytest.raises(RuntimeError, match="duplicate"):
        fetch([offer(1), offer(1)])


def test_rejects_incomplete_offer():
    with pytest.raises(RuntimeError, match="incomplete"):
        fetch([offer(1, title=" ")])
