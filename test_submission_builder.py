import sys
sys.path.insert(0, "src")

from decimal import Decimal
from submission_builder import (
    CellResult, build_submission, validate_against_template_structure, SubmissionBuildError,
)


def test_build_full_submission():
    # Симулируем результаты, как их выдал бы covenant_engine (35 заполненных
    # + 1 намеренно пропущенная, как P4/6.3 в реальном прогоне).
    results = {
        ("P1", "6.1"): CellResult("BREACH", Decimal("0.46"), None),
        ("P1", "6.2"): CellResult("BREACH", Decimal("6842117.53"), None),
        ("P1", "6.3"): CellResult("COMPLIANT", Decimal("283664.18"), None),
        # ... (в реальном прогоне здесь все 35 актуальных ячеек)
        ("P4", "6.1"): CellResult("COMPLIANT", Decimal("0.33"), None),
        ("P4", "6.2"): CellResult("COMPLIANT", Decimal("1652704.31"), None),
        # P4/6.3 намеренно НЕ добавлена — имитируем нерешённую ячейку
    }

    output = build_submission(
        template_path="data/submission_template.json",
        results=results,
        team="test-team", contact_email="test@example.com", model="claude-haiku-4-5-20251001",
        output_path="submission_test.json",
    )

    assert output["answers"]["P1"]["6.1"]["status"] == "BREACH"
    assert output["answers"]["P1"]["6.1"]["actual"] == 0.46
    assert output["answers"]["P4"]["6.3"]["status"] is None  # осталась null, не пропала
    assert "6.3" in output["answers"]["P4"]  # ключ на месте, просто пустой
    print("OK: submission.json собран корректно, незаполненные ячейки остаются null, не пропадают")


def test_extra_scenario_rejected():
    """Если бы движок вернул scenario_id, которого нет в шаблоне (баг), —
    сборщик должен явно упасть, а не тихо создать лишний ключ."""
    bad_results = {("P999-NOT-IN-TEMPLATE", "6.1"): CellResult("BREACH", Decimal("1"), None)}
    try:
        build_submission(
            template_path="data/submission_template.json", results=bad_results,
            team="t", contact_email="e", model="m", output_path="submission_bad.json",
        )
        raise AssertionError("должен был упасть")
    except SubmissionBuildError as e:
        print("OK: лишний scenario_id корректно отклонён:", e)


def test_validate_structure_matches_template():
    validate_against_template_structure("submission_test.json", "data/submission_template.json")


def test_validate_catches_corrupted_status():
    import json
    with open("submission_test.json", encoding="utf-8") as f:
        data = json.load(f)
    data["answers"]["P1"]["6.1"]["status"] = "МАYBE"  # невалидный статус
    with open("submission_corrupted.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    try:
        validate_against_template_structure("submission_corrupted.json", "data/submission_template.json")
        raise AssertionError("должен был упасть")
    except SubmissionBuildError as e:
        print("OK: невалидный status пойман до отправки:", e)


if __name__ == "__main__":
    test_build_full_submission()
    test_extra_scenario_rejected()
    test_validate_structure_matches_template()
    test_validate_catches_corrupted_status()
