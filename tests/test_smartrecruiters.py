import httpx
import pytest

from app.sync_smartrecruiters import API_BASE, fetch_jobs, fetch_posting_ids


def test_normalizes_public_bulgarian_postings_across_pages():
    def handle(request):
        if request.url.path.endswith("/postings"):
            assert request.url.params["country"] == "bg"
            assert request.url.params["destination"] == "PUBLIC"
            offset = int(request.url.params["offset"])
            return httpx.Response(200, json={
                "offset": offset,
                "totalFound": 2,
                "content": [{"id": str(offset + 1)}],
            })

        posting_id = request.url.path.split("/")[-1]
        return httpx.Response(200, json={
            "id": posting_id,
            "name": "Engineering Intern",
            "active": True,
            "postingUrl": f"https://jobs.smartrecruiters.com/Example/{posting_id}",
            "company": {"name": "Example"},
            "location": {
                "country": "bg",
                "city": "Sofia, Example Office",
                "fullLocation": "Sofia, Example Office, Bulgaria",
            },
            "jobAd": {
                "sections": {
                    "jobDescription": {"text": "<p>Hybrid internship.</p>"},
                },
            },
        })

    with httpx.Client(base_url=API_BASE, transport=httpx.MockTransport(handle)) as client:
        jobs = fetch_jobs(client, "Example")

    assert [job.source_job_key for job in jobs] == ["example:1", "example:2"]
    assert jobs[0].source_key == "smartrecruiters"
    assert jobs[0].city == "Sofia"
    assert jobs[0].description_text == "Hybrid internship."


def test_rejects_duplicate_posting_in_snapshot():
    def handle(request):
        offset = int(request.url.params["offset"])
        return httpx.Response(200, json={
            "offset": offset,
            "totalFound": 2,
            "content": [{"id": "1"}],
        })

    with httpx.Client(base_url=API_BASE, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(RuntimeError, match="duplicate ID"):
            fetch_posting_ids(client, "Example/postings")