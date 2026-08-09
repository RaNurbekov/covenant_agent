import sys
sys.path.insert(0, "src")

from decimal import Decimal
from generic_compute import find_fx_rate, sum_found_transactions

FX_RATES = [{
    "counterparty_or_context": "Rheinland Katalyse Service GmbH",
    "rate": float(Decimal("83690.23") / Decimal("72146.75")),
    "currency": "EUR",
}]

TRANSACTIONS = [
    {"txn_id": "TXN-P3-0024", "date": "2025-05-07", "counterparty": "Rheinland Katalyse Service GmbH",
     "description": "Catalyst regeneration servicing contract", "amount": "-612884.25", "currency": "EUR"},
    {"txn_id": "TXN-P3-0028", "date": "2025-06-24", "counterparty": "Shymkent Plant Services LLP",
     "description": "Plant servicing and operating costs 2025", "amount": "-4218006.51", "currency": "USD"},
]


def test_find_fx_rate_matches_by_counterparty():
    rate = find_fx_rate(TRANSACTIONS[0], FX_RATES)
    assert rate is not None
    assert abs(rate - Decimal("1.16")) < Decimal("0.001")
    print(f"OK: курс найден и близок к 1.16 USD/EUR: {rate}")


def test_find_fx_rate_usd_is_noop():
    rate = find_fx_rate(TRANSACTIONS[1], FX_RATES)
    assert rate == Decimal("1")
    print("OK: USD-транзакция не конвертируется (курс=1)")


def test_find_fx_rate_missing_returns_none():
    txn = {"txn_id": "X", "currency": "KZT", "counterparty": "кто-то"}
    assert find_fx_rate(txn, FX_RATES) is None
    print("OK: валюта без раскрытого курса даёт None, не выдумывает конвертацию")


def test_sum_with_fx_conversion_matches_manual_calculation():
    total = sum_found_transactions(
        ["TXN-P3-0024", "TXN-P3-0028"], TRANSACTIONS, {}, fx_rates=FX_RATES,
    )
    expected = Decimal("4218006.51") + Decimal("612884.25") * (Decimal("83690.23") / Decimal("72146.75"))
    assert abs(total - expected) < Decimal("0.01"), f"ожидалось {expected}, получили {total}"
    print(f"OK: сумма с конвертацией EUR->USD точно совпадает с ручным расчётом: {total}")


def test_sum_excludes_transaction_without_rate():
    txns_with_unresolved = TRANSACTIONS + [{
        "txn_id": "TXN-X-9999", "date": "2025-01-01", "counterparty": "кто-то",
        "description": "что-то в тенге", "amount": "-500000.00", "currency": "KZT",
    }]
    total = sum_found_transactions(
        ["TXN-P3-0024", "TXN-P3-0028", "TXN-X-9999"], txns_with_unresolved, {}, fx_rates=FX_RATES,
    )
    expected = Decimal("4218006.51") + Decimal("612884.25") * (Decimal("83690.23") / Decimal("72146.75"))
    assert abs(total - expected) < Decimal("0.01"), "KZT-транзакция без курса не должна попасть в сумму"
    print("OK: транзакция без раскрытого курса корректно исключена из суммы (не искажает результат)")


if __name__ == "__main__":
    test_find_fx_rate_matches_by_counterparty()
    test_find_fx_rate_usd_is_noop()
    test_find_fx_rate_missing_returns_none()
    test_sum_with_fx_conversion_matches_manual_calculation()
    test_sum_excludes_transaction_without_rate()
