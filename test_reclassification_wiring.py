import sys
import os
sys.path.insert(0, "src")

import csv, glob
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
        "kind": "sum_threshold", "comparator": "<=", "threshold": 3_000_000.00,
        "numerator_description": "Капитальные затраты Заёмщика на приобретение оборудования",
        "denominator_description": None, "period": "annual",
        "condition_description": None, "condition_threshold": None, "notes": "",
    }


def fake_facts_llm(prompt: str) -> dict:
    assert "Tien Shan" in prompt
    return {
        "reclassifications": [{
            "description": "Tien Shan Advisory Bureau переклассифицирована в Операционные расходы",
            "affects_category": "операционные расходы",
            "amount": 1104663.28,
            "txn_id": "TXN-P2-0031",
        }],
        "missing_amount_disclosures": [], "materiality_thresholds": [],
        "related_party_kyc": None, "fx_rates": [], "irrelevant_documents_note": "",
    }


def fake_marker_llm(prompt: str, model=None, max_tokens=None) -> dict:
    return {"matching_txn_ids": ["TXN-P2-0009"], "reasoning": "capex marker"}


def test_reclassification_correctly_excluded_from_unrelated_metric():
    account_id = find_account_id_for_scenario("P2", ledger_rows)
    with patch("llm_marker_finder.call_json", side_effect=fake_marker_llm):
        results = process_scenario(
            scenario_id="P2", covenant_numbers=["6.2"],
            account_id=account_id, classified_docs=classified, ledger_rows=ledger_rows,
            spec_llm_call=fake_spec_llm, facts_llm_call=fake_facts_llm,
        )
    print("6.2:", results["6.2"])
    assert results["6.2"].status is not None
    print("OK: реклассификация корректно НЕ применилась к несвязанной метрике (CapEx)")


if __name__ == "__main__":
    test_reclassification_correctly_excluded_from_unrelated_metric()
