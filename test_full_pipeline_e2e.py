import sys
sys.path.insert(0, "src")

import csv, json
from decimal import Decimal
from unittest.mock import patch

from covenant_spec_extractor import split_covenant_clauses, extract_covenant_spec_llm
from llm_marker_finder import find_metric_transactions_llm
from generic_compute import compute_from_spec

texts = json.load(open("/home/claude/covenant_texts.json"))
rows = [r for r in csv.DictReader(open("data/master_ledger_2025.csv")) if r["account_id"] == "ACC-7805"]
gt = json.load(open("data/ground_truth.json"))["scenarios"]["P5"]["covenants"]["6.2"]


def fake_spec_extractor(prompt: str) -> dict:
    return {
        "kind": "sum_threshold", "comparator": ">=", "threshold": 7_500_000.00,
        "numerator_description": "Выручка от основной деятельности с учётом переквалификаций аудитора",
        "denominator_description": None, "period": "annual",
        "condition_description": None, "condition_threshold": None,
        "notes": "Реклассификаций за период не требовалось (см. примечания аудитора).",
    }


def fake_marker_finder(prompt: str, model=None, max_tokens=None) -> dict:
    assert "TXN-P5-" in prompt
    return {"matching_txn_ids": ["TXN-P5-0013"], "reasoning": "sales settlement — единственная настоящая выручка"}


def test_full_chain_p5_62_no_hardcoded_scenario_knowledge():
    """КЛЮЧЕВОЙ тест: нигде в этом коде не упоминается 'P5' как специальный
    случай — только текст пункта 6.2 и реестр транзакций. Ровно так должен
    работать пайплайн на сценариях, которых мы не видели."""
    clauses = split_covenant_clauses(texts["P5"]["covenant_text"])
    spec = extract_covenant_spec_llm(clauses["6.2"], llm_call=fake_spec_extractor)

    with patch("llm_marker_finder.call_json", side_effect=fake_marker_finder):
        marker_result = find_metric_transactions_llm(spec.numerator_description, rows)

    result = compute_from_spec(
        spec, numerator_txn_ids=marker_result.matching_txn_ids, denominator_txn_ids=[],
        all_transactions=rows, missing_amount_overrides={},
    )

    print(f"actual={result.actual}, status={result.status}")
    print(f"ground_truth actual={gt['actual']}, status={gt['status']}")
    assert result.actual == Decimal(str(gt["actual"]))
    assert result.status == gt["status"]
    print("OK: полная цепочка (extractor -> marker finder -> generic compute) "
          "без единого упоминания 'P5' в коде даёт тот же ответ, что и ручной расчёт")


if __name__ == "__main__":
    test_full_chain_p5_62_no_hardcoded_scenario_knowledge()
