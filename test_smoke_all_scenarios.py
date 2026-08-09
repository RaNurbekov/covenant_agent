"""
Прогоняет process_scenario на ВСЕХ 12 сценариях с универсальным
(намеренно тупым) моком — цель НЕ проверить качество ответов LLM
(для этого нужен реальный ключ и test_run_pipeline.py на одном сценарии
уже это доказал), а поймать структурные баги: падает ли что-то с
исключением, для которого нет try/except, ломается ли classify на
каком-то конкретном документе, зависает ли split_covenant_clauses на
нестандартной формулировке.
"""

import sys
sys.path.insert(0, "src")
import os

import csv, glob, json
from unittest.mock import patch

from pdf_text import extract_pdf_text
from document_classifier import classify_documents
from run_pipeline import process_scenario, find_account_id_for_scenario

ledger_rows = list(csv.DictReader(open("data/master_ledger_2025.csv")))
pdf_files = sorted(glob.glob("/home/claude/documents_full/*.pdf"))
documents = [(os.path.basename(p), extract_pdf_text(p)) for p in pdf_files]
classified = classify_documents(documents)

with open("data/submission_template.json", encoding="utf-8") as f:
    template = json.load(f)


def dumb_spec_llm(prompt: str) -> dict:
    """Намеренно примитивный — всегда 'sum_threshold', лишь бы не упасть
    структурно. Качество ответа тут не тестируем."""
    return {
        "kind": "sum_threshold", "comparator": "<=", "threshold": 1_000_000.00,
        "numerator_description": "какая-то денежная метрика",
        "denominator_description": None, "period": "annual",
        "condition_description": None, "condition_threshold": None, "notes": "",
    }


def dumb_facts_llm(prompt: str) -> dict:
    return {
        "reclassifications": [], "missing_amount_disclosures": [],
        "materiality_thresholds": [], "related_party_kyc": None,
        "fx_rates": [], "irrelevant_documents_note": "",
    }


def dumb_marker_llm(prompt: str, model=None, max_tokens=None) -> dict:
    return {"matching_txn_ids": [], "reasoning": "мок"}


def test_smoke_all_12_scenarios():
    crashed = []
    ok = []

    with patch("llm_marker_finder.call_json", side_effect=dumb_marker_llm):
        for scenario_id, covenants in template["answers"].items():
            account_id = find_account_id_for_scenario(scenario_id, ledger_rows)
            if account_id is None:
                crashed.append((scenario_id, "account_id не найден"))
                continue
            try:
                results = process_scenario(
                    scenario_id=scenario_id, covenant_numbers=list(covenants.keys()),
                    account_id=account_id, classified_docs=classified, ledger_rows=ledger_rows,
                    spec_llm_call=dumb_spec_llm, facts_llm_call=dumb_facts_llm,
                )
                ok.append(scenario_id)
                print(f"{scenario_id}: OK (структурно) — {len(results)} ячеек обработано без краша")
            except Exception as e:
                crashed.append((scenario_id, f"{type(e).__name__}: {e}"))
                print(f"{scenario_id}: КРАШ — {type(e).__name__}: {e}")

    print(f"\nИТОГО: {len(ok)}/12 прошли структурно без краша")
    if crashed:
        print("Упавшие:", crashed)
    assert len(crashed) == 0, f"Структурные сбои на {len(crashed)} сценариях — см. вывод выше"


if __name__ == "__main__":
    test_smoke_all_12_scenarios()
