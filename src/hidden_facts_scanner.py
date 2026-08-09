"""
Автоматизация того, что раньше делал я вручную, читая примечания аудитора,
служебные записки казначейства и KYC-досье построчно: находил
реклассификации ("$1,104,663.28 переклассифицирована в Операционные
расходы"), раскрытые суммы для пустых ячеек реестра, пороги связанности
из KYC ("30% и более голосующих прав"), курсы валют для EUR-строк.

Это была самая трудоёмкая часть всей работы — 6 из 12 сценариев потребовали
именно такого чтения "между документами", а не просто чтения одного PDF.
Этот модуль — попытка сделать то же самое одним LLM-вызовом на весь пакет
документов сценария, а не бесконечным ручным чтением по одному файлу.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

from llm_client import call_json, MODEL_FAST


ADJUSTMENTS_PROMPT = """Ты помогаешь проверить финансовые ковенанты кредитного договора.
Нужно посчитать: {metrics_needed}

Ниже — ВСЕ документы, которые упоминают этого заёмщика (счёт {account_id},
компания {company}), КРОМЕ самого кредитного договора. Среди них могут быть:
примечания аудитора к отчётности, служебные записки казначейства, KYC-досье,
и посторонние документы, которые к делу не относятся вообще.

Твоя задача — найти в этих документах ЛЮБЫЕ факты, которые меняют то, как
нужно считать метрики выше. Конкретно ищи:

1. РЕКЛАССИФИКАЦИИ: "сумма X, изначально учтённая как Y, переклассифицирована
   как Z для целей ковенантов" — это значит транзакцию нужно учитывать в
   ДРУГОЙ категории, чем кажется по её описанию в реестре.
2. РАСКРЫТЫЕ СУММЫ: если в реестре транзакций есть строки с ПУСТОЙ суммой
   (это бывает намеренно) — их реальное значение может быть раскрыто здесь,
   с указанием конкретного txn_id.
3. ПОРОГИ СУЩЕСТВЕННОСТИ: правила вида "статьи менее $X к расчёту не
   принимаются" — обычно в контексте разовых корректировок EBITDA.
4. KYC-ПОРОГИ СВЯЗАННОСТИ: процент владения/голосующих прав, начиная с
   которого контрагент считается связанной стороной — и конкретный список
   организаций с их процентами, чтобы можно было понять, кто попадает под
   порог, а кто нет.
5. КУРСЫ ВАЛЮТ: если указан конкретный курс или пример конвертации для
   транзакций в валюте, отличной от доллара.

ДОКУМЕНТЫ:
{documents_block}

Верни JSON:
{{
  "reclassifications": [{{"description": "...", "affects_category": "...", "amount": <число или null>, "txn_id": "TXN-... или null, если не удаётся однозначно определить"}}],
  "missing_amount_disclosures": [{{"txn_id": "TXN-...", "disclosed_amount": <число>}}],
  "materiality_thresholds": [{{"applies_to": "...", "threshold": <число>, "items": [{{"description": "...", "amount": <число>}}]}}],
  "related_party_kyc": {{"threshold_pct": <число или null>, "entities": [{{"name": "...", "ownership_pct": <число>}}]}},
  "fx_rates": [{{"counterparty_or_context": "...", "rate": <число>, "currency": "..."}}],
  "irrelevant_documents_note": "коротко, какие документы оказались нерелевантным шумом"
}}

Если по какому-то пункту ничего не нашлось — верни пустой список/null для него,
не выдумывай. Верни ТОЛЬКО JSON."""


@dataclass
class HiddenFacts:
    reclassifications: list[dict] = field(default_factory=list)
    missing_amount_disclosures: dict[str, float] = field(default_factory=dict)  # txn_id -> amount
    materiality_thresholds: list[dict] = field(default_factory=list)
    related_party_kyc: Optional[dict] = None
    fx_rates: list[dict] = field(default_factory=list)
    irrelevant_documents_note: str = ""


def scan_hidden_facts(
    account_id: str,
    company: str,
    metrics_needed: list[str],
    supporting_documents: list[tuple[str, str]],  # [(filename, text), ...]
    llm_call=None,
) -> HiddenFacts:
    """llm_call: callable(prompt: str) -> dict. По умолчанию llm_client.call_json
    с MODEL_FAST (Haiku) — вдвое дешевле Sonnet по обеим сторонам токенов
    ($1/$5 против $2/$10 за млн), а задача (найти реклассификации/раскрытые
    суммы в тексте) структурная, не требует топового reasoning — та же
    логика, что уже хорошо сработала для spec_extractor и marker_finder."""
    if llm_call is None:
        llm_call = lambda p: call_json(p, model=MODEL_FAST, max_tokens=4096)

    docs_block = "\n\n".join(
        # 8000, не 3000 — раздел "ДОПОЛНЕНИЕ О СОБЛЮДЕНИИ КОВЕНАНТОВ" идёт
        # ПОСЛЕ стандартных МСФО-примечаний (Основа подготовки, Учётная
        # политика и т.д.), которые сами по себе длинные и бесполезны для
        # ковенантов, но отъедают лимит раньше нужного раздела — нашли это
        # на реальном тесте (P8: полезное начиналось на 4131-м символе).
        f"=== {fname} ===\n{text[:8000]}"
        for fname, text in supporting_documents
    )
    prompt = ADJUSTMENTS_PROMPT.format(
        metrics_needed=", ".join(metrics_needed),
        account_id=account_id, company=company,
        documents_block=docs_block,
    )
    result = llm_call(prompt)

    missing_raw = result.get("missing_amount_disclosures") or []
    missing_dict = {item["txn_id"]: item["disclosed_amount"] for item in missing_raw if "txn_id" in item}

    return HiddenFacts(
        reclassifications=result.get("reclassifications") or [],
        missing_amount_disclosures=missing_dict,
        materiality_thresholds=result.get("materiality_thresholds") or [],
        related_party_kyc=result.get("related_party_kyc"),
        fx_rates=result.get("fx_rates") or [],
        irrelevant_documents_note=result.get("irrelevant_documents_note", ""),
    )
