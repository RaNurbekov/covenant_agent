import sys
sys.path.insert(0, "src")
import os

import csv, glob
from decimal import Decimal
from unittest.mock import patch

from pdf_text import extract_pdf_text
from document_classifier import classify_documents
from run_pipeline import process_scenario, find_account_id_for_scenario

ledger_rows = list(csv.DictReader(open("data/master_ledger_2025.csv")))
pdf_files = sorted(glob.glob("/home/claude/documents_full/*.pdf"))
documents = [(os.path.basename(p), extract_pdf_text(p)) for p in pdf_files]
classified = classify_documents(documents)


def fake_spec_llm(prompt: str) -> dict:
    return {
        "kind": "sum_threshold", "comparator": "<=", "threshold": 500_000.00,
        "numerator_components": ["Платежи связанным сторонам за период"],
        "denominator_components": None, "period": "annual",
        "condition_description": None, "condition_threshold": None, "notes": "",
    }


def fake_facts_llm_with_generic_reclassification(prompt: str) -> dict:
    return {
        "reclassifications": [{
            "description": "Страховая премия Заемщика за период переклассифицирована",
            "affects_category": "страховые расходы заемщика за период на сумму",
            "amount": 9_000_000.00,
            "txn_id": "TXN-DECOY-9999",
        }],
        "missing_amount_disclosures": [], "materiality_thresholds": [],
        "related_party_kyc": None, "fx_rates": [], "irrelevant_documents_note": "",
    }


def fake_marker_llm(prompt: str, model=None, max_tokens=None) -> dict:
    return {"matching_txn_ids": ["TXN-B4-0009"], "reasoning": "Management retainer fee"}


def test_generic_words_do_not_cause_false_reclassification_match():
    account_id = find_account_id_for_scenario("B4", ledger_rows)
    with patch("llm_marker_finder.call_json", side_effect=fake_marker_llm):
        results = process_scenario(
            scenario_id="B4", covenant_numbers=["6.3"],
            account_id=account_id, classified_docs=classified, ledger_rows=ledger_rows,
            spec_llm_call=fake_spec_llm, facts_llm_call=fake_facts_llm_with_generic_reclassification,
        )
    print("6.3:", results["6.3"])
    assert results["6.3"].actual == Decimal("303949.09"), \
        f"ложное совпадение по общим словам просочилось: {results['6.3'].actual}"
    print("OK: реклассификация про страхование (общие слова 'заемщика/период/сумма') "
          "корректно НЕ примешалась к несвязанной метрике 'платежи связанным сторонам'")


if __name__ == "__main__":
    test_generic_words_do_not_cause_false_reclassification_match()
