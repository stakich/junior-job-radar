from scrapy.http import HtmlResponse

from app.crawler.job_posting import find_job_posting


def test_find_job_posting_inside_graph():
    html = b"""
    <script type="application/ld+json">
    {"@graph": [
        {"@type": "WebPage"},
        {"@type": "JobPosting", "title": "Python Intern",
         "description": "Learn Python and build APIs."}
    ]}
    </script>
    """
    response = HtmlResponse(
        url="https://example.com/jobs/1",
        body=html,
        encoding="utf-8",
    )

    result = find_job_posting(response)

    assert result is not None
    assert result["title"] == "Python Intern"
    assert result["description"] == "Learn Python and build APIs."