"""
Полный пайплайн: документы + реестр + шаблон -> submission.json.

Работает для ЛЮБОГО сценария из шаблона — ничего не хардкожено по конкретным
scenario_id/account_id/компаниям. Порядок для каждого сценария:

  1. document_classifier: найти действующий договор + вспомогательные документы
  2. covenant_spec_extractor: разбить Статья 6 на пункты, для каждого — структурная спецификация
  3. hidden_facts_scanner: один раз просканировать вспомогательные документы на
     реклассификации/раскрытые суммы/KYC-пороги/курсы валют
  4. Для каждого пункта — llm_marker_finder находит нужные транзакции по
     естественно-языковому описанию метрики
  5. generic_compute считает actual/status/evidence
  6. submission_builder собирает итоговый JSON

llm_call-параметры инъецируемы для тестов — по умолчанию реальные вызовы
Anthropic API (нужен ANTHROPIC_API_KEY).
"""

from __future__ import annotations
import re
from document_classifier import group_by_scenario
from covenant_spec_extractor import split_covenant_clauses, extract_covenant_spec_llm
from hidden_facts_scanner import scan_hidden_facts, HiddenFacts
from llm_marker_finder import find_metric_transactions_llm
from generic_compute import compute_from_spec, sum_found_transactions, apply_materiality_threshold
from submission_builder import CellResult


def _mentions_ebitda(description: str | None) -> bool:
    return bool(description) and any(w in description.lower() for w in ("ebitda", "эбитда"))


def _resolve_ebitda_value(
    scenario_txns: list[dict], materiality: tuple | None = None,
    fx_rates: list[dict] | None = None,
) -> "Decimal":
    """EBITDA = Выручка − Операционные расходы. НЕ существует как одна
    строка в реестре — искать её через find_metric_transactions_llm по
    буквальному описанию "EBITDA" бессмысленно, такой строки в реестре нет.
    Вычисляется через два независимых поиска: находим транзакцию выручки
    и транзакцию операционных расходов по отдельности, затем вычитаем."""
    from decimal import Decimal
    rev = find_metric_transactions_llm(
        "Выручка от основной деятельности — реальная продажа товара или услуги "
        "клиенту (settlement за поставку/оказание услуги), НЕ рибейт, НЕ возврат, "
        "НЕ страховое возмещение, НЕ корректировка", scenario_txns,
    )
    opex = find_metric_transactions_llm(
        "Операционные расходы Заёмщика на обслуживание основной деятельности "
        "(текущее обслуживание, эксплуатация) — НЕ проценты по кредиту, НЕ налоги, "
        "НЕ капитальные затраты на оборудование, НЕ платежи связанным сторонам", scenario_txns,
    )
    revenue_total = sum_found_transactions(rev.matching_txn_ids, scenario_txns, {}, fx_rates=fx_rates)
    opex_total = sum_found_transactions(opex.matching_txn_ids, scenario_txns, {}, fx_rates=fx_rates)
    ebitda = revenue_total - opex_total
    if materiality is not None:
        threshold, items = materiality
        ebitda = apply_materiality_threshold(ebitda, items, threshold)
    return ebitda


class PipelineError(Exception):
    pass


def find_account_id_for_scenario(scenario_id: str, ledger_rows: list[dict]) -> str | None:
    """scenario_id (например 'P5') -> account_id (например 'ACC-7805') через
    префикс txn_id, как описано в CASE_ru.md. Общая логика, не хардкод."""
    pattern = re.compile(rf"^TXN-{re.escape(scenario_id)}-")
    for row in ledger_rows:
        if pattern.match(row["txn_id"]):
            return row["account_id"]
    return None


_COVENANTS_HEADING_PATTERN = re.compile(r"Финансовые ковенанты|Financial Covenants", re.IGNORECASE)
_CLAUSE_PATTERN = re.compile(r"(?:Пункт|Clause|Section|Item)\s+\d+\.\d+\s+", re.IGNORECASE)
_ARTICLE_PATTERN = re.compile(r"(?:Статья|Article)\s+(?:\d+|[IVXLCDM]+)\b", re.IGNORECASE)


def _extract_covenants_article_text(text: str) -> str | None:
    """Находит текст статьи с финансовыми ковенантами по НАЗВАНИЮ раздела,
    а не по номеру статьи: номер статьи с ковенантами варьируется между
    договорами (встречается и Статья 5, и Статья 6, а не только 6). Ищет
    все упоминания 'Финансовые ковенанты'/'Financial Covenants' и выбирает
    то, за которым СРАЗУ (без посторонних упоминаний других статей между
    ними) следует реальный текст пункта (Пункт N.M) — это отсекает
    совпадение в оглавлении, где заголовок есть, но перед первым реальным
    пунктом ещё встречаются другие статьи. Граница статьи — начало
    следующей статьи, независимо от её номера."""
    for heading_match in _COVENANTS_HEADING_PATTERN.finditer(text):
        window = text[heading_match.end(): heading_match.end() + 500]
        clause_m = _CLAUSE_PATTERN.search(window)
        if clause_m is None:
            continue
        between = window[:clause_m.start()]
        if _ARTICLE_PATTERN.search(between):
            continue  # между заголовком и пунктом есть другая статья — это оглавление
        start = heading_match.start()
        next_article = _ARTICLE_PATTERN.search(text, heading_match.end())
        end = next_article.start() if next_article else None
        return text[start:end]
    return None


