import json
from hashlib import sha256
from urllib.parse import urldefrag
from scrapy import Selector

from scrapy.http import HtmlResponse

def iter_json_ld_nodes(data):
    if isinstance(data, list):
        for item in data:
            yield from iter_json_ld_nodes(item)
    elif isinstance(data, dict):
        yield data
        yield from iter_json_ld_nodes(data.get("@graph"))

def find_job_posting(response: HtmlResponse) -> dict | None:
    for script in response.css('script[type="application/ld+json"]::text').getall():
        try:
            data = json.loads(script)
        except json.JSONDecodeError:
            continue

        for node in iter_json_ld_nodes(data):
            node_type = node.get("@type")
            if node_type == "JobPosting" or (
                isinstance(node_type, list) and "JobPosting" in node_type
            ):
                return node

    return None

def clean_description(description: str) -> str:
    parts = Selector(text=description).xpath(
        "//text()[not(ancestor::script) and not(ancestor::style)]"
    ).getall()
    return " ".join(" ".join(parts).split())

def normalize_job_posting(posting: dict, url: str) -> dict[str, str | None] | None:
    title = posting.get("title")
    description = posting.get("description")
    if not isinstance(title, str) or not title.strip():
        return None
    if not isinstance(description, str):
        return None

    description_text = clean_description(description)
    if not description_text:
        return None

    organization = posting.get("hiringOrganization")
    company = organization.get("name") if isinstance(organization, dict) else None

    location = posting.get("jobLocation")
    if isinstance(location, list):
        location = next((item for item in location if isinstance(item, dict)), None)
    address = location.get("address") if isinstance(location, dict) else None
    city = address.get("addressLocality") if isinstance(address, dict) else None
    city_name = city.strip() if isinstance(city, str) else ""

    clean_url = urldefrag(url).url
    return {
        "source_key": "job_posting",
        "source_job_key": sha256(clean_url.encode("utf-8")).hexdigest(),
        "url": clean_url,
        "title": title.strip(),
        "company": company.strip() if isinstance(company, str) else "",
        "location_raw": city_name,
        "city": city_name or None,
        "description_text": description_text,
    }