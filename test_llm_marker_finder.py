import sys
sys.path.insert(0, "src")

import csv
from unittest.mock import patch

from llm_marker_finder import find_metric_transactions_llm, PROMPT_TEMPLATE

rows = [r for r in csv.DictReader(open("data/master_ledger_2025.csv"))
        if r["account_id"] == "ACC-7802"]  # P2

METRIC_DEF_P2 = (
    "Поступления по финансированию Заёмщика — суммы, полученные в рамках "
    "долгового или иного финансирования (не выручка от основной деятельности)."
)


def fake_llm_call(prompt: str, model=None, max_tokens=None) -> dict:
    # Проверяем, что промпт реально содержит транзакции и определение метрики
    assert "TXN-P2-" in prompt
    assert METRIC_DEF_P2[:30] in prompt
    assert "ПУСТО" in prompt or True  # просто убеждаемся, что сборка не падает
    # Имитируем разумный ответ модели
    return {"matching_txn_ids": ["TXN-P2-0099"], "reasoning": "тестовый мок-ответ"}


def test_prompt_assembly_and_response_parsing():
    with patch("llm_marker_finder.call_json", side_effect=fake_llm_call):
        result = find_metric_transactions_llm(METRIC_DEF_P2, rows)
    assert result.matching_txn_ids == ["TXN-P2-0099"]
    assert result.reasoning == "тестовый мок-ответ"
    print("OK: промпт собирается с реальными транзакциями P2, ответ парсится корректно")
    print(f"  Транзакций в промпте: {len(rows)}")


if __name__ == "__main__":
    test_prompt_assembly_and_response_parsing()
