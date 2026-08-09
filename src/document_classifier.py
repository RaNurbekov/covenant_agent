"""
Классификация документов по account_id и типу: для каждого файла
определяет, какому заёмщику он относится и что это за документ
(действующий договор / устаревшая редакция / примечания аудитора /
KYC-досье / прочее). Работает для произвольной папки документов —
run_pipeline.py вызывает это на любом входном наборе, без привязки
к конкретным заёмщикам.
"""

from __future__ import annotations
import re
from dataclasses import dataclass, field
from pathlib import Path


SIGNALS = {
    # Документы датасета встречаются как на русском, так и на английском —
    # каждый сигнал ищет оба варианта формулировки. Без английских паттернов
    # англоязычный договор не будет распознан, и сценарий останется без
    # действующего договора.
    "loan_agreement": re.compile(
        r"Финансовые ковенанты|ДОГОВОР БАНКОВСКОГО ЗАЙМА|"
        r"Financial Covenants|BANK LOAN AGREEMENT|LOAN AGREEMENT"
    ),
    "superseded": re.compile(
        r"НЕДЕЙСТВУЮЩАЯ РЕДАКЦИЯ|НЕ ПРИМЕНЯЕТСЯ|Заменена и изложена|"
        r"SUPERSEDED|NOT IN EFFECT|REPLACED BY|PRIOR VERSION"
    ),
    "auditor_notes": re.compile(
        r"ДОПОЛНЕНИЕ О СОБЛЮДЕНИИ КОВЕНАНТОВ|Корректировки EBITDA|Примечания к финансовой отчётности|"
        r"COVENANT COMPLIANCE ADDENDUM|EBITDA Adjustments|Notes to (the )?Financial Statements"
    ),
    "kyc_dossier": re.compile(
        r"Досье.KYC|Знай своего клиента|Бенефициарное владение|"
        r"KYC Dossier|Know Your Customer|Beneficial Ownership"
    ),
}
ACCOUNT_ID_PATTERN = re.compile(r"\b[A-Z]{2,6}-\d{4}\b")  # ACC-XXXX и другие префиксы (например TELE-XXXX)


@dataclass
class ClassifiedDoc:
    filename: str
    text: str
    account_ids: list[str]
    doc_types: list[str]
    is_superseded: bool


@dataclass
class ScenarioDocs:
    account_id: str
    current_loan_agreement: ClassifiedDoc | None = None
    superseded_agreements: list[ClassifiedDoc] = field(default_factory=list)
    auditor_notes: list[ClassifiedDoc] = field(default_factory=list)
    kyc_dossiers: list[ClassifiedDoc] = field(default_factory=list)
    other_docs_mentioning_account: list[ClassifiedDoc] = field(default_factory=list)

    def all_supporting_docs(self) -> list[ClassifiedDoc]:
        """Всё, КРОМЕ основного договора — это идёт в hidden_facts_scanner."""
        return (self.auditor_notes + self.kyc_dossiers +
                self.other_docs_mentioning_account + self.superseded_agreements)


def classify_documents(documents: list[tuple[str, str]]) -> dict[str, ClassifiedDoc]:
    """documents: [(filename, text), ...]. Возвращает {filename: ClassifiedDoc}."""
    result = {}
    for filename, text in documents:
        account_ids = sorted(set(ACCOUNT_ID_PATTERN.findall(text)))
        doc_types = [name for name, pattern in SIGNALS.items() if pattern.search(text)]
        result[filename] = ClassifiedDoc(
            filename=filename, text=text, account_ids=account_ids,
            doc_types=doc_types, is_superseded="superseded" in doc_types,
        )
    return result


def group_by_scenario(classified: dict[str, ClassifiedDoc], account_id: str) -> ScenarioDocs:
    """Собирает все документы, относящиеся к конкретному account_id, и
    раскладывает их по ролям. current_loan_agreement — единственный
    НЕ superseded документ с типом loan_agreement (если их несколько —
    это сигнал разобраться руками, не гадать)."""
    scenario = ScenarioDocs(account_id=account_id)
    loan_candidates = []

    for doc in classified.values():
        if account_id not in doc.account_ids:
            continue
        if "loan_agreement" in doc.doc_types:
            if doc.is_superseded:
                scenario.superseded_agreements.append(doc)
            else:
                loan_candidates.append(doc)
        elif "auditor_notes" in doc.doc_types:
            scenario.auditor_notes.append(doc)
        elif "kyc_dossier" in doc.doc_types:
            scenario.kyc_dossiers.append(doc)
        else:
            scenario.other_docs_mentioning_account.append(doc)

    if len(loan_candidates) == 1:
        scenario.current_loan_agreement = loan_candidates[0]
    elif len(loan_candidates) > 1:
        raise ValueError(
            f"{account_id}: найдено {len(loan_candidates)} действующих договоров одновременно — "
            f"неоднозначность, нужна ручная проверка: {[d.filename for d in loan_candidates]}"
        )
    # 0 кандидатов — current_loan_agreement остаётся None, вызывающий код
    # должен явно обработать этот случай (значит, для сценария вообще нет
    # действующего договора среди документов — сигнал остановиться, не гадать)

    return scenario
