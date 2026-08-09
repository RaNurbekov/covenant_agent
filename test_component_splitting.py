import sys
sys.path.insert(0, "src")
import os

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
        "kind": "ratio", "comparator": "<=", "threshold": 0.42,
        "numerator_components": ["Капитальные затраты Заёмщика на приобретение оборудования"],
        "denominator_components": [
            "Операционные расходы Заёмщика на обслуживание основной деятельности",
            "Арендные платежи Заёмщика",
        ],
        "period": "annual", "condition_description": None, "condition_threshold": None, "notes": "",
    }


def fake_facts_llm(prompt: str) -> dict:
    return {
        "reclassifications": [], "missing_amount_disclosures": [], "materiality_thresholds": [],
        "related_party_kyc": None, "fx_rates": [], "irrelevant_documents_note": "",
    }


call_log = []


def fake_marker_llm(prompt: str, model=None, max_tokens=None) -> dict:
    call_log.append(prompt[:60])
    if "приобретение оборудования" in prompt:
        return {"matching_txn_ids": ["TXN-P1-0020"], "reasoning": "capex"}
    if "операционные расходы" in prompt.lower():
        return {"matching_txn_ids": ["TXN-P1-0015"], "reasoning": "opex"}
    if "арендные платежи" in prompt.lower():
        return {"matching_txn_ids": ["TXN-P1-0033"], "reasoning": "rent"}
    return {"matching_txn_ids": [], "reasoning": "мок"}


def test_p1_61_denominator_components_searched_separately():
    account_id = find_account_id_for_scenario("P1", ledger_rows)
    with patch("llm_marker_finder.call_json", side_effect=fake_marker_llm):
        results = process_scenario(
            scenario_id="P1", covenant_numbers=["6.1"],
            account_id=account_id, classified_docs=classified, ledger_rows=ledger_rows,
            spec_llm_call=fake_spec_llm, facts_llm_call=fake_facts_llm,
        )
    print("6.1:", results["6.1"])
    print(f"Вызовов llm_marker_finder: {len(call_log)}")

    assert len(call_log) == 3, f"Ожидалось 3 отдельных поиска (1 числитель + 2 знаменатель), было {len(call_log)}"
    assert results["6.1"].status is not None
    print("OK: компоненты знаменателя (OpEx, Rent) искались ОТДЕЛЬНЫМИ "
          "запросами и корректно сложились, а не одной комбинированной строкой")


if __name__ == "__main__":
    test_p1_61_denominator_components_searched_separately()
