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
        "kind": "sum_threshold", "comparator": "<=", "threshold": 260_000.00,
        "numerator_components": ["Платежи связанным сторонам"],
        "denominator_components": None, "period": "annual",
        "condition_description": None, "condition_threshold": None, "notes": "",
    }


def fake_facts_llm_with_bogus_reclassification(prompt: str) -> dict:
    return {
        "reclassifications": [{
            "description": "Платёж Sarybel Capital LLP переклассифицирован как связанная сторона",
            "affects_category": "платежи связанным сторонам",
            "amount": 273418.66,
            "txn_id": "TXN-P5-0004",
        }],
        "missing_amount_disclosures": [], "materiality_thresholds": [],
        "related_party_kyc": None, "fx_rates": [], "irrelevant_documents_note": "",
    }


def fake_marker_llm(prompt: str, model=None, max_tokens=None) -> dict:
    return {"matching_txn_ids": ["TXN-P5-0004"], "reasoning": "Sarybel Capital LLP"}


def test_no_double_counting_when_reclassification_matches_same_txn():
    account_id = find_account_id_for_scenario("P5", ledger_rows)
    with patch("llm_marker_finder.call_json", side_effect=fake_marker_llm):
        results = process_scenario(
            scenario_id="P5", covenant_numbers=["6.3"],
            account_id=account_id, classified_docs=classified, ledger_rows=ledger_rows,
            spec_llm_call=fake_spec_llm, facts_llm_call=fake_facts_llm_with_bogus_reclassification,
        )
    print("6.3:", results["6.3"])
    assert results["6.3"].actual == Decimal("273418.66"), \
        f"ожидалось 273418.66 (без задвоения), получили {results['6.3'].actual}"
    print("OK: транзакция, найденная и обычным поиском, и 'реклассификацией' "
          "с тем же txn_id, считается ОДИН раз, не дважды")


if __name__ == "__main__":
    test_no_double_counting_when_reclassification_matches_same_txn()
