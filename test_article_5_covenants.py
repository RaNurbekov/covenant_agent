import sys
sys.path.insert(0, "src")

from run_pipeline import _extract_covenants_article_text
from covenant_spec_extractor import split_covenant_clauses

DOC_WITH_ARTICLE_5_COVENANTS = """
Halyk Bank of Kazakhstan JSC
ДОГОВОР БАНКОВСКОГО ЗАЙМА
г. Алматы · от 1 января 2025 года

между Test Borrower JSC (account ACC-8801) и Halyk Bank of Kazakhstan JSC.

Содержание
Статья 4 Подтверждающие обязательства
Статья 5 Финансовые ковенанты
Статья 6 Ограничительные обязательства

Статья 4 — Подтверждающие обязательства
Заёмщик обязуется вести учётные записи...

Статья 5
Финансовые ковенанты

Пункт 5.1  Максимальная долговая нагрузка. Заёмщик обеспечивает, чтобы
отношение долга к EBITDA не превышало 3.50x.

Пункт 5.2  Минимальная выручка. Заёмщик поддерживает выручку не менее
$4,000,000.00.

Пункт 5.3  Максимальные платежи связанным сторонам. Совокупные платежи
связанным сторонам не должны превышать $200,000.00.

Статья 6
Ограничительные обязательства
Заёмщик не вправе привлекать дополнительную задолженность...
"""


def test_finds_covenants_article_by_title_not_number():
    article_text = _extract_covenants_article_text(DOC_WITH_ARTICLE_5_COVENANTS)
    assert article_text is not None, "не нашли статью с ковенантами вообще"
    assert "Пункт 5.1" in article_text
    assert "Пункт 5.3" in article_text
    assert "Ограничительные обязательства" not in article_text, \
        "граница должна была отсечь Статью 6, а не включить её текст"
    print("OK: статья с ковенантами найдена по названию, граница на Статье 6 сработала")


def test_clauses_split_correctly_for_article_5():
    article_text = _extract_covenants_article_text(DOC_WITH_ARTICLE_5_COVENANTS)
    clauses = split_covenant_clauses(article_text)
    assert set(clauses.keys()) == {"5.1", "5.2", "5.3"}, \
        f"ожидались 5.1/5.2/5.3, получили {clauses.keys()}"
    assert "долговая нагрузка" in clauses["5.1"]
    assert "связанным сторонам" in clauses["5.3"]
    print("OK: пункты 5.1/5.2/5.3 корректно разобраны — старый код (искал жёстко "
          "'Пункт 6.1') такой договор вообще не нашёл бы")


if __name__ == "__main__":
    test_finds_covenants_article_by_title_not_number()
    test_clauses_split_correctly_for_article_5()
