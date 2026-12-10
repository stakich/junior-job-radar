from unittest.mock import Mock, patch

import pytest
from httpx import ReadTimeout

import app.enrich_batch as batch
from app.enrichment import InvalidEvidenceError, SeniorityAnalysis


def test_job_failure_does_not_block_next_job(monkeypatch):
    error = InvalidEvidenceError("Invalid quote")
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

    analyze = Mock(side_effect=[error, good_analysis])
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


def test_unavailable_ollama_aborts_without_counting_a_job_failure(monkeypatch):
    failure = Mock()
    timeout = Mock()
    monkeypatch.setattr(batch, "record_failure", failure)
    monkeypatch.setattr(batch, "record_timeout", timeout)
    monkeypatch.setattr(
        batch,
        "analyze_seniority",
        Mock(side_effect=ConnectionError("Ollama down")),
    )

    with patch.object(batch, "Session") as session_class:
        session = session_class.return_value.__enter__.return_value
        session.execute.return_value.all.return_value = [
            (15, "hash", "Engineer", "Description"),
        ]

        with pytest.raises(ConnectionError):
            batch.enrich_pending(limit=1)

    failure.assert_not_called()
    timeout.assert_not_called()


ANALYSIS = SeniorityAnalysis(
    seniority="junior",
    evidence="Junior",
    work_mode="unknown",
    work_mode_evidence=None,
)


def run_batch(monkeypatch, replies):
    jobs = [(job_id, f"hash-{job_id}", "Junior Dev", "Text") for job_id in range(15, 15 + len(replies))]
    mocks = {name: Mock(return_value=1) for name in ("record_failure", "record_timeout", "save_analysis")}
    for name, mock in mocks.items():
        monkeypatch.setattr(batch, name, mock)
    monkeypatch.setattr(batch, "analyze_seniority", Mock(side_effect=replies))

    with patch.object(batch, "Session") as session_class:
        session = session_class.return_value.__enter__.return_value
        session.execute.return_value.all.return_value = jobs
        return batch.enrich_pending(limit=len(jobs)), mocks


def test_single_timeout_defers_job_and_continues(monkeypatch):
    saved, mocks = run_batch(monkeypatch, [ReadTimeout("slow"), ANALYSIS])

    assert saved == 1
    mocks["record_timeout"].assert_called_once_with(15, "hash-15")
    mocks["record_failure"].assert_not_called()
    mocks["save_analysis"].assert_called_once_with(16, "hash-16", ANALYSIS)


def test_two_consecutive_timeouts_defer_both_and_abort(monkeypatch):
    with pytest.raises(ReadTimeout):
        run_batch(monkeypatch, [ANALYSIS, ReadTimeout("a"), ReadTimeout("b"), ANALYSIS])

    mocks = {name: getattr(batch, name) for name in ("record_timeout", "save_analysis", "analyze_seniority")}
    mocks["save_analysis"].assert_called_once_with(15, "hash-15", ANALYSIS)
    assert [c.args for c in mocks["record_timeout"].call_args_list] == [(16, "hash-16"), (17, "hash-17")]
    assert mocks["analyze_seniority"].call_count == 3


def test_invalid_reply_breaks_the_timeout_streak(monkeypatch):
    saved, mocks = run_batch(
        monkeypatch,
        [ReadTimeout("a"), InvalidEvidenceError("bad quote"), ReadTimeout("b"), ANALYSIS],
    )

    assert saved == 1
    assert mocks["record_timeout"].call_count == 2
    mocks["record_failure"].assert_called_once_with(16, "hash-16")