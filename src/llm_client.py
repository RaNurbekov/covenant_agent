"""
Клиент для вызова Anthropic API.

Модель по умолчанию — Haiku 4.5 (быстро/дёшево, задача классификации
транзакций по смыслу не требует топового reasoning). Для сложных случаев
(springing-ковенанты, многошаговые reclassification-цепочки) можно
передать model=MODEL_STRONG.

Ключ ТОЛЬКО из переменной окружения ANTHROPIC_API_KEY.
"""

from __future__ import annotations
import json
import os

import anthropic

MODEL_FAST = "claude-haiku-4-5-20251001"
MODEL_STRONG = "claude-sonnet-5"


class LLMNotConfiguredError(Exception):
    pass


def check_llm_configured() -> None:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise LLMNotConfiguredError(
            "ANTHROPIC_API_KEY не задан. export ANTHROPIC_API_KEY=sk-ant-... "
            "(Linux/Mac) или $env:ANTHROPIC_API_KEY='sk-ant-...' (PowerShell)"
        )


def _get_client() -> anthropic.Anthropic:
    check_llm_configured()
    return anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])


def _extract_json(raw_text: str) -> dict:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        parts = cleaned.split("```")
        cleaned = parts[1] if len(parts) > 1 else cleaned
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(f"LLM вернула не-JSON ответ: {raw_text[:300]!r}") from e


def call_json(prompt: str, model: str = MODEL_FAST, max_tokens: int = 1024) -> dict:
    """Общий вызов для промптов, ожидающих JSON-ответ."""
    client = _get_client()
    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )
    raw_text = "".join(block.text for block in response.content if block.type == "text")
    return _extract_json(raw_text)
