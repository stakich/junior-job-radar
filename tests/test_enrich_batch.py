from unittest.mock import Mock, patch

import app.enrich_batch as batch
from app.enrichment import InvalidEvidenceError, SeniorityAnalysis


def test_invalid_job_does_not_block_next_job(monkeypatch):
    jobs = [
        (15, "hash-15", "Engineer I", "Support customers."),
        (16, "hash-16", "Python Intern", "Hybrid internship."),
    ]
    good_analysis = SeniorityAnalysis(
        seniority="intern",
        evidence="Python Intern",
        work_mode="hybrid",
        work_mode_evidence="Hybrid",
    )

    analyze = Mock(side_effect=[InvalidEvidenceError("Invalid quote"), good_analysis])
    record_failure = Mock(return_value=1)
    save = Mock()

    monkeypatch.setattr(batch, "analyze_seniority", analyze)
    monkeypatch.setattr(batch, "record_failure", record_failure)
    monkeypatch.setattr(batch, "save_analysis", save)

    with patch.object(batch, "Session") as session_class:
        session = session_class.return_value.__enter__.return_value
        session.execute.return_value.all.return_value = jobs

        saved = batch.enrich_pending(limit=2)

    assert saved == 1
    record_failure.assert_called_once_with(15, "hash-15")
    save.assert_called_once_with(16, "hash-16", good_analysis)