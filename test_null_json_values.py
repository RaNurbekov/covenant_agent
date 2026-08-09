import sys
sys.path.insert(0, "src")

from covenant_spec_extractor import extract_covenant_spec_llm
from hidden_facts_scanner import scan_hidden_facts


def fake_spec_llm_null_threshold(prompt: str) -> dict:
    return {
        "kind": "sum_threshold", "comparator": "<=", "threshold": None,
        "numerator_components": ["Платежи связанным сторонам"],
        "denominator_components": None, "period": "annual",
        "condition_description": None, "condition_threshold": None, "notes": "",
    }


def test_null_threshold_does_not_crash():
    spec = extract_covenant_spec_llm("текст пункта", llm_call=fake_spec_llm_null_threshold)
    assert spec.threshold == 0.0, f"ожидался 0.0 при threshold=null, получили {spec.threshold}"
    print("OK: threshold=null в ответе LLM больше не роняет float(None) — "
          "используется 0.0, не крашится")


def fake_facts_llm_null_ownership(prompt: str) -> dict:
    return {
        "reclassifications": [], "missing_amount_disclosures": [],
        "materiality_thresholds": [],
        "related_party_kyc": {
            "threshold_pct": 30.0,
            "entities": [
                {"name": "Known Holdings LLP", "ownership_pct": 45.0},
                {"name": "Unclear Entity LLP", "ownership_pct": None},
            ],
        },
        "fx_rates": [], "irrelevant_documents_note": "",
    }


def test_null_ownership_pct_does_not_crash():
    result = scan_hidden_facts(
        account_id="ACC-9999", company="Test Co",
        metrics_needed=["платежи связанным сторонам"],
        supporting_documents=[("kyc.pdf", "текст досье")],
        llm_call=fake_facts_llm_null_ownership,
    )
    assert result.related_party_kyc is not None
    entities = result.related_party_kyc["entities"]
    assert len(entities) == 2
    print("OK: scan_hidden_facts не падает на ownership_pct=null — сам разбор JSON "
          "проходит, а сравнение с порогом (в run_pipeline.py) теперь тоже защищено "
          "через (e.get('ownership_pct') or 0)")


def test_null_kind_falls_back_to_other():
    def fake_llm(prompt):
        return {
            "kind": None, "comparator": None, "threshold": None,
            "numerator_components": [], "denominator_components": None,
            "period": "annual", "condition_description": None,
            "condition_threshold": None, "notes": "",
        }
    spec = extract_covenant_spec_llm("текст", llm_call=fake_llm)
    assert spec.kind == "other"
    assert spec.comparator == "<="
    print("OK: kind=null и comparator=null корректно откатываются к безопасным "
          "значениям по умолчанию вместо None")


if __name__ == "__main__":
    test_null_threshold_does_not_crash()
    test_null_ownership_pct_does_not_crash()
    test_null_kind_falls_back_to_other()
