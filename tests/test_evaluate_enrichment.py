from app import evaluate_enrichment as benchmark


def test_dataset_covers_all_labels_and_marked_quotes_exist():
    cases = [
        benchmark.EvaluationCase.model_validate_json(line)
        for line in benchmark.DEFAULT_CASES.read_text(encoding="utf-8").splitlines()
    ]

    assert len({case.id for case in cases}) == len(cases)
    assert {case.expected.seniority for case in cases} == {
        "intern", "junior", "both", "mid", "senior", "other", "unknown",
    }
    for case in cases:
        for quote in (case.expected.evidence, case.expected.work_mode_evidence):
            assert quote is None or quote in case.title or quote in case.description


def test_scores_a_longer_quote_and_reports_incorrect_label(monkeypatch, capsys):
    case = benchmark.EvaluationCase(
        id="intern",
        title="QA Intern",
        description="Hybrid office.",
        expected={
            "seniority": "intern",
            "evidence": "Intern",
            "work_mode": "hybrid",
            "work_mode_evidence": "Hybrid",
        },
    )
    actual = case.expected.model_copy(
        update={"evidence": "QA Intern", "work_mode": "remote"}
    )
    monkeypatch.setattr(benchmark, "analyze_seniority", lambda *args: actual)

    assert benchmark.evaluate([case]) is False
    output = capsys.readouterr().out
    assert "evidence: 1/1" in output
    assert "work_mode: 0/1" in output
    assert "complete: 0/1" in output