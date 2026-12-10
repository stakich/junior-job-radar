import subprocess
import sys

import pytest

import app.refresh_jobs as refresh


def run_main(monkeypatch, failing_boards, boards):
    calls = []
    enriched = []

    def fake_run(command, check):
        calls.append(command[-1])
        return subprocess.CompletedProcess(command, 1 if command[-1] in failing_boards else 0)

    monkeypatch.setattr(refresh.subprocess, "run", fake_run)
    monkeypatch.setattr(refresh, "enrich_pending", lambda limit: enriched.append(limit))
    monkeypatch.setattr(sys, "argv", ["refresh_jobs", *boards, "--limit", "5"])

    try:
        refresh.main()
        error = None
    except SystemExit as exit_error:
        error = exit_error

    return calls, enriched, error


def test_partial_board_failure_still_enriches_and_reports_failure(monkeypatch):
    calls, enriched, error = run_main(monkeypatch, {"bad"}, ["bad", "good"])

    assert calls == ["bad", "good"]
    assert enriched == [5]
    assert "bad" in str(error.code)


def test_all_boards_failing_skips_enrichment(monkeypatch):
    calls, enriched, error = run_main(monkeypatch, {"a", "b"}, ["a", "b"])

    assert calls == ["a", "b"]
    assert enriched == []
    assert error is not None


def test_all_boards_succeeding_enriches_without_error(monkeypatch):
    _, enriched, error = run_main(monkeypatch, set(), ["a"])

    assert enriched == [5]
    assert error is None


@pytest.mark.parametrize("limit", ["0", "101"])
def test_limit_out_of_range_is_rejected(monkeypatch, limit):
    monkeypatch.setattr(sys, "argv", ["refresh_jobs", "a", "--limit", limit])
    monkeypatch.setattr(refresh.subprocess, "run", lambda *a, **k: pytest.fail("ran a board"))

    with pytest.raises(SystemExit):
        refresh.main()


def test_each_source_runs_its_own_sync_module(monkeypatch):
    commands = []
    monkeypatch.setattr(
        refresh.subprocess, "run",
        lambda command, check: commands.append(command[-2:]) or subprocess.CompletedProcess(command, 0),
    )
    monkeypatch.setattr(refresh, "enrich_pending", lambda limit: None)
    monkeypatch.setattr(sys, "argv", ["refresh_jobs", "conga", "smartrecruiters:BoschGroup"])

    refresh.main()

    assert commands == [
        ["app.sync_greenhouse", "conga"],
        ["app.sync_smartrecruiters", "BoschGroup"],
    ]


def test_unknown_source_is_rejected_before_any_sync(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["refresh_jobs", "conga", "lever:acme"])
    monkeypatch.setattr(refresh.subprocess, "run", lambda *a, **k: pytest.fail("ran a board"))

    with pytest.raises(SystemExit):
        refresh.main()
