"""
Автоматическое извлечение спецификации ковенанта из текста договора — то,
что раньше делал я вручную, построчно читая все 12 договоров (см.
covenant_specs.py — там результат ручного чтения, зафиксированный как
таблица данных). Этот модуль делает то же самое через LLM, для ЛЮБОГО
нового договора, которого мы никогда не видели.

Ключевое отличие от старого covenant_specs.py: там numerator/denominator/
markers указывали на ФИКСИРОВАННЫЕ имена метрик из markers.py (revenue,
capex, opex...). Здесь LLM возвращает метрики ЕСТЕСТВЕННЫМ ЯЗЫКОМ
("капитальные затраты Заёмщика", "выручка от основной деятельности") —
эти описания дальше идут в llm_marker_finder.find_metric_transactions_llm(),
а не сопоставляются с заранее знакомым списком. Так пайплайн работает на
метриках, которых мы никогда не видели (например, "резервы на вывод из
эксплуатации" вместо знакомых capex/opex/payroll).
"""

from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Optional

from llm_client import call_json, MODEL_FAST


SPEC_EXTRACTION_PROMPT = """Ты читаешь один пункт финансового ковенанта из кредитного договора.
Верни структурированную спецификацию для автоматического расчёта — по ней
другая программа будет искать нужные транзакции в реестре и считать формулу.

ТЕКСТ ПУНКТА:
{covenant_text}

Определи и верни JSON СТРОГО такого вида:
{{
  "kind": "ratio" | "sum_threshold" | "sum_threshold_quarterly" | "pct_of_revenue" | "pct_of" | "max_of_threshold" | "diff_threshold" | "conditional_ratio" | "other",
  "comparator": "<=" | ">=",
  "threshold": <число>,
  "numerator_components": ["<метрика 1>", "<метрика 2>", ...],
  "denominator_components": ["<метрика 1>", "<метрика 2>", ...] или null, если знаменателя нет,
  "subtrahend_components": ["<метрика 1>", "<метрика 2>", ...] или null — ТОЛЬКО для kind="diff_threshold" (см. ниже),
  "period": "annual" | "Q4" | "другое, если явно указано",
  "condition_description": "<если ковенант применяется только при условии (springing/условный тест) — опиши условие, иначе null>",
  "condition_threshold": <число, если condition_description не null, иначе null>,
  "notes": "<любые важные нюансы: реклассификации, ссылки на примечания аудитора, KYC-пороги, особенности расчёта>"
}}

ВАЖНО ПРО _components — ЭТО СПИСОК, НЕ ОДНА СТРОКА:
- Если формула складывает НЕСКОЛЬКО разных категорий (например "операционные
  расходы И арендные платежи", "заработная плата И коммунальные расходы") —
  верни КАЖДУЮ категорию ОТДЕЛЬНЫМ элементом списка, а не одной строкой
  "операционные расходы и аренда". Каждый элемент будет искаться в реестре
  ОТДЕЛЬНЫМ запросом и результаты сложатся — если смешать их в одну строку,
  поиск найдёт только что-то одно или вообще ничего.
- Если метрика одна (например просто "выручка") — список из ОДНОГО элемента.
- Каждый элемент должен быть описанием метрики НА ЕСТЕСТВЕННОМ ЯЗЫКЕ,
  достаточно конкретным, чтобы найти соответствующую транзакцию в банковском
  реестре (не общие слова вроде "показатель", а "капитальные затраты
  Заёмщика на приобретение оборудования").
- Если один из компонентов — это EBITDA (в любом написании) — впиши его
  как отдельный элемент списка со словом "EBITDA" в тексте, дальше это
  обработает отдельная логика (EBITDA не ищется как транзакция).

ОСОБЫЕ ФОРМУЛЫ:
- kind="max_of_threshold": числитель — это ОТДЕЛЬНЫЕ статьи, из которых
  берётся БОЛЬШАЯ (не сумма!). Пример: "наибольшая из статей Payroll и
  Utilities не должна превышать $X" — verni numerator_components:
  ["Заработная плата", "Коммунальные расходы"], denominator_components: null.
- kind="diff_threshold": формула вида "Выручка минус БОЛЬШАЯ из [A, B] должна
  быть не менее $X". numerator_components — то, из чего вычитаем (обычно
  выручка), subtrahend_components — статьи, из которых берётся БОЛЬШАЯ
  перед вычитанием (например ["Заработная плата", "Налоги"]).

- Если в тексте есть отсылка к другому документу (примечания аудитора,
  комплаенс-досье) — обязательно укажи это в notes, чтобы агент знал,
  где ещё искать данные.
- Если числитель или знаменатель требует данных из СОВСЕМ ДРУГОГО документа,
  не связанного с этим заёмщиком напрямую (например "капитальные затраты
  ГРУППЫ" по консолидированной отчётности материнской компании, а не самого
  заёмщика) — верни kind="other" и объясни это в notes, НЕ пытайся описать
  это как обычную метрику для поиска в реестре заёмщика.
- Верни ТОЛЬКО JSON, без пояснений вокруг."""


