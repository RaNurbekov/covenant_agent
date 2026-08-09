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


def fake_facts_llm(prompt: str) -> dict:
    return {
        "reclassifications": [], "missing_amount_disclosures": [], "materiality_thresholds": [],
        "related_party_kyc": None, "fx_rates": [], "irrelevant_documents_note": "",
    }


def fake_spec_llm_b1(prompt: str) -> dict:
    return {
        "kind": "max_of_threshold", "comparator": "<=", "threshold": 1_500_000.00,
        "numerator_components": ["Заработная плата операционного персонала", "Коммунальные расходы"],
        "denominator_components": None, "period": "annual",
        "condition_description": None, "condition_threshold": None, "notes": "",
    }


def fake_marker_llm_b1(prompt: str, model=None, max_tokens=None) -> dict:
    if "заработная плата" in prompt.lower():
        return {"matching_txn_ids": ["TXN-B1-0004"], "reasoning": "payroll"}
    if "коммунальные" in prompt.lower():
        return {"matching_txn_ids": [], "reasoning": "нет чистой строки utilities у B1"}
    return {"matching_txn_ids": [], "reasoning": "мок"}


def test_b1_62_max_of_threshold():
    account_id = find_account_id_for_scenario("B1", ledger_rows)
    with patch("llm_marker_finder.call_json", side_effect=fake_marker_llm_b1):
        results = process_scenario(
            scenario_id="B1", covenant_numbers=["6.2"],
            account_id=account_id, classified_docs=classified, ledger_rows=ledger_rows,
            spec_llm_call=fake_spec_llm_b1, facts_llm_call=fake_facts_llm,
        )
    print("B1 6.2:", results["6.2"])
    assert results["6.2"].status is not None
    assert results["6.2"].actual == Decimal("1284663.42")
    assert results["6.2"].status == "COMPLIANT"
    print("OK: max_of_threshold больше не даёт null — MAX(payroll, utilities) посчитан верно")


def fake_spec_llm_p10(prompt: str) -> dict:
    return {
        "kind": "diff_threshold", "comparator": ">=", "threshold": 5_000_000.00,
        "numerator_components": ["Выручка от основной деятельности"],
        "denominator_components": None,
        "subtrahend_components": ["Заработная плата персонала", "Налоговые платежи"],
        "period": "annual", "condition_description": None, "condition_threshold": None, "notes": "",
    }


def fake_marker_llm_p10(prompt: str, model=None, max_tokens=None) -> dict:
    if "выручка" in prompt.lower():
        return {"matching_txn_ids": ["TXN-P10-0055"], "reasoning": "revenue"}
    if "заработная плата" in prompt.lower():
        return {"matching_txn_ids": ["TXN-P10-0020"], "reasoning": "payroll"}
    if "налоговые" in prompt.lower():
        return {"matching_txn_ids": ["TXN-P10-0063"], "reasoning": "taxes"}
    return {"matching_txn_ids": [], "reasoning": "мок"}


def test_p10_62_diff_threshold():
    account_id = find_account_id_for_scenario("P10", ledger_rows)
    with patch("llm_marker_finder.call_json", side_effect=fake_marker_llm_p10):
        results = process_scenario(
            scenario_id="P10", covenant_numbers=["6.2"],
            account_id=account_id, classified_docs=classified, ledger_rows=ledger_rows,
            spec_llm_call=fake_spec_llm_p10, facts_llm_call=fake_facts_llm,
        )
    print("P10 6.2:", results["6.2"])
    # Revenue(7204882.16) - MAX(Payroll=1204118.53, Taxes=882447.19) = 7204882.16-1204118.53
    expected = Decimal("7204882.16") - Decimal("1204118.53")
    assert results["6.2"].actual == expected, f"ожидалось {expected}, получили {results['6.2'].actual}"
    assert results["6.2"].status == "COMPLIANT"  # 6000763.63 >= 5000000
    print(f"OK: diff_threshold посчитан точно — Revenue - MAX(payroll={1204118.53}, taxes={882447.19}) = {expected}")


if __name__ == "__main__":
    test_b1_62_max_of_threshold()
    test_p10_62_diff_threshold()
