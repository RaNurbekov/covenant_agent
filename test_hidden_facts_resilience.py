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
        "kind": "sum_threshold", "comparator": "<=", "threshold": 400_000.00,
        "numerator_description": "Платежи связанным сторонам",
        "denominator_description": None, "period": "annual",
        "condition_description": None, "condition_threshold": None, "notes": "",
    }


def broken_facts_llm(prompt: str) -> dict:
    raise ValueError("LLM вернула не-JSON ответ: '```json\\n{...обрезано на середине")


def fake_marker_llm(prompt: str, model=None, max_tokens=None) -> dict:
    return {"matching_txn_ids": [], "reasoning": "мок"}


def test_broken_hidden_facts_does_not_crash_scenario():
    account_id = find_account_id_for_scenario("P3", ledger_rows)
    with patch("llm_marker_finder.call_json", side_effect=fake_marker_llm):
        results = process_scenario(
            scenario_id="P3", covenant_numbers=["6.3"],
            account_id=account_id, classified_docs=classified, ledger_rows=ledger_rows,
            spec_llm_call=fake_spec_llm, facts_llm_call=broken_facts_llm,
        )
    assert "6.3" in results
    print("OK: сбой scan_hidden_facts (оборванный JSON, как на P3) НЕ уронил "
          f"process_scenario. Результат: {results['6.3']}")


if __name__ == "__main__":
    test_broken_hidden_facts_does_not_crash_scenario()
