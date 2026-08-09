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
        "kind": "ratio", "comparator": ">=", "threshold": 0.28,
        "numerator_description": "Скорректированная EBITDA Заёмщика (выручка минус операционные расходы, "
                                   "с учётом разовых статей по примечаниям аудитора)",
        "denominator_description": "Выручка от основной деятельности",
        "period": "annual", "condition_description": None, "condition_threshold": None, "notes": "",
    }


def fake_facts_llm(prompt: str) -> dict:
    return {
        "reclassifications": [], "missing_amount_disclosures": [],
        "materiality_thresholds": [{
            "applies_to": "adjusted_ebitda",
            "threshold": 300000.00,
            "items": [
                {"description": "Berth silt cleaning", "amount": 251338.94},
                {"description": "Demurrage dispute arbitration", "amount": 342905.28},
                {"description": "Flood remediation", "amount": 481247.63},
            ],
        }],
        "related_party_kyc": None, "fx_rates": [], "irrelevant_documents_note": "",
    }


def fake_marker_llm(prompt: str, model=None, max_tokens=None) -> dict:
    prompt_lower = prompt.lower()
    if "не рибейт" in prompt_lower:
        return {"matching_txn_ids": ["TXN-P4-0043"], "reasoning": "sales settlement"}
    if "не проценты" in prompt_lower:
        return {"matching_txn_ids": ["TXN-P4-0054"], "reasoning": "servicing and operating costs"}
    if "выручка от основной деятельности" in prompt_lower:
        return {"matching_txn_ids": ["TXN-P4-0043"], "reasoning": "sales settlement"}
    return {"matching_txn_ids": [], "reasoning": "мок"}


def test_p4_61_adjusted_ebitda_ratio():
    account_id = find_account_id_for_scenario("P4", ledger_rows)
    with patch("llm_marker_finder.call_json", side_effect=fake_marker_llm):
        results = process_scenario(
            scenario_id="P4", covenant_numbers=["6.1"],
            account_id=account_id, classified_docs=classified, ledger_rows=ledger_rows,
            spec_llm_call=fake_spec_llm, facts_llm_call=fake_facts_llm,
        )
    print("6.1:", results["6.1"])
    assert results["6.1"].actual == Decimal("0.33"), f"ожидалось 0.33, получили {results['6.1'].actual}"
    assert results["6.1"].status == "COMPLIANT"
    print("OK: P4 6.1 (Adjusted EBITDA/Revenue) теперь считается правильно — "
          "0.33 COMPLIANT, точно как в ground_truth")


if __name__ == "__main__":
    test_p4_61_adjusted_ebitda_ratio()
