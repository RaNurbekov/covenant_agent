"""
Запускать локально с export ANTHROPIC_API_KEY=sk-ant-...

Проходит по всем метрикам, которые не закрылись детерминированными
маркерами (см. validate.py: скипы и расхождения), и просит LLM найти
нужные транзакции среди decoy — то же самое, что делалось вручную при
построчном чтении документов, но теперь для всех сценариев целиком.
"""

import sys
sys.path.insert(0, "src")

import csv
import re
from decimal import Decimal

from llm_client import check_llm_configured, LLMNotConfiguredError
from llm_marker_finder import find_metric_transactions_llm
from covenant_specs import SCENARIOS
from money import to_money

rows = list(csv.DictReader(open("data/master_ledger_2025.csv")))
pattern = re.compile(r"^TXN-(P\d+|B\d+)-")
ledger_by_scenario: dict[str, list[dict]] = {}
for r in rows:
    m = pattern.match(r["txn_id"])
    if m:
        ledger_by_scenario.setdefault(m.group(1), []).append(r)

# Что именно нужно закрыть — определение метрики формулируем близко к тексту
# договора/примечаний, чтобы LLM понимала контекст так же, как при ручном чтении.
MISSING_METRICS = [
    ("P2", "financing_proceeds",
     "Поступления по финансированию Заёмщика — суммы, полученные в рамках "
     "долгового или иного финансирования, НЕ выручка от основной деятельности."),
    ("P3", "financing_proceeds",
     "Поступления по финансированию Заёмщика (используется для проверки условия "
     "springing-теста: применяется только если превышает $4,000,000)."),
    ("P8", "severance_provisions",
     "Совокупное обязательство по любой программе выходных пособий, сокращения "
     "или удержания персонала, действующей на 2025-12-31, как раскрыто в "
     "примечаниях к отчётности Заёмщика."),
    ("P9", "unrestricted_subsidiary_transfers",
     "Стоимость капитальных активов, переданных Неограниченным дочерним "
     "организациям (статус 'Неограниченная' определяется по досье "
     "идентификации клиента)."),
    ("P10", "insurance",
     "Страховые премии Заёмщика — ВКЛЮЧАЯ смежные расходы на управление "
     "страховым риском (например, оценку риска для целей страхования), "
     "если они по существу часть программы страхового покрытия."),
    ("P10", "taxes",
     "Налоговые платежи Заёмщика (не связанные с зарплатой сотрудников)."),
    ("P7", "taxes",
     "Налоговые платежи Заёмщика за отчётный период, включая ЛЮБЫЕ начисленные "
     "налоговые обязательства, даже если сумма в реестре не указана явно — "
     "в этом случае укажи transaction ID и явно отметь отсутствие суммы."),
    ("P4", "revenue_reclassification_check",
     "Проверь, есть ли в примечаниях аудитора Aktobe Grain Terminal JSC "
     "указания на реклассификацию сумм ИЗ категории 'Выручка' — это может "
     "объяснить расхождение в тесте 6.3 (платежи связанным сторонам как % "
     "от выручки)."),
]


def main() -> None:
    try:
        check_llm_configured()
    except LLMNotConfiguredError as e:
        print(f"ОШИБКА ОКРУЖЕНИЯ: {e}")
        return

    results = {}
    for scenario, metric, definition in MISSING_METRICS:
        txns = ledger_by_scenario.get(scenario, [])
        print(f"--- {scenario} / {metric} ---")
        result = find_metric_transactions_llm(definition, txns)
        print(f"  Найдено: {result.matching_txn_ids}")
        print(f"  Обоснование: {result.reasoning}")

        total = Decimal("0")
        for txn_id in result.matching_txn_ids:
            txn = next((t for t in txns if t["txn_id"] == txn_id), None)
            if txn and txn["amount"].strip():
                total += abs(to_money(txn["amount"]))
        print(f"  Сумма (если применимо): {total}")
        results[(scenario, metric)] = result
        print()

    print("=" * 60)
    print("Теперь перенеси найденные txn_id/суммы в markers.py (если маркер")
    print("оказался надёжным на нескольких сценариях) или в validate.py как")
    print("точечный override (если специфично для одного сценария) — так же,")
    print("как GROUP_CAPEX и INTEREST_EXPENSE_OVERRIDE были добавлены руками.")


if __name__ == "__main__":
    main()
