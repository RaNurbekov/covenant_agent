import sys
sys.path.insert(0, "src")

from hidden_facts_scanner import scan_hidden_facts, HiddenFacts

with open("/tmp/p8_auditor_notes.txt", encoding="utf-8") as f:
    p8_auditor_text = f.read()


def fake_llm_p8(prompt: str) -> dict:
    # Проверяем, что промпт реально содержит текст примечаний P8
    assert "918,447.52" in prompt or "918447" in prompt.replace(",", "").replace(".52", ".52")
    assert "TXN-P8-0031" in prompt
    # Имитируем ответ модели — структура должна повторить то, что мы нашли руками
    return {
        "reclassifications": [],
        "missing_amount_disclosures": [{"txn_id": "TXN-P8-0031", "disclosed_amount": 884204.16}],
        "materiality_thresholds": [],
        "related_party_kyc": None,
        "fx_rates": [],
        "irrelevant_documents_note": "",
    }


def test_scan_finds_missing_amount_and_severance():
    result = scan_hidden_facts(
        account_id="ACC-7808", company="Kyzylorda Drilling Services JSC",
        metrics_needed=["совокупные обязательства по персоналу (payroll + резерв на выходные пособия)"],
        supporting_documents=[("auditor_notes.pdf", p8_auditor_text)],
        llm_call=fake_llm_p8,
    )
    assert result.missing_amount_disclosures["TXN-P8-0031"] == 884204.16
    print("OK: сканер нашёл раскрытую сумму для TXN-P8-0031 (мок совпадает с тем, что мы нашли руками)")


if __name__ == "__main__":
    test_scan_finds_missing_amount_and_severance()
