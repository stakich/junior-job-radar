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