def process_scenario(
    scenario_id: str,
    covenant_numbers: list[str],
    account_id: str,
    classified_docs: dict,
    ledger_rows: list[dict],
    spec_llm_call=None,
    facts_llm_call=None,
) -> dict[str, CellResult]:
    """Возвращает {covenant_number: CellResult} для одного сценария."""
    scenario_docs = group_by_scenario(classified_docs, account_id)
    if scenario_docs.current_loan_agreement is None:
        raise PipelineError(f"{scenario_id}/{account_id}: не найден действующий договор среди документов")

    text = scenario_docs.current_loan_agreement.text
    article6_text = _extract_covenants_article_text(text)
    if article6_text is None:
        raise PipelineError(
            f"{scenario_id}: в договоре не найдена статья с финансовыми ковенантами "
            f"(искали заголовок 'Финансовые ковенанты'/'Financial Covenants')"
        )
    clauses = split_covenant_clauses(article6_text)

    scenario_txns = [r for r in ledger_rows if r["account_id"] == account_id]

    supporting_docs = [(d.filename, d.text) for d in scenario_docs.all_supporting_docs()]
    try:
        hidden_facts = scan_hidden_facts(
            account_id=account_id,
            company=scenario_docs.current_loan_agreement.text[:200],
            metrics_needed=[clauses.get(n, "")[:200] for n in covenant_numbers],
            supporting_documents=supporting_docs,
            llm_call=facts_llm_call,
        )
    except Exception as e:
        # КРИТИЧНО: без этого один плохой JSON-ответ (например, обрезанный по
        # max_tokens) роняет не только этот сценарий, а ВЕСЬ run_full_pipeline.py —
        # включая все ещё не обработанные сценарии после него. Раз нашли на
        # реальном прогоне (P3), фиксируем сразу. Продолжаем без hidden_facts —
        # хуже (не найдём реклассификации/раскрытые суммы), но не крашимся.
        print(f"  [{scenario_id}] hidden_facts_scanner упал ({type(e).__name__}: {e}) — "
              f"продолжаю БЕЗ реклассификаций/раскрытых сумм для этого сценария")
        hidden_facts = HiddenFacts()

    results: dict[str, CellResult] = {}

    related_party_names: list[str] = []
    if hidden_facts.related_party_kyc and hidden_facts.related_party_kyc.get("entities"):
        threshold = hidden_facts.related_party_kyc.get("threshold_pct") or 0
        related_party_names = [
            e["name"] for e in hidden_facts.related_party_kyc["entities"]
            if isinstance(e, dict) and (e.get("ownership_pct") or 0) >= threshold and e.get("name")
        ]

    for cov_num in covenant_numbers:
        clause_text = clauses.get(cov_num)
        if clause_text is None:
            results[cov_num] = CellResult(None, None, None)
            continue
        try:
            spec = extract_covenant_spec_llm(clause_text, llm_call=spec_llm_call)

            def _enrich(description: str | None) -> str | None:
                """Если метрика про связанные/аффилированные стороны — добавляем
                конкретный список из KYC, иначе find_metric_transactions_llm не
                узнает, кто именно считается связанной стороной для ЭТОГО заёмщика."""
                if description and related_party_names and \
                        any(w in description.lower() for w in ("связанн", "аффилир")):
                    return f"{description} (конкретные связанные стороны по KYC-досье: {', '.join(related_party_names)})"
                return description

            # Общие слова, которые встречаются почти в ЛЮБОМ финансовом описании
            # (и в реклассификациях, и в метриках) — совпадение по ним ничего не
            # доказывает и даёт ложные срабатывания, примешивая несвязанные
            # реклассификации к метрике.
            _RECLASSIFICATION_STOPWORDS = {
                "заемщика", "заёмщика", "заемщик", "заёмщик", "оплата", "оплаты",
                "период", "периода", "договора", "договор", "сумма", "суммы",
                "платеж", "платежи", "платежей", "цели", "целей", "расходы",
                "расходов", "средств", "средства", "года", "статьи", "статья",
            }

            def _matching_reclassification_ids(description: str | None) -> list[str]:
                """Реклассификация применяется к метрике, только если её
                affects_category пересекается со СПЕЦИФИЧНЫМИ словами описания
                метрики (общие финансовые термины из стоп-листа не считаются —
                иначе почти любая реклассификация формально "подходит" к почти
                любой метрике)."""
                if not description:
                    return []
                desc_words = set(re.findall(r"[а-яёa-z]{4,}", description.lower())) - _RECLASSIFICATION_STOPWORDS
                ids = []
                for item in hidden_facts.reclassifications:
                    if not isinstance(item, dict) or not item.get("txn_id"):
                        continue
                    category_words = set(re.findall(r"[а-яёa-z]{4,}", item.get("affects_category", "").lower())) \
                        - _RECLASSIFICATION_STOPWORDS
                    if desc_words & category_words:
                        ids.append(item["txn_id"])
                return ids

            materiality = None
            numerator_text_all = " ".join(spec.numerator_components).lower()
            for m in hidden_facts.materiality_thresholds:
                if any(w in numerator_text_all for w in ("ebitda", "эбитда")):
                    materiality = (m["threshold"], m["items"])
                    break

            def _resolve_side(components: list[str]) -> tuple["Decimal", list[str]]:
                """Считает сумму по списку компонентов метрики — каждый ищется
                ОТДЕЛЬНЫМ запросом (объединённая строка вида "OpEx и аренда"
                находит только что-то одно из двух или вообще ничего). EBITDA
                среди компонентов считается через _resolve_ebitda_value, не
                поиском транзакции. Возвращает (сумма, все_найденные_txn_ids) —
                id нужны только для evidence, когда компонент ровно один.

                Дедупликация ГЛОБАЛЬНАЯ по всем компонентам сразу (не только
                внутри одного) — иначе одна и та же транзакция может задвоиться,
                если её найдёт и обычный поиск, и реклассификация, ИЛИ если её
                случайно найдут два РАЗНЫХ компонента."""
                from decimal import Decimal
                q4_only = spec.kind == "sum_threshold_quarterly"
                total = Decimal("0")
                all_ids: list[str] = []
                seen_ids: set[str] = set()
                for component in components:
                    if _mentions_ebitda(component):
                        total += _resolve_ebitda_value(
                            scenario_txns, materiality if len(components) == 1 else None,
                            fx_rates=hidden_facts.fx_rates,
                        )
                        continue
                    mr = find_metric_transactions_llm(_enrich(component), scenario_txns)
                    extra = _matching_reclassification_ids(component)
                    ids = [tid for tid in dict.fromkeys(mr.matching_txn_ids + extra) if tid not in seen_ids]
                    seen_ids.update(ids)
                    all_ids.extend(ids)
                    total += sum_found_transactions(
                        ids, scenario_txns, hidden_facts.missing_amount_disclosures, q4_only,
                        fx_rates=hidden_facts.fx_rates,
                    )
                return total, all_ids

            def _resolve_max(components: list[str]) -> tuple["Decimal", list[str]]:
                """Для max_of_threshold/diff_threshold: каждый компонент считается
                ОТДЕЛЬНО (свой поиск + сумма), возвращается статья с БОЛЬШИМ
                значением — максимум, а не сумма всех (см. B1: MAX(Payroll,
                Utilities), не Payroll+Utilities)."""
                from decimal import Decimal
                best_value = Decimal("-1")
                best_ids: list[str] = []
                for component in components:
                    value, ids = _resolve_side([component])
                    if value > best_value:
                        best_value, best_ids = value, ids
                return (best_value if best_value >= 0 else Decimal("0")), best_ids

            if spec.kind == "max_of_threshold":
                numerator_value, numerator_ids = _resolve_max(spec.numerator_components)
            elif spec.kind == "diff_threshold":
                minuend_value, minuend_ids = _resolve_side(spec.numerator_components)
                subtrahend_value, _ = _resolve_max(spec.subtrahend_components)
                numerator_value, numerator_ids = minuend_value - subtrahend_value, minuend_ids
            else:
                numerator_value, numerator_ids = _resolve_side(spec.numerator_components)

            denominator_value, denominator_ids = None, []
            if spec.denominator_components:
                denominator_value, denominator_ids = _resolve_side(spec.denominator_components)

            compute_result = compute_from_spec(
                spec, numerator_ids, denominator_ids, scenario_txns,
                missing_amount_overrides=hidden_facts.missing_amount_disclosures,
                numerator_value=numerator_value,
                denominator_value=denominator_value,
            )
            results[cov_num] = CellResult(
                compute_result.status, compute_result.actual, compute_result.evidence_txn_id,
            )
        except Exception as e:
            print(f"  [{scenario_id}/{cov_num}] пропущено: {e}")
            results[cov_num] = CellResult(None, None, None)

    return results