@dataclass
class CovenantSpec:
    kind: str
    comparator: str
    threshold: float
    numerator_components: list[str] = field(default_factory=list)
    denominator_components: list[str] = field(default_factory=list)
    subtrahend_components: list[str] = field(default_factory=list)  # для diff_threshold — см. ниже
    period: str = "annual"
    condition_description: Optional[str] = None
    condition_threshold: Optional[float] = None
    notes: str = ""

    @property
    def numerator_description(self) -> Optional[str]:
        """Обратная совместимость со старым кодом/тестами, ожидавшим одну
        строку — объединяет компоненты через ' и '. Для EBITDA-детектора
        и enrichment-логики в run_pipeline.py этого достаточно."""
        return " и ".join(self.numerator_components) if self.numerator_components else None

    @property
    def denominator_description(self) -> Optional[str]:
        return " и ".join(self.denominator_components) if self.denominator_components else None


def split_covenant_clauses(article_6_text: str) -> dict[str, str]:
    """Разбивает текст Статьи 6 на отдельные пункты по маркеру 'Пункт N.M'
    (или английские варианты 'Clause'/'Section'/'Item' N.M — документы
    датасета встречаются на обоих языках). Чисто механическая работа
    (regex), LLM тут не нужен — номер пункта и границы текста однозначно
    определяются форматированием договора."""
    pattern = re.compile(r"(?:Пункт|Clause|Section|Item)\s+(\d+\.\d+)\s+", re.IGNORECASE)
    matches = list(pattern.finditer(article_6_text))
    clauses: dict[str, str] = {}
    for i, m in enumerate(matches):
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(article_6_text)
        clauses[m.group(1)] = article_6_text[start:end].strip()
    return clauses


def extract_covenant_spec_llm(covenant_text: str, llm_call=None) -> CovenantSpec:
    """llm_call: callable(prompt: str) -> dict. По умолчанию llm_client.call_json.
    Инъекция нужна для тестов без реального ключа."""
    if llm_call is None:
        llm_call = call_json
    prompt = SPEC_EXTRACTION_PROMPT.format(covenant_text=covenant_text)
    result = llm_call(prompt)

    def _as_list(value) -> list[str]:
        """Терпимость к формату ответа: список — как просили, одна строка —
        на случай если модель всё же вернула старый формат, null/отсутствие — пусто."""
        if value is None:
            return []
        if isinstance(value, list):
            return [str(v) for v in value if v]
        return [str(value)]

    numerator = _as_list(result.get("numerator_components") or result.get("numerator_description"))
    denominator = _as_list(result.get("denominator_components") or result.get("denominator_description"))
    subtrahend = _as_list(result.get("subtrahend_components"))

    return CovenantSpec(
        kind=result.get("kind") or "other",
        comparator=result.get("comparator") or "<=",
        threshold=float(result.get("threshold") or 0),
        numerator_components=numerator,
        denominator_components=denominator,
        subtrahend_components=subtrahend,
        period=result.get("period", "annual"),
        condition_description=result.get("condition_description"),
        condition_threshold=result.get("condition_threshold"),
        notes=result.get("notes", ""),
    )
