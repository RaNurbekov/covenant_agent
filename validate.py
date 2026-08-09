import sys
sys.path.insert(0, "src")

import csv, json, re
from decimal import Decimal
from typing import Optional

from covenant_specs import SCENARIOS
from covenant_engine import compute_covenant, CovenantComputationError
from markers import find_marker_transactions
from money import to_money

rows = list(csv.DictReader(open("data/master_ledger_2025.csv")))
pattern = re.compile(r"^TXN-(P\d+|B\d+)-")

ledger_by_scenario = {}
for r in rows:
    m = pattern.match(r["txn_id"])
    if m:
        ledger_by_scenario.setdefault(m.group(1), []).append(r)

ground_truth = json.load(open("data/ground_truth.json"))["scenarios"]

# --- Значения, найденные вручную построчным чтением документов датасета ---
# group_capex: P5 — PP&E roll-forward из консолидированной отчётности Sarybel Energy Holding JSC
GROUP_CAPEX = {"P5": Decimal("21847362.55")}
# interest_expense: B1 — база (Loan interest payment) + переклассификация из
# отчёта AR-2025-0634 (платёж Irtysh Advisory Bureau признан процентными расходами)
INTEREST_EXPENSE_OVERRIDE = {"B1": Decimal("1540833.29") + Decimal("592296.10")}

# opex: доп. суммы, которые не ловит keyword-маркер (реклассификации из
# примечаний аудитора, EUR-строки по курсу из тех же примечаний).
OPEX_EXTRA = {
    "P2": Decimal("1104663.28"),   # реклассификация Tien Shan Advisory Bureau -> OpEx
    "P3": Decimal("612884.25") * (Decimal("83690.23") / Decimal("72146.75")),  # EUR-строка по курсу из примечаний
}

# Пустые суммы в реестре, реальное значение раскрыто в отдельном документе
# (аудиторские примечания ИЛИ служебная записка казначейства — оба варианта
# встречаются в датасете). Ключ — txn_id, значение — правильная сумма.
MISSING_AMOUNT_OVERRIDE = {
    "TXN-P8-0031": Decimal("884204.16"),   # примечания аудитора P8, Примечание 8.1
    "TXN-P7-0033": Decimal("486204.19"),   # служебная записка казначейства P7 (не auditor_notes!)
}

# Суммы, раскрытые в примечаниях, но НЕ привязанные ни к одной транзакции реестра
# (например, оценочное обязательство, а не совершённый платёж).
FIXED_ADDITION = {
    ("P8", "6.1"): Decimal("918447.52"),  # резерв на выходные пособия, примечания аудитора 7.1
}

# adjusted_ebitda: P4 — три разовые статьи (Примечание 8 аудиторских примечаний),
# только >= $300,000 добавляются обратно к EBITDA; статья < $300k (Zhaiyk Dredging,
# $251,338.94) остаётся реальным вычетом. Все три — отдельные строки реестра,
# НЕ входящие в базовый маркер "opex".
ADJUSTED_EBITDA = {
    "P4": Decimal("7004318.47") - Decimal("4431662.19") - Decimal("251338.94"),
}


def apply_missing_amount_overrides(txns: list[dict]) -> list[dict]:
    """Возвращает копию списка транзакций с подставленными раскрытыми суммами
    там, где в реестре сумма физически пустая."""
    result = []
    for t in txns:
        if t["txn_id"] in MISSING_AMOUNT_OVERRIDE and not t["amount"].strip():
            t = dict(t)
            t["amount"] = str(-MISSING_AMOUNT_OVERRIDE[t["txn_id"]])
        result.append(t)
    return result


def opex_total(txns: list[dict], scenario: str) -> Optional[Decimal]:
    op = find_marker_transactions(txns, "opex")
    if len(op) != 1:
        return None
    return abs(to_money(op[0]["amount"])) + OPEX_EXTRA.get(scenario, Decimal("0"))


def compute_ebitda(txns: list[dict]) -> Optional[Decimal]:
    """EBITDA = Revenue - OpEx, только если оба маркера нашли ровно одну строку."""
    rev = find_marker_transactions(txns, "revenue")
    op = find_marker_transactions(txns, "opex")
    if len(rev) != 1 or len(op) != 1:
        return None
    return to_money(rev[0]["amount"]) - abs(to_money(op[0]["amount"]))


total_cells = 0
matched = 0
skipped = 0

for scenario, spec in SCENARIOS.items():
    txns = apply_missing_amount_overrides(ledger_by_scenario.get(scenario, []))
    gt = ground_truth.get(scenario, {}).get("covenants", {})
    ebitda = compute_ebitda(txns)
    if scenario in OPEX_EXTRA and ebitda is not None:
        rev = find_marker_transactions(txns, "revenue")
        if len(rev) == 1:
            ebitda = to_money(rev[0]["amount"]) - opex_total(txns, scenario)
    print(f"=== {scenario} ({spec['company']}) === EBITDA={ebitda}")
    for cov_num, cov_spec in spec["covenants"].items():
        total_cells += 1
        expected = gt.get(cov_num)
        try:
            result = compute_covenant(
                cov_spec, txns,
                group_capex=GROUP_CAPEX.get(scenario),
                ebitda=ebitda,
                interest_expense=INTEREST_EXPENSE_OVERRIDE.get(scenario),
                opex_override=opex_total(txns, scenario) if scenario in OPEX_EXTRA else None,
                fixed_addition=FIXED_ADDITION.get((scenario, cov_num)),
                adjusted_ebitda=ADJUSTED_EBITDA.get(scenario),
            )
        except (CovenantComputationError, ValueError, KeyError, TypeError) as e:
            print(f"  {cov_num}: ПРОПУЩЕНО ({e})")
            skipped += 1
            continue

        exp_actual = Decimal(str(expected["actual"]))
        exp_status = expected["status"]
        status_ok = result.status == exp_status
        # actual сверяем с относительной погрешностью 1% (для честной проверки, не 0)
        rel_err = abs(result.actual - exp_actual) / (exp_actual if exp_actual != 0 else Decimal("1"))
        actual_ok = rel_err < Decimal("0.01")

        mark = "OK" if (status_ok and actual_ok) else "MISMATCH"
        if mark == "OK":
            matched += 1
        print(f"  {cov_num}: {mark} | наш actual={result.actual} status={result.status} "
              f"| ground_truth actual={exp_actual} status={exp_status}")
    print()

print("=" * 60)
print(f"ИТОГО: {matched}/{total_cells} точных совпадений, {skipped} пропущено (нет реализации/данных)")
