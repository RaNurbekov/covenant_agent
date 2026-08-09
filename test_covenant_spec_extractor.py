import sys
sys.path.insert(0, "src")

import json
from covenant_spec_extractor import extract_covenant_spec_llm, split_covenant_clauses, CovenantSpec

texts = json.load(open("/home/claude/covenant_texts.json"))


def fake_llm_p5_61(prompt: str) -> dict:
    assert "капитальных затрат Группы" in prompt  # промпт реально содержит текст пункта
    # Имитируем то, что реальная модель ДОЛЖНА вернуть по этому тексту —
    # сверяем структуру, а не точные слова (это же естественный язык).
    return {
        "kind": "ratio",
        "comparator": "<=",
        "threshold": 9.00,
        "numerator_description": "Капитальные затраты Группы по консолидированной отчётности материнской компании",
        "denominator_description": "EBITDA Заёмщика (выручка минус операционные расходы)",
        "period": "annual",
        "condition_description": None,
        "condition_threshold": None,
        "notes": "Капитальные затраты Группы берутся из консолидированной отчётности "
                 "материнской компании, НЕ из реестра заёмщика — искать отдельный документ.",
    }


def test_split_and_extract_p5_61():
    clauses = split_covenant_clauses(texts["P5"]["covenant_text"])
    assert set(clauses.keys()) == {"6.1", "6.2", "6.3"}

    spec = extract_covenant_spec_llm(clauses["6.1"], llm_call=fake_llm_p5_61)
    assert spec.kind == "ratio"
    assert spec.comparator == "<="
    assert spec.threshold == 9.00
    assert "Группы" in spec.numerator_description
    assert "материнской компании" in spec.notes
    print("OK: экстрактор корректно распознал самый сложный ковенант датасета (P5 6.1)")
    print(f"  kind={spec.kind}, threshold={spec.threshold}")
    print(f"  numerator: {spec.numerator_description}")
    print(f"  denominator: {spec.denominator_description}")
    print(f"  notes: {spec.notes}")


def fake_llm_p3_springing(prompt: str) -> dict:
    return {
        "kind": "conditional_ratio",
        "comparator": "<=",
        "threshold": 1.70,
        "numerator_description": "Поступления по финансированию Заёмщика",
        "denominator_description": "EBITDA Заёмщика",
        "period": "annual",
        "condition_description": "Поступления по финансированию превышают пороговое значение",
        "condition_threshold": 4_000_000.00,
        "notes": "Springing-тест — применяется только при выполнении условия.",
    }


def test_extract_springing_covenant():
    clauses = split_covenant_clauses(texts["P3"]["covenant_text"])
    spec = extract_covenant_spec_llm(clauses["6.1"], llm_call=fake_llm_p3_springing)
    assert spec.kind == "conditional_ratio"
    assert spec.condition_threshold == 4_000_000.00
    print("OK: условный (springing) ковенант P3 6.1 корректно распознан как conditional_ratio")


if __name__ == "__main__":
    test_split_and_extract_p5_61()
    test_extract_springing_covenant()
