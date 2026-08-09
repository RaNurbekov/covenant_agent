import sys
sys.path.insert(0, "src")

from document_classifier import classify_documents, group_by_scenario
from covenant_spec_extractor import split_covenant_clauses

ENGLISH_LOAN_AGREEMENT = """
Halyk Bank of Kazakhstan JSC
BANK LOAN AGREEMENT
Senior Secured Loan
Almaty · dated 1 January 2025

THIS BANK LOAN AGREEMENT is entered into between Test Company JSC
(account ACC-9901) and Halyk Bank of Kazakhstan JSC as Lender.

Article 6
Financial Covenants

Clause 6.1  Maximum Leverage Ratio. The Borrower shall ensure that the
ratio of Debt to EBITDA does not exceed 3.00x for the period.

Clause 6.2  Minimum Revenue. The Borrower shall maintain aggregate
revenue of not less than $5,000,000.00 for the period.

Article 7
Restrictive Covenants
"""


def test_english_document_classified_as_loan_agreement():
    classified = classify_documents([("test_en.pdf", ENGLISH_LOAN_AGREEMENT)])
    doc = classified["test_en.pdf"]
    assert "loan_agreement" in doc.doc_types, f"английский договор не распознан: {doc.doc_types}"
    assert "ACC-9901" in doc.account_ids
    print("OK: англоязычный договор корректно распознан как loan_agreement")


def test_english_clauses_split_correctly():
    scenario = group_by_scenario(
        classify_documents([("test_en.pdf", ENGLISH_LOAN_AGREEMENT)]), "ACC-9901",
    )
    assert scenario.current_loan_agreement is not None

    import re
    text = scenario.current_loan_agreement.text
    m61 = re.compile(r"(?:Пункт|Clause|Section|Item)\s+6\.1\s+", re.IGNORECASE).search(text)
    assert m61 is not None, "не нашли 'Clause 6.1' в английском тексте"
    m7 = re.compile(r"(?:Статья|Article|Section)\s+7\b", re.IGNORECASE).search(text, m61.start())
    article6_text = text[m61.start(): m7.start() if m7 else None]

    clauses = split_covenant_clauses(article6_text)
    assert set(clauses.keys()) == {"6.1", "6.2"}, f"ожидались 6.1 и 6.2, получили {clauses.keys()}"
    assert "Leverage Ratio" in clauses["6.1"]
    assert "Minimum Revenue" in clauses["6.2"]
    print("OK: английские 'Clause 6.1'/'Clause 6.2' корректно разбиты, "
          "граница на 'Article 7' сработала")


if __name__ == "__main__":
    test_english_document_classified_as_loan_agreement()
    test_english_clauses_split_correctly()
