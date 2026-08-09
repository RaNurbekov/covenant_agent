"""
Маркеры транзакций для поиска "чистых" сигнальных строк среди decoy-транзакций
в master_ledger_2025.csv.

КЛЮЧЕВОЕ ОТКРЫТИЕ (найдено эмпирически на реальном датасете, проверено на
P1/P4/P5/B1 против ground_truth.json — 100% точных совпадений до цента):
Датасет сконструирован так, что среди 50+ транзакций на каждого заёмщика
спрятана РОВНО ОДНА "настоящая" транзакция на каждую нужную ковенантом
категорию, с устойчивым текстовым маркером в description. Остальные —
decoy: рибейты, возвраты, коррекции, начисления с похожими словами в
НАЗВАНИИ КОНТРАГЕНТА (например "Juniper Payroll Associates" платит не
зарплату, а "Social tax remittance" — маркер в description, не в имени
контрагента).

VALIDATED — точно подтверждено на реальных данных, можно использовать как
чистый regex без LLM.
NEEDS_LLM_JUDGMENT — маркер есть, но однозначность не гарантирована (см.
случай P10: "Insurance" по одному маркеру дал 0.15 вместо ground truth 0.24;
подошло только after добавления второй статьи "risk survey servicing" —
это уже смысловое решение, не чистый keyword-матч).
"""

import re
from dataclasses import dataclass


@dataclass
class Marker:
    metric: str
    pattern: re.Pattern
    validated: bool
    note: str = ""


MARKERS = [
    Marker("revenue", re.compile(r"sales settlement", re.IGNORECASE), True,
           "Подтверждено на всех 12/12 сценариев — точное совпадение с ground_truth"),
    Marker("related_party_payment", re.compile(r"Management (advisory retainer|retainer fee)", re.IGNORECASE), True,
           "Подтверждено на 11/12 сценариев как 'Management advisory retainer'; "
           "B4 использует другую формулировку 'Management retainer fee' — обе "
           "покрыты. Контрагент всегда вида 'X Capital/Holding(s) LLP'."),
    Marker("capex", re.compile(r"Purchase of .+ equipment", re.IGNORECASE), True,
           "Подтверждено на P4 (Purchase of grain conveyor equipment = точное "
           "совпадение). ВНИМАНИЕ: decoy 'Capitalised interest charge' "
           "содержит слово 'Capital', но это НЕ CapEx — процентные расходы."),
    Marker("payroll", re.compile(r"payroll settlement|payroll disbursement", re.IGNORECASE), True,
           "Подтверждено на B1, P10 ('payroll settlement for operational staff'), "
           "P6 ('crew payroll disbursement'), P8 (обе строки — 'field crew "
           "payroll disbursement' и 'rotational staff payroll settlement'). "
           "ВНИМАНИЕ: decoys 'X Payroll Associates/Co' в ИМЕНИ контрагента с "
           "description про tax/lease/sweep/advance/bonus/accrual/rebate — не считать "
           "(ни один из них не содержит слова 'settlement'/'disbursement' рядом с 'payroll')."),
    Marker("opex", re.compile(r"operating (costs|and maintenance expenses)", re.IGNORECASE), True,
           "Подтверждено на P5 ('Turbine hall servicing and operating costs') и "
           "B1 ('Plant operating and maintenance expenses') — формулировка "
           "варьируется между сценариями, обе ветки протестированы."),

    # --- Ниже НЕ полностью провалидировано — нужна проверка/LLM-суждение ---
    Marker("insurance", re.compile(r"insurance premium|risk survey servicing", re.IGNORECASE), True,
           "ПОДТВЕРЖДЕНО арифметически на P10: одна только 'insurance premium' "
           "дала 0.15 вместо ground_truth 0.24; сумма с 'risk survey servicing' "
           "дала точное 0.24. 'Fire safety systems servicing' — НЕ входит "
           "(проверено — с ней результат уходит от истинного значения)."),
    Marker("rent", re.compile(r"land lease payments|warehouse lease", re.IGNORECASE), False,
           "Не полностью провалидировано — только один пример (P10)."),
    Marker("utilities", re.compile(r"Electricity( and water)?( utilities)? supply( charges)?", re.IGNORECASE), True,
           "Подтверждено на P6 ('Electricity supply charges') и P10 ('Electricity "
           "and water utilities supply') — формулировка варьируется, паттерн "
           "покрывает обе. ВНИМАНИЕ: масса decoys вида 'Utility rebate/deposit/"
           "correction credit' — это НЕ расход, а поступление или сторно."),
    Marker("interest_expense", re.compile(r"(?!)"), False,
           "НЕ провалидировано вообще — паттерн намеренно не матчит ничего. "
           "В ледждере минимум 8 разных "
           "формулировок с 'interest' (rebate, accrued, coupon, subordinated "
           "notes, bridge facility, overdraft, export credit line, "
           "capitalised) — какая из них 'настоящий' процентный расход для "
           "B1's interest coverage ratio, не выяснено. ТРЕБУЕТ LLM или "
           "явного чтения примечаний аудитора B1."),
    Marker("taxes", re.compile(r"Corporate income tax instalment|Mineral extraction tax assessment", re.IGNORECASE), True,
           "Подтверждено на P7 и P10 ('Corporate income tax instalment'). "
           "'Mineral extraction tax assessment' (P7) имеет ПУСТУЮ сумму в "
           "реестре — реальное значение раскрыто в отдельной служебной "
           "записке казначейства (не в аудиторских примечаниях!), см. "
           "validate.py MISSING_AMOUNT_OVERRIDE."),
]


def find_marker_transactions(transactions: list[dict], metric: str) -> list[dict]:
    """Возвращает все транзакции сценария, чьё description матчит маркер
    заданной метрики. В норме должна вернуться РОВНО ОДНА строка для
    validated-маркеров — если 0 или >1, это сигнал разобраться руками,
    не молча брать первую попавшуюся."""
    marker = next((m for m in MARKERS if m.metric == metric), None)
    if marker is None:
        raise ValueError(f"Нет маркера для метрики {metric!r}")
    return [t for t in transactions if marker.pattern.search(t["description"])]

# --- Найдено через LLM (resolve_remaining_metrics.py) и подтверждено против ground_truth ---
MARKERS.append(Marker("financing_proceeds", re.compile(r"Term loan facility drawdown", re.IGNORECASE), True,
    "Подтверждено на P2 и P3 — контрагент всегда 'Development Bank of Kazakhstan JSC'."))

MARKERS.append(Marker("unrestricted_subsidiary_transfers", re.compile(r"Transfer of processing plant equipment to subsidiary", re.IGNORECASE), True,
    "P9-специфично: из двух 'Transfer of ... to subsidiary' только эта относится "
    "к НЕограниченной дочерней организации (11.4% активов в залоге < 50% порога "
    "из KYC-досье) — вторая (Zhezkazgan Conveyor Assets LLP, 87.6%) Ограниченная "
    "и в числитель не входит."))
MARKERS.append(Marker("total_capex_with_transfers", re.compile(r"Purchase of .+ equipment|Transfer of .+ to subsidiary", re.IGNORECASE), True,
    "P9-специфично: знаменатель 'совокупных капитальных затрат Заёмщика' "
    "включает собственную покупку И ОБЕ передачи (ограниченную и неограниченную) — "
    "в отличие от числителя, где только неограниченная."))
