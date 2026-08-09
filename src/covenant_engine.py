"""
Расчётный движок: по спецификации ковенанта (covenant_specs.py) + транзакциям
сценария из реестра считает actual и status. Никакого LLM здесь нет — только
детерминированная арифметика поверх уже найденных маркер-транзакций.

group_capex (P5) и adjusted_ebitda (P4, с разовыми статьями из auditor_notes)
передаются явно вызывающим кодом — их нельзя вывести из одного только реестра.
"""

from __future__ import annotations
from decimal import Decimal, ROUND_HALF_UP
from dataclasses import dataclass
from typing import Optional

from money import to_money
from markers import find_marker_transactions


class CovenantComputationError(Exception):
    """Маркер не нашёл ровно одну транзакцию там, где это ожидалось —
    не считаем молча, разбираемся."""


@dataclass
class CovenantResult:
    actual: Decimal
    status: str            # "COMPLIANT" | "BREACH"
    evidence_txn_id: Optional[str]
    detail: str             # человекочитаемое обоснование


def _sum_markers(transactions: list[dict], metrics: list[str], q4_only: bool = False,
                  filter_modal_counterparty: bool = True) -> tuple[Decimal, list[str]]:
    """Суммирует abs(amount) всех транзакций, найденных по маркерам из metrics.
    Возвращает (сумма, список txn_id) — список нужен для evidence.

    filter_modal_counterparty=True (по умолчанию): если маркер находит НЕСКОЛЬКО
    совпадений, оставляем только те, что от преобладающего контрагента — так
    отсекаются decoy с похожей формулировкой, но другим контрагентом (см. B4:
    4 настоящих квартальных строки от одного контрагента + 1 decoy от другого).

    filter_modal_counterparty=False: суммируем ВСЕ совпадения как есть, без
    фильтра — нужно, когда ожидается несколько РАЗНЫХ контрагентов легитимно
    (см. P9: собственная покупка + 2 передачи дочерним, все разные контрагенты)."""
    total = Decimal("0")
    txn_ids = []
    for metric in metrics:
        found = find_marker_transactions(transactions, metric)
        if filter_modal_counterparty and len(found) > 1:
            counterparties = [t["counterparty"] for t in found]
            modal_cp = max(set(counterparties), key=counterparties.count)
            found = [t for t in found if t["counterparty"] == modal_cp]
        if q4_only:
            found = [t for t in found if t["date"] >= "2025-10-01"]
        for t in found:
            total += abs(to_money(t["amount"]))
            txn_ids.append(t["txn_id"])
    return total, txn_ids


def _max_markers(transactions: list[dict], metrics: list[str]) -> tuple[Decimal, list[str]]:
    """Для max_of_threshold — берём наибольшую ИЗ ОТДЕЛЬНЫХ статей, не сумму."""
    best = Decimal("-1")
    best_ids: list[str] = []
    for metric in metrics:
        found = find_marker_transactions(transactions, metric)
        amount = sum((abs(to_money(t["amount"])) for t in found), Decimal("0"))
        if amount > best:
            best = amount
            best_ids = [t["txn_id"] for t in found]
    return (best if best >= 0 else Decimal("0")), best_ids


def _round2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _check(comparator: str, actual: Decimal, threshold: Decimal) -> bool:
    if comparator == "<=":
        return actual <= threshold
    if comparator == ">=":
        return actual >= threshold
    raise ValueError(f"Неизвестный comparator: {comparator!r}")


def _sum_markers_with_opex_override(
    transactions: list[dict], metrics: list[str], opex_override: Optional[Decimal],
    filter_modal_counterparty: bool = True,
) -> Decimal:
    """Как _sum_markers, но если среди metrics есть 'opex' и передан opex_override —
    берёт override вместо marker-суммы для этой конкретной части (реклассификации/
    валютные строки, которые keyword-маркер не ловит — см. validate.py OPEX_EXTRA)."""
    total = Decimal("0")
    for metric in metrics:
        if metric == "opex" and opex_override is not None:
            total += opex_override
        else:
            partial, _ = _sum_markers(transactions, [metric], filter_modal_counterparty=filter_modal_counterparty)
            total += partial
    return total


