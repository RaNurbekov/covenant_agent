"""
Сборщик submission.json.

Правило из CASE_ru.md, которое легко случайно нарушить: "Вы НЕ создаёте
ключи — вы заполняете три пустых поля в каждой готовой ячейке." Поэтому
этот модуль ВСЕГДА берёт структуру (список scenario_id и covenant_number)
из submission_template.json, а не из своих внутренних данных — если агент
не смог посчитать какую-то ячейку, она останется null, а не пропадёт и не
появится лишняя. Повреждённый JSON или ключи не по шаблону = 0 баллов за
затронутые ячейки (см. CASE_ru.md, раздел "Оценка").
"""

from __future__ import annotations
import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional


class SubmissionBuildError(Exception):
    pass


@dataclass
class CellResult:
    status: Optional[str]              # "COMPLIANT" | "BREACH" | None (не удалось посчитать)
    actual: Optional[Decimal]
    evidence_txn_id: Optional[str]


def build_submission(
    template_path: str,
    results: dict[tuple[str, str], CellResult],
    team: str,
    contact_email: str,
    model: str,
    output_path: str,
) -> dict:
    """results: {(scenario_id, covenant_number): CellResult}. Ячейки, для
    которых нет результата в results, остаются null (не считались,
    но НЕ пропадают из JSON — пустая ячейка тоже участвует в оценке,
    просто получает 0, как явно написано в CASE_ru.md)."""
    with open(template_path, encoding="utf-8") as f:
        template = json.load(f)

    expected_scenarios = set(template["answers"].keys())
    filled_scenarios = {s for s, _ in results.keys()}
    unexpected = filled_scenarios - expected_scenarios
    if unexpected:
        raise SubmissionBuildError(
            f"results содержит scenario_id, которых нет в шаблоне: {unexpected} — "
            f"это создаёт лишние ключи, что запрещено правилами"
        )

    output = {
        "team": team,
        "contact_email": contact_email,
        "model": model,
        "answers": {},
    }

    total_cells = 0
    filled_cells = 0

    for scenario_id, covenants in template["answers"].items():
        output["answers"][scenario_id] = {}
        for cov_num in covenants.keys():
            total_cells += 1
            result = results.get((scenario_id, cov_num))
            if result is None or result.status is None:
                output["answers"][scenario_id][cov_num] = {
                    "status": None, "actual": None, "evidence_txn_id": None,
                }
                continue
            filled_cells += 1
            output["answers"][scenario_id][cov_num] = {
                "status": result.status,
                "actual": float(result.actual) if result.actual is not None else None,
                "evidence_txn_id": result.evidence_txn_id,
            }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"submission.json собран: {filled_cells}/{total_cells} ячеек заполнено, "
          f"{total_cells - filled_cells} остались null (0 баллов, но JSON валиден)")

    return output


def validate_against_template_structure(submission_path: str, template_path: str) -> None:
    """Финальная проверка перед отправкой: точное совпадение множества ключей.
    Ловит именно то, что CASE_ru.md называет причиной обнуления ячеек:
    переименованные/добавленные/пропущенные ключи, невалидный JSON."""
    with open(template_path, encoding="utf-8") as f:
        template = json.load(f)
    with open(submission_path, encoding="utf-8") as f:
        submission = json.load(f)  # упадёт само, если JSON повреждён

    for key in ("team", "contact_email", "model", "answers"):
        if key not in submission:
            raise SubmissionBuildError(f"В submission.json отсутствует верхнеуровневое поле {key!r}")

    if set(submission["answers"].keys()) != set(template["answers"].keys()):
        missing = set(template["answers"].keys()) - set(submission["answers"].keys())
        extra = set(submission["answers"].keys()) - set(template["answers"].keys())
        raise SubmissionBuildError(f"Несовпадение scenario_id: пропущены={missing}, лишние={extra}")

    for scenario_id, covenants in template["answers"].items():
        sub_covenants = submission["answers"][scenario_id]
        if set(sub_covenants.keys()) != set(covenants.keys()):
            raise SubmissionBuildError(
                f"{scenario_id}: несовпадение номеров пунктов — "
                f"ожидалось {set(covenants.keys())}, получено {set(sub_covenants.keys())}"
            )
        for cov_num, cell in sub_covenants.items():
            if set(cell.keys()) != {"status", "actual", "evidence_txn_id"}:
                raise SubmissionBuildError(
                    f"{scenario_id}/{cov_num}: неверный набор полей в ячейке: {set(cell.keys())}"
                )
            if cell["status"] is not None and cell["status"] not in ("COMPLIANT", "BREACH"):
                raise SubmissionBuildError(
                    f"{scenario_id}/{cov_num}: status={cell['status']!r} — должно быть "
                    f"ровно 'COMPLIANT'/'BREACH'/null, иначе вся ячейка = 0 по правилам"
                )
    print("OK: структура submission.json точно совпадает с шаблоном, все status валидны")
