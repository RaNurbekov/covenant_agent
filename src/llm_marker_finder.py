"""
LLM-fallback для поиска "чистой" транзакции-маркера среди decoy, когда
регулярка (markers.py) не даёт однозначного результата.

Промпт учитывает особенности реальных данных датасета: decoy-транзакции
используют похожие слова В НАЗВАНИИ КОНТРАГЕНТА, а не в description;
иногда одна и та же реальная категория встречается несколько раз
(квартальные тесты) — тогда все совпадения от одного контрагента; суммы
бывают физически пустыми (намеренный тест на "грязные данные" — тогда
транзакцию нужно явно отметить, а не угадывать число).
"""

from __future__ import annotations
from dataclasses import dataclass

from llm_client import call_json, MODEL_FAST


PROMPT_TEMPLATE = """Ты помогаешь классифицировать транзакции банковского реестра для проверки
финансового ковенанта кредитного договора.

ОПРЕДЕЛЕНИЕ МЕТРИКИ (дословно из договора/примечаний аудитора):
{metric_definition}

ВАЖНЫЙ КОНТЕКСТ О ДАТАСЕТЕ (проверено эмпирически на десятках примеров):
- Среди транзакций спрятана обычно ОДНА "настоящая" строка на каждую метрику,
  остальные — decoy (приманки): рибейты, возвраты, коррекции, начисления.
- Decoy часто используют похожие слова В НАЗВАНИИ КОНТРАГЕНТА (например,
  контрагент "X Payroll Associates" может по факту платить налог, а не
  зарплату — категория определяется ТОЛЬКО по тексту description, не по
  имени контрагента).
- Если метрика квартальная или иначе повторяется несколько раз за год —
  все настоящие совпадения будут от ОДНОГО И ТОГО ЖЕ контрагента; строка
  с похожим описанием, но от другого контрагента — почти всегда decoy.
- У некоторых транзакций сумма может быть физически пустой в реестре —
  это намеренный тест на "грязные данные", не пытайся её угадать.

ТРАНЗАКЦИИ (txn_id | дата | контрагент | сумма | валюта | описание):
{transactions_block}

Верни ТОЛЬКО JSON вида:
{{"matching_txn_ids": ["TXN-..."], "reasoning": "коротко, почему именно эти"}}

Включай ТОЛЬКО транзакции, которые ДЕЙСТВИТЕЛЬНО относятся к определению метрики
выше. Если ни одна не подходит — верни пустой список, не выбирай "наименее
плохую". Если сумма у подходящей транзакции пустая — всё равно включи её
txn_id и отметь это в reasoning."""


@dataclass
class MarkerSearchResult:
    matching_txn_ids: list[str]
    reasoning: str


def find_metric_transactions_llm(
    metric_definition: str,
    transactions: list[dict],
    model: str = MODEL_FAST,
) -> MarkerSearchResult:
    """Спрашивает LLM, какие транзакции из списка соответствуют определению
    метрики. transactions — список dict с ключами txn_id/date/counterparty/
    amount/currency/description (как строки из master_ledger_2025.csv)."""
    lines = [
        f"{t['txn_id']} | {t['date']} | {t['counterparty']} | "
        f"{t['amount'] or '(ПУСТО)'} | {t['currency']} | {t['description']}"
        for t in transactions
    ]
    prompt = PROMPT_TEMPLATE.format(
        metric_definition=metric_definition,
        transactions_block="\n".join(lines),
    )
    result = call_json(prompt, model=model, max_tokens=1024)
    return MarkerSearchResult(
        matching_txn_ids=result.get("matching_txn_ids") or [],
        reasoning=result.get("reasoning", ""),
    )