def compute_covenant(
    spec: dict,
    transactions: list[dict],
    group_capex: Optional[Decimal] = None,
    adjusted_ebitda: Optional[Decimal] = None,
    ebitda: Optional[Decimal] = None,
    interest_expense: Optional[Decimal] = None,
    opex_override: Optional[Decimal] = None,
    fixed_addition: Optional[Decimal] = None,
) -> CovenantResult:
    kind = spec["kind"]
    comparator = spec["comparator"]
    threshold = to_money(spec["threshold"])

    if kind == "sum_threshold" or kind == "sum_threshold_q4":
        total, txn_ids = _sum_markers(transactions, spec["markers"], q4_only=(kind == "sum_threshold_q4"))
        if fixed_addition is not None:
            total += fixed_addition
        actual = _round2(total)
        passed = _check(comparator, actual, threshold)
        status = "COMPLIANT" if passed else "BREACH"
        evidence = txn_ids[0] if (not passed and len(txn_ids) == 1) else None
        return CovenantResult(actual, status, evidence,
                               f"sum({spec['markers']}) = {actual} {comparator} {threshold} -> {status}")

    if kind == "pct_of_revenue" or kind == "pct_of":
        num_total, num_ids = _sum_markers(transactions, spec["markers"])
        denom_metrics = spec.get("pct_of", ["revenue"])
        denom_total, _ = _sum_markers(transactions, denom_metrics,
                                       filter_modal_counterparty=not spec.get("sum_all_counterparties", False))
        if denom_total == 0:
            raise CovenantComputationError("Знаменатель = 0 при расчёте pct_of")
        raw_ratio = num_total / denom_total
        passed = _check(comparator, raw_ratio, threshold)  # сравниваем ДО округления — иначе теряем случаи вплотную к порогу
        status = "COMPLIANT" if passed else "BREACH"
        ratio = _round2(raw_ratio)
        evidence = num_ids[0] if (not passed and len(num_ids) == 1) else None
        return CovenantResult(ratio, status, evidence,
                               f"{num_total}/{denom_total} = {raw_ratio} (округлено {ratio}) {comparator} {threshold} -> {status}")

    if kind == "ratio":
        num_metrics = spec["numerator"]
        denom_metrics = spec["denominator"]

        modal_filter = not spec.get("sum_all_counterparties", False)

        if num_metrics == ["group_capex"]:
            num_total = group_capex
        elif num_metrics == ["ebitda"]:
            num_total = ebitda
        elif num_metrics == ["adjusted_ebitda"]:
            num_total = adjusted_ebitda
        else:
            num_total = _sum_markers_with_opex_override(transactions, num_metrics, opex_override, modal_filter)

        if denom_metrics == ["ebitda"]:
            denom_total = ebitda
        elif denom_metrics == ["interest_expense"]:
            denom_total = interest_expense
        elif denom_metrics == ["revenue"] and num_metrics == ["adjusted_ebitda"]:
            denom_total, _ = _sum_markers(transactions, ["revenue"])
        else:
            denom_total = _sum_markers_with_opex_override(transactions, denom_metrics, opex_override, modal_filter)

        if num_total is None or denom_total is None:
            raise CovenantComputationError(
                f"Для этого ковенанта нужно явно передать ebitda/group_capex/adjusted_ebitda"
            )

        if denom_total == 0:
            raise CovenantComputationError("Знаменатель = 0 при расчёте ratio")
        raw_ratio = num_total / denom_total
        passed = _check(comparator, raw_ratio, threshold)
        status = "COMPLIANT" if passed else "BREACH"
        ratio = _round2(raw_ratio)
        return CovenantResult(ratio, status, None,
                               f"{num_total}/{denom_total} = {raw_ratio} (округлено {ratio}) {comparator} {threshold} -> {status}")

    if kind == "max_of_threshold":
        best, txn_ids = _max_markers(transactions, spec["markers"])
        actual = _round2(best)
        passed = _check(comparator, actual, threshold)
        status = "COMPLIANT" if passed else "BREACH"
        evidence = txn_ids[0] if (not passed and len(txn_ids) == 1) else None
        return CovenantResult(actual, status, evidence,
                               f"max({spec['markers']}) = {actual} {comparator} {threshold} -> {status}")

    if kind == "diff_threshold":
        minuend_total, _ = _sum_markers(transactions, spec["minuend"])
        candidates = spec["subtrahend_max_of"]
        best_sub = max(_sum_markers(transactions, [m])[0] for m in candidates)
        actual = _round2(minuend_total - best_sub)
        passed = _check(comparator, actual, threshold)
        status = "COMPLIANT" if passed else "BREACH"
        return CovenantResult(actual, status, None,
                               f"{minuend_total} - max{candidates}={best_sub} = {actual} {comparator} {threshold} -> {status}")

    if kind == "springing_ratio":
        condition_total = _sum_markers_with_opex_override(transactions, spec["condition_markers"], opex_override)
        condition_threshold = to_money(spec["condition_threshold"])
        if condition_total <= condition_threshold:
            # Условие не сработало — ковенант в этом периоде не применяется.
            # В датасете такого сценария не встретилось (P3 — единственный
            # springing-тест, и условие у него выполняется), поэтому что
            # возвращать в этом случае, не проверено против ground_truth.
            raise CovenantComputationError(
                f"Условие springing-теста не выполнено ({condition_total} <= {condition_threshold}) — "
                f"поведение для этого случая не провалидировано"
            )

        num_total = _sum_markers_with_opex_override(transactions, spec["numerator"], opex_override)
        if spec["denominator"] == ["ebitda"]:
            denom_total = ebitda
        else:
            denom_total = _sum_markers_with_opex_override(transactions, spec["denominator"], opex_override)
        if denom_total is None or denom_total == 0:
            raise CovenantComputationError("Знаменатель недоступен/=0 при расчёте springing_ratio")

        raw_ratio = num_total / denom_total
        passed = _check(comparator, raw_ratio, threshold)
        status = "COMPLIANT" if passed else "BREACH"
        ratio = _round2(raw_ratio)
        return CovenantResult(ratio, status, None,
                               f"[springing, условие сработало: {condition_total} > {condition_threshold}] "
                               f"{num_total}/{denom_total} = {raw_ratio} (округлено {ratio}) {comparator} {threshold} -> {status}")

    raise CovenantComputationError(f"Неизвестный kind: {kind!r}")
