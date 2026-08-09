"""
Запускать локально с export/set ANTHROPIC_API_KEY=sk-ant-...

Прогоняет ВСЕ сценарии из submission_template.json через полный пайплайн
(document_classifier -> covenant_spec_extractor -> hidden_facts_scanner ->
llm_marker_finder -> generic_compute -> submission_builder) РЕАЛЬНЫМИ
вызовами LLM — без единого хардкода по конкретным сценариям.

Это главная проверка перед 9 августа: если пайплайн даёт хороший процент
совпадений с ground_truth.json ЗДЕСЬ (на данных, которые он "не видел"
в смысле кода — только через LLM), есть основания полагать, что он
справится и с приватным датасетом.
"""

import sys
sys.path.insert(0, "src")

import csv
import glob
import os
import json
import time
from decimal import Decimal

from pdf_text import extract_pdf_text
from document_classifier import classify_documents
from run_pipeline import process_scenario, find_account_id_for_scenario, PipelineError
from submission_builder import build_submission, validate_against_template_structure, CellResult
from llm_client import check_llm_configured, LLMNotConfiguredError


def main() -> None:
    try:
        check_llm_configured()
    except LLMNotConfiguredError as e:
        print(f"ОШИБКА ОКРУЖЕНИЯ: {e}")
        return

    print("Загружаю документы...")
    pdf_files = sorted(glob.glob("documents/*.pdf"))  # см. README: положи сюда documents/ из датасета
    if not pdf_files:
        print("Не найдено PDF в ./documents/ — распакуй туда папку documents/ из датасета конкурса")
        return

    t0 = time.time()
    documents = []
    for path in pdf_files:
        text = extract_pdf_text(path)
        documents.append((os.path.basename(path), text))
    print(f"Извлечено {len(documents)} документов за {time.time()-t0:.1f}с")

    classified = classify_documents(documents)
    ledger_rows = list(csv.DictReader(open("data/master_ledger_2025.csv")))

    with open("data/submission_template.json", encoding="utf-8") as f:
        template = json.load(f)

    all_results: dict[tuple[str, str], CellResult] = {}
    try:
        with open("data/ground_truth.json", encoding="utf-8") as f:
            ground_truth = json.load(f)["scenarios"]
        print("Найден data/ground_truth.json — буду сверять результаты для справки "
              "(на приватном датасете такого файла не будет, и это нормально).")
    except FileNotFoundError:
        ground_truth = {}

    for scenario_id, covenants in template["answers"].items():
        print(f"\n=== {scenario_id} ===")
        account_id = find_account_id_for_scenario(scenario_id, ledger_rows)
        if account_id is None:
            print(f"  Не найден account_id для {scenario_id} в реестре — пропускаю")
            for cov_num in covenants:
                all_results[(scenario_id, cov_num)] = CellResult(None, None, None)
            continue

        try:
            results = process_scenario(
                scenario_id=scenario_id, covenant_numbers=list(covenants.keys()),
                account_id=account_id, classified_docs=classified, ledger_rows=ledger_rows,
            )
        except Exception as e:
            # Намеренно широкий except: сценариев 12+ на приватном датасете
            # может быть больше, окно 3 часа — потеря ВСЕГО прогона из-за
            # одного сбойного сценария недопустима. PipelineError — ожидаемые
            # случаи (нет договора и т.п.), остальное — тоже не должно ронять
            # оставшиеся сценарии, просто эта ячейка останется null.
            print(f"  ОШИБКА пайплайна ({type(e).__name__}): {e}")
            results = {cov_num: CellResult(None, None, None) for cov_num in covenants}

        for cov_num, result in results.items():
            all_results[(scenario_id, cov_num)] = result
            gt_cell = ground_truth.get(scenario_id, {}).get("covenants", {}).get(cov_num)
            marker = ""
            if gt_cell is not None and result.actual is not None:
                exp_actual = Decimal(str(gt_cell["actual"]))
                marker = "OK" if (result.status == gt_cell["status"] and
                                   abs(result.actual - exp_actual) < Decimal("0.01")) else "MISMATCH"
            print(f"  {cov_num}: status={result.status} actual={result.actual} [{marker}]")

    build_submission(
        template_path="data/submission_template.json",
        results=all_results,
        team="Rashid", contact_email="nurbekovrashideducation@gmail.com",
        model="claude-haiku-4-5-20251001",
        output_path="submission.json",
    )
    validate_against_template_structure("submission.json", "data/submission_template.json")
    print("\nГотово: submission.json")


if __name__ == "__main__":
    main()
