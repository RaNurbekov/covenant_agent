import sys
import os
sys.path.insert(0, "src")

import glob
from pdf_text import extract_pdf_text
from document_classifier import classify_documents, group_by_scenario


def test_classify_all_200_documents():
    pdf_files = sorted(glob.glob("/home/claude/documents_full/*.pdf"))
    print(f"Обрабатываю {len(pdf_files)} документов...")

    documents = []
    for path in pdf_files:
        text = extract_pdf_text(path)
        documents.append((os.path.basename(path), text))

    classified = classify_documents(documents)
    assert len(classified) == 200

    accounts_found = set()
    for doc in classified.values():
        accounts_found.update(doc.account_ids)
    print(f"Уникальных account_id: {len(accounts_found)}")
    known_accounts = {"ACC-7801", "ACC-7802", "ACC-7803", "ACC-7804", "ACC-7805",
                       "ACC-7806", "ACC-7807", "ACC-7808", "ACC-7809", "ACC-7810",
                       "ACC-7201", "ACC-7204"}
    assert known_accounts <= accounts_found, \
        f"Не все известные account_id найдены: не хватает {known_accounts - accounts_found}"
    # Расширенный паттерн ([A-Z]{2,6}-\d{4}) может безобидно зацепить и другие
    # форматы ID (например 'AR-2025' — кусок от номера отчёта 'AR-2025-0634') —
    # это не мешает работе, поиск сценария всегда идёт по точному совпадению
    # с реальным account_id из реестра, а не по самому факту находки.

    scenario = group_by_scenario(classified, "ACC-7805")
    assert scenario.current_loan_agreement is not None
    assert "Ekibastuz Power Services" in scenario.current_loan_agreement.text
    assert len(scenario.superseded_agreements) >= 1
    assert len(scenario.auditor_notes) >= 1
    print(f"OK P5: договор={scenario.current_loan_agreement.filename}, "
          f"auditor_notes={len(scenario.auditor_notes)}, kyc={len(scenario.kyc_dossiers)}, "
          f"прочих упоминаний={len(scenario.other_docs_mentioning_account)}")

    scenario_p6 = group_by_scenario(classified, "ACC-7806")
    assert len(scenario_p6.superseded_agreements) >= 1
    assert scenario_p6.current_loan_agreement is not None
    assert scenario_p6.current_loan_agreement.filename != scenario_p6.superseded_agreements[0].filename
    print(f"OK P6: действующий={scenario_p6.current_loan_agreement.filename}, "
          f"устаревших={len(scenario_p6.superseded_agreements)}")

    return classified


if __name__ == "__main__":
    test_classify_all_200_documents()
