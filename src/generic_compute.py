"""
Генерик-калькулятор поверх результатов LLM-поиска (llm_marker_finder,
covenant_spec_extractor, hidden_facts_scanner) — в отличие от старого
covenant_engine.py, здесь нет привязки к фиксированным именам метрик
("revenue", "capex"...). Числитель/знаменатель — это просто НАЙДЕННЫЕ
LLM транзакции по описанию метрики, с применёнными поправками из
hidden_facts_scanner (реклассификации, раскрытые суммы, пороги
существенности).
"""

from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from money import to_money
from submission_builder import CellResult


def _round2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def find_fx_rate(txn: dict, fx_rates: list[dict]) -> Optional[Decimal]:
    """Ищет курс для транзакции в НЕ-USD валюте среди раскрытых в
    hidden_facts_scanner: всё необходимое для конвертации содержится в самом
    датасете, внешние источники курсов не требуются. Предпочитает курс,
    привязанный к конкретному контрагенту, если такой есть; иначе берёт
    первый подходящий по валюте."""
    currency = (txn.get("currency") or "USD").upper()
    if currency == "USD":
        return Decimal("1")
    candidates = [r for r in fx_rates if (r.get("currency") or "").upper() == currency]
    if not candidates:
        return None
    counterparty = txn.get("counterparty", "")
    for r in candidates:
        ctx = r.get("counterparty_or_context", "")
        if ctx and ctx in counterparty:
            return Decimal(str(r["rate"]))
    return Decimal(str(candidates[0]["rate"]))


def sum_found_transactions(
    txn_ids: list[str], all_transactions: list[dict],
    missing_amount_overrides: dict[str, float],
    q4_only: bool = False,
    fx_rates: list[dict] | None = None,
) -> Decimal:
    """Суммирует abs(amount) найденных LLM транзакций, подставляя раскрытые
    суммы там, где в реестре пусто (см. hidden_facts_scanner), и КОНВЕРТИРУЯ
    в USD не-долларовые транзакции по курсу, раскрытому в документах.

    Если транзакция в валюте, отличной от USD, а подходящего курса не
    нашлось — транзакция ИСКЛЮЧАЕТСЯ из суммы с явным предупреждением в
    консоль, а не тихо считается по сырому числу (что было бы прямой
    числовой ошибкой — 1 EUR ≠ 1 USD).

    q4_only: если несколько транзакций найдены (типично для квартальных
    метрик — реальная строка повторяется 4 раза за год), оставляем только
    4-й квартал (дата >= 2025-10-01). Без этого квартальный тест (B4-тип)
    молча суммирует весь год вместо одного квартала."""
    by_id = {t["txn_id"]: t for t in all_transactions}
    total = Decimal("0")
    for txn_id in txn_ids:
        txn = by_id.get(txn_id)
        if txn is None:
            continue
        if q4_only and txn.get("date", "") < "2025-10-01":
            continue
        raw_amount = txn["amount"]
        if not raw_amount.strip() and txn_id in missing_amount_overrides:
            amount_usd = to_money(missing_amount_overrides[txn_id])
        elif raw_amount.strip():
            rate = find_fx_rate(txn, fx_rates or [])
            if rate is None:
                print(f"  [FX] {txn_id}: валюта {txn.get('currency')} без раскрытого курса — "
                      f"ИСКЛЮЧЕНА из суммы (не считаем по сырому числу)")
                continue
            amount_usd = abs(to_money(raw_amount)) * rate
        else:
            continue
        total += amount_usd
    return total


def apply_materiality_threshold(
    base_amount: Decimal, one_off_items: list[dict], threshold: float,
) -> Decimal:
    """Разовые статьи (например расходы на устранение аварий, урегулирование
    споров и т.п.) могут учитываться отдельными строками реестра, не
    попадающими под базовый маркер операционных расходов. Такие статьи
    сначала вычитаются как реальный расход, а затем возвращаются обратно
    только те, что превышают порог существенности — это и есть механизм
    "разовые статьи, добавляемые обратно к EBITDA" по правилам примечаний
    аудитора."""
    result = base_amount
    for item in one_off_items:
        if not isinstance(item, dict) or "amount" not in item:
            continue
        amount = Decimal(str(item["amount"]))
        result -= amount
        if amount >= Decimal(str(threshold)):
            result += amount
    return result


@dataclass
class GenericComputeResult:
    actual: Decimal
    status: str
    evidence_txn_id: Optional[str]
    explanation: str


def compute_from_spec(
    spec,  # CovenantSpec
    numerator_txn_ids: list[str],
    denominator_txn_ids: list[str],
    all_transactions: list[dict],
    missing_amount_overrides: dict[str, float],
    numerator_extra_txn_ids: list[str] | None = None,
    denominator_extra_txn_ids: list[str] | None = None,
    materiality_addback: tuple[float, list[dict]] | None = None,
    numerator_value: Decimal | None = None,
    denominator_value: Decimal | None = None,
) -> GenericComputeResult:
    """Общий расчёт по найденным LLM транзакциям. Для нераспознанного kind
    явно падает, не выдумывает 0.

    numerator_value/denominator_value: готовое число вместо поиска
    транзакций — нужно для EBITDA и подобных ВЫЧИСЛЯЕМЫХ метрик (выручка
    минус расходы), которых не существует как одной строки в реестре;
    искать их через find_metric_transactions_llm по буквальному описанию
    "EBITDA" бессмысленно — такой строки в реестре просто нет."""
    q4_only = spec.kind == "sum_threshold_quarterly"
    numerator_ids = numerator_txn_ids + (numerator_extra_txn_ids or [])
    denominator_ids = denominator_txn_ids + (denominator_extra_txn_ids or [])

    if numerator_value is not None:
        numerator = numerator_value
    else:
        numerator = sum_found_transactions(numerator_ids, all_transactions, missing_amount_overrides, q4_only)
        if materiality_addback is not None:
            threshold, items = materiality_addback
            numerator = apply_materiality_threshold(numerator, items, threshold)

    if spec.kind in ("sum_threshold", "sum_threshold_quarterly", "max_of_threshold", "diff_threshold"):
        actual = _round2(numerator)
        passed = actual <= Decimal(str(spec.threshold)) if spec.comparator == "<=" \
            else actual >= Decimal(str(spec.threshold))
        status = "COMPLIANT" if passed else "BREACH"
        evidence = numerator_ids[0] if (not passed and len(numerator_ids) == 1) else None
        return GenericComputeResult(actual, status, evidence,
                                     f"sum={actual} {spec.comparator} {spec.threshold}")

    if spec.kind in ("ratio", "pct_of_revenue", "pct_of", "conditional_ratio"):
        if denominator_value is not None:
            denominator = denominator_value
        else:
            denominator = sum_found_transactions(denominator_ids, all_transactions, missing_amount_overrides)
        if denominator == 0:
            raise ValueError("Знаменатель не найден/=0 — нужна ручная проверка, не считаем")
        raw_ratio = numerator / denominator
        passed = raw_ratio <= Decimal(str(spec.threshold)) if spec.comparator == "<=" \
            else raw_ratio >= Decimal(str(spec.threshold))
        status = "COMPLIANT" if passed else "BREACH"
        ratio = _round2(raw_ratio)
        evidence = numerator_ids[0] if (not passed and len(numerator_ids) == 1) else None
        return GenericComputeResult(ratio, status, evidence,
                                     f"{numerator}/{denominator}={raw_ratio} {spec.comparator} {spec.threshold}")

    raise ValueError(f"kind={spec.kind!r} не поддержан генериком — нужна ручная проверка этого пункта")
