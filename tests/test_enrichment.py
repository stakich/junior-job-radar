import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app import enrichment



def mock_model_reply(monkeypatch, payload):
    response = SimpleNamespace(
        message=SimpleNamespace(content=json.dumps(payload))
    )
    monkeypatch.setattr(enrichment.client, "chat", Mock(return_value=response))


def test_engineer_grade_does_not_prove_junior_but_hybrid_is_preserved(monkeypatch):
    title = "Customer Support Engineer II"
    description = "Location: Sofia, Bulgaria - hybrid"

    mock_model_reply(
        monkeypatch,
        {
            "seniority": "junior",
            "evidence": "Customer Support Engineer II",
            "work_mode": "hybrid",
            "work_mode_evidence": "Sofia, Bulgaria - hybrid",
        },
    )

    result = enrichment.analyze_seniority(title, description)

    assert result.seniority == "unknown"
    assert result.evidence is None
    assert result.work_mode == "hybrid"
    assert result.work_mode_evidence == "Sofia, Bulgaria - hybrid"


def test_incomplete_model_reply_is_rejected(monkeypatch):
    mock_model_reply(monkeypatch, {"seniority": "unknown", "evidence": None})

    with pytest.raises(ValidationError) as error:
        enrichment.analyze_seniority("Customer Support Engineer II", "Support customers.")

    missing_fields = {
        item["loc"] for item in error.value.errors() if item["type"] == "missing"
    }
    assert missing_fields == {("work_mode",), ("work_mode_evidence",)}

def test_accepts_bulgarian_junior_evidence(monkeypatch):
    title = "Младши Python разработчик"
    mock_model_reply(
        monkeypatch,
        {
            "seniority": "junior",
            "evidence": title,
            "work_mode": "unknown",
            "work_mode_evidence": None,
        },
    )

    result = enrichment.analyze_seniority(title, "Ще разработваш API с Python.")

    assert result.seniority == "junior"
    assert result.evidence == title

@pytest.mark.parametrize(
    ("title", "level", "evidence"),
    [
        ("Senior Machine Learning Engineer", "senior", "Senior"),
        ("Mid-level Python Developer", "mid", "Mid-level"),
        ("Старши разработчик", "senior", "Старши"),
        ("Mid-Market Account Executive", "unknown", None),
        ("Mid or Senior Python Engineer", "unknown", None),
    ],
)
def test_uses_explicit_title_level_when_model_returns_unknown(
    monkeypatch, title, level, evidence
):
    mock_model_reply(
        monkeypatch,
        {
            "seniority": "unknown",
            "evidence": None,
            "work_mode": "hybrid",
            "work_mode_evidence": "Hybrid office",
        },
    )

    result = enrichment.analyze_seniority(title, "Hybrid office")

    assert result.seniority == level
    assert result.evidence == evidence
    assert result.work_mode == "hybrid"
    assert result.work_mode_evidence == "Hybrid office"


@pytest.mark.parametrize(
    ("level", "quote", "expected"),
    [
        ("mid", "разработчик на средно ниво", "mid"),
        ("senior", "a senior-level role", "senior"),
        ("mid", "requires 4 years of experience", "unknown"),
        ("senior", "requires 4 years of experience", "unknown"),
    ],
)
def test_mid_and_senior_require_explicit_level_evidence(
    monkeypatch, level, quote, expected
):
    mock_model_reply(
        monkeypatch,
        {
            "seniority": level,
            "evidence": quote,
            "work_mode": "unknown",
            "work_mode_evidence": None,
        },
    )

    result = enrichment.analyze_seniority("Python Developer", quote)

    assert result.seniority == expected
    assert result.evidence == (quote if expected != "unknown" else None)

@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        ("Sofia, Bulgaria", "unknown"),
        ("Местоположение: София.", "unknown"),
        ("Пловдив", "unknown"),
        ("в офиса в София", "onsite"),
    ],
)
def test_onsite_requires_more_than_a_location(monkeypatch, quote, expected):
    mock_model_reply(monkeypatch, {
        "seniority": "intern", "evidence": "Intern",
        "work_mode": "onsite", "work_mode_evidence": quote,
    })

    result = enrichment.analyze_seniority("QA Intern", quote)

    assert result.seniority == "intern"
    assert result.work_mode == expected
    assert result.work_mode_evidence == (quote if expected == "onsite" else None)


def test_translated_work_mode_quote_is_rejected(monkeypatch):
    mock_model_reply(monkeypatch, {
        "seniority": "unknown", "evidence": None,
        "work_mode": "onsite", "work_mode_evidence": "in the office",
    })

    with pytest.raises(enrichment.InvalidEvidenceError, match="in the office"):
        enrichment.analyze_seniority("Разработчик", "Работата е в офиса.")