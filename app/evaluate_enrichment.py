import argparse
from pathlib import Path

from httpx import ConnectTimeout, ReadTimeout
from ollama import ResponseError
from pydantic import BaseModel, ValidationError

from app.enrichment import InvalidEvidenceError, SeniorityAnalysis, analyze_seniority
from app.jobs import MODEL_NAME, PROMPT_VERSION


DEFAULT_CASES = Path(__file__).resolve().parents[1] / "evaluations" / "enrichment.jsonl"


class EvaluationCase(BaseModel):
    id: str
    title: str
    description: str
    expected: SeniorityAnalysis


def quote_matches(actual: str | None, expected: str | None) -> bool:
    if expected is None:
        return actual is None
    return actual is not None and expected.casefold() in actual.casefold()


def evaluate(cases: list[EvaluationCase]) -> bool:
    scores = dict.fromkeys(("seniority", "work_mode", "evidence", "work_mode_evidence", "complete"), 0)
    errors = 0

    for case in cases:
        try:
            actual = analyze_seniority(case.title, case.description)
        except (ValidationError, InvalidEvidenceError, ReadTimeout) as error:
            errors += 1
            print(f"{case.id}: {type(error).__name__}: {error}")
            continue

        expected = case.expected
        checks = {
            "seniority": actual.seniority == expected.seniority,
            "work_mode": actual.work_mode == expected.work_mode,
            "evidence": quote_matches(actual.evidence, expected.evidence),
            "work_mode_evidence": quote_matches(actual.work_mode_evidence, expected.work_mode_evidence),
        }
        checks["complete"] = all(checks.values())
        for field, passed in checks.items():
            scores[field] += int(passed)

        if not checks["complete"]:
            print(f"{case.id}: expected {expected.model_dump_json()}")
            print(f"{case.id}: received {actual.model_dump_json()}")

    print(f"Model: {MODEL_NAME}, prompt: {PROMPT_VERSION}, cases: {len(cases)}")
    for field, count in scores.items():
        print(f"{field}: {count}/{len(cases)}")
    print(f"errors: {errors}")
    return scores["complete"] == len(cases)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate job analysis against labeled cases.")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    args = parser.parse_args()

    try:
        cases = [
            EvaluationCase.model_validate_json(line)
            for line in args.cases.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    except (OSError, ValidationError) as error:
        parser.error(str(error))

    if not cases:
        parser.error("Provide at least one labeled case.")

    try:
        passed = evaluate(cases)
    except (ConnectionError, ConnectTimeout, ResponseError) as error:
        parser.exit(2, f"Ollama evaluation failed: {error}\n")

    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
