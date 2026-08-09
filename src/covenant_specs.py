"""
Спецификации ковенантов — структурированное представление того, что написано
в Статье 6 каждого из 12 договоров. Извлечено вручную построчным чтением всех
12 договоров (эквивалент того, что должен делать LLM-экстрактор в финальном
пайплайне — см. README.md, "Roadmap").

Формат каждого ковенанта:
  kind: "ratio" | "sum_threshold" | "pct_of_revenue" | "max_of" | "diff_threshold"
  numerator / denominator / markers: какие метрики из markers.py участвуют
  comparator: "<=" | ">=" — как сравнивается actual с threshold
  threshold: число
  notes: важные нюансы формулировки

covenant_number совпадает с ключом в submission_template.json (например "6.1"),
НЕ с порядковым номером в тексте — они совпадают в этом датасете, но это
нельзя считать гарантией на будущее (см. README).
"""

SCENARIOS = {
    "P1": {"company": "Aktau Port Services JSC", "account_id": "ACC-7801", "covenants": {
        "6.1": {"kind": "ratio", "numerator": ["capex"], "denominator": ["opex", "rent"],
                "comparator": "<=", "threshold": 0.42, "notes": "Capital Intensity Ratio"},
        "6.2": {"kind": "sum_threshold", "markers": ["revenue"],
                "comparator": ">=", "threshold": 7_100_000.00},
        "6.3": {"kind": "sum_threshold", "markers": ["related_party_payment"],
                "comparator": "<=", "threshold": 450_000.00},
    }},
    "P2": {"company": "Almaty Cold Chain JSC", "account_id": "ACC-7802", "covenants": {
        "6.1": {"kind": "ratio", "numerator": ["revenue", "financing_proceeds"],
                "denominator": ["opex", "capex"], "comparator": ">=", "threshold": 1.20},
        "6.2": {"kind": "sum_threshold", "markers": ["capex"],
                "comparator": "<=", "threshold": 3_000_000.00},
        "6.3": {"kind": "pct_of_revenue", "markers": ["related_party_payment"],
                "comparator": "<=", "threshold": 0.03},
    }},
    "P3": {"company": "Shymkent Refinery Services JSC", "account_id": "ACC-7803", "covenants": {
        "6.1": {"kind": "springing_ratio", "numerator": ["financing_proceeds"], "denominator": ["ebitda"],
                "comparator": "<=", "threshold": 1.70,
                "condition_markers": ["financing_proceeds"], "condition_threshold": 4_000_000.00,
                "notes": "Применяется только если financing_proceeds > $4M"},
        "6.2": {"kind": "sum_threshold", "markers": ["revenue"],
                "comparator": ">=", "threshold": 6_500_000.00},
        "6.3": {"kind": "sum_threshold", "markers": ["related_party_payment"],
                "comparator": "<=", "threshold": 400_000.00},
    }},
    "P4": {"company": "Aktobe Grain Terminal JSC", "account_id": "ACC-7804", "covenants": {
        "6.1": {"kind": "ratio", "numerator": ["adjusted_ebitda"], "denominator": ["revenue"],
                "comparator": ">=", "threshold": 0.28,
                "notes": "Adjusted EBITDA = Revenue - OpEx + разовые статьи >= $300k из auditor_notes"},
        "6.2": {"kind": "sum_threshold", "markers": ["capex"],
                "comparator": "<=", "threshold": 1_800_000.00},
        "6.3": {"kind": "pct_of_revenue", "markers": ["related_party_payment"],
                "comparator": "<=", "threshold": 0.04},
    }},
    "P5": {"company": "Ekibastuz Power Services JSC", "account_id": "ACC-7805", "covenants": {
        "6.1": {"kind": "ratio", "numerator": ["group_capex"], "denominator": ["ebitda"],
                "comparator": "<=", "threshold": 9.00,
                "notes": "group_capex из PP&E roll-forward консолидированной отчётности "
                         "материнской компании — НЕ из реестра заёмщика"},
        "6.2": {"kind": "sum_threshold", "markers": ["revenue"],
                "comparator": ">=", "threshold": 7_500_000.00},
        "6.3": {"kind": "sum_threshold", "markers": ["related_party_payment"],
                "comparator": "<=", "threshold": 260_000.00},
    }},
    "P6": {"company": "Taraz Cement Works JSC", "account_id": "ACC-7806", "covenants": {
        "6.1": {"kind": "pct_of", "markers": ["related_party_payment"], "pct_of": ["opex"],
                "comparator": "<=", "threshold": 0.08},
        "6.2": {"kind": "ratio", "numerator": ["revenue"], "denominator": ["payroll", "utilities"],
                "comparator": ">=", "threshold": 3.00},
        "6.3": {"kind": "sum_threshold", "markers": ["capex"],
                "comparator": "<=", "threshold": 1_600_000.00},
    }},
    "P7": {"company": "Atyrau Pipeline Services JSC", "account_id": "ACC-7807", "covenants": {
        "6.1": {"kind": "ratio", "numerator": ["taxes", "utilities"], "denominator": ["ebitda"],
                "comparator": "<=", "threshold": 0.30},
        "6.2": {"kind": "sum_threshold", "markers": ["revenue"],
                "comparator": ">=", "threshold": 8_700_000.00},
        "6.3": {"kind": "sum_threshold", "markers": ["related_party_payment"],
                "comparator": "<=", "threshold": 275_000.00},
    }},
    "P8": {"company": "Kyzylorda Drilling Services JSC", "account_id": "ACC-7808", "covenants": {
        "6.1": {"kind": "sum_threshold", "markers": ["payroll"],
                "comparator": "<=", "threshold": 4_000_000.00,
                "notes": "+ severance provision $918,447.52, раскрыт в примечаниях аудитора "
                         "(не привязан к транзакции) — передаётся как fixed_addition"},
        "6.2": {"kind": "sum_threshold", "markers": ["capex"],
                "comparator": "<=", "threshold": 2_100_000.00},
        "6.3": {"kind": "pct_of_revenue", "markers": ["related_party_payment"],
                "comparator": "<=", "threshold": 0.04},
    }},
    "P9": {"company": "Zhezkazgan Mining Services JSC", "account_id": "ACC-7809", "covenants": {
        "6.1": {"kind": "pct_of", "markers": ["unrestricted_subsidiary_transfers"], "pct_of": ["total_capex_with_transfers"],
                "comparator": "<=", "threshold": 0.15, "sum_all_counterparties": True,
                "notes": "Числитель — только передачи Неограниченным дочерним (см. KYC: <50% активов "
                         "в залоге = неограниченная); знаменатель — весь CapEx включая ВСЕ передачи "
                         "(разные контрагенты — modal-фильтр тут неуместен, см. covenant_engine.py)"},
        "6.2": {"kind": "sum_threshold", "markers": ["revenue"],
                "comparator": ">=", "threshold": 6_900_000.00},
        "6.3": {"kind": "sum_threshold", "markers": ["related_party_payment"],
                "comparator": "<=", "threshold": 225_000.00},
    }},
    "P10": {"company": "Karaganda Logistics Terminal JSC", "account_id": "ACC-7810", "covenants": {
        "6.1": {"kind": "ratio", "numerator": ["insurance"], "denominator": ["rent", "utilities"],
                "comparator": ">=", "threshold": 0.20, "sum_all_counterparties": True,
                "notes": "insurance = 'insurance premium' + 'risk survey servicing' (подтверждено арифметически)"},
        "6.2": {"kind": "diff_threshold", "minuend": ["revenue"], "subtrahend_max_of": ["payroll", "taxes"],
                "comparator": ">=", "threshold": 5_000_000.00},
        "6.3": {"kind": "pct_of_revenue", "markers": ["related_party_payment"],
                "comparator": "<=", "threshold": 0.05},
    }},
    "B1": {"company": "Ekibastuz Energy JSC", "account_id": "ACC-7201", "covenants": {
        "6.1": {"kind": "ratio", "numerator": ["ebitda"], "denominator": ["interest_expense"],
                "comparator": ">=", "threshold": 2.00},
        "6.2": {"kind": "max_of_threshold", "markers": ["payroll", "utilities"],
                "comparator": "<=", "threshold": 1_500_000.00,
                "notes": "Берётся БОЛЬШАЯ из двух статей по отдельности, не сумма"},
        "6.3": {"kind": "sum_threshold", "markers": ["related_party_payment"],
                "comparator": "<=", "threshold": 500_000.00},
    }},
    "B4": {"company": "Shymkent Refinery JSC", "account_id": "ACC-7204", "covenants": {
        "6.1": {"kind": "sum_threshold_q4", "markers": ["revenue"],
                "comparator": ">=", "threshold": 3_500_000.00, "notes": "Только 4-й квартал"},
        "6.2": {"kind": "sum_threshold", "markers": ["capex"],
                "comparator": "<=", "threshold": 2_000_000.00},
        "6.3": {"kind": "sum_threshold", "markers": ["related_party_payment"],
                "comparator": "<=", "threshold": 500_000.00},
    }},
}
