"""Simple next actions for equipment that has not been marked mastered."""
from __future__ import annotations

from dataclasses import dataclass

from .catalog import Equipment
from .collection import Collection
from .crafting import foundry_action


@dataclass(frozen=True)
class MasteryTarget:
    equipment: Equipment
    action: str
    rank: int | None
    highest_rank: int | None
    missing: int
    earned_points: int | None = None
    remaining_points: int | None = None


def mastery_points(item: Equipment, progress: dict) -> tuple[int | None, int | None]:
    """Known gear points only; never infer an unobserved rank or gilding."""
    cap = item.max_rank
    if not item.masterable or cap is None:
        return None, None
    rank = (progress.get("mastery_rank") if item.needs_mastery_rank else
            progress.get("highest_rank", progress.get("rank")))
    if type(rank) is not int or not 0 <= rank <= cap:
        return None, None
    per_rank = (200 if item.category in ("Фреймы", "Стражи", "Питомцы") else
                100 if item.category in ("Основное оружие", "Вторичное оружие",
                                         "Ближний бой", "Арч оружие", "Арч ближний бой",
                                         "Оружие стражей") else None)
    if per_rank is None:
        return None, None
    return rank * per_rank, (cap - rank) * per_rank


def mastery_coverage(equipment: list[Equipment], collection: Collection) -> tuple[int, int, int, int]:
    """Earned, still available, measured types, unknown types in this catalog."""
    earned = remaining = measured = unknown = 0
    for item in equipment:
        if not item.masterable:
            continue
        got, left = mastery_points(item, collection.item(item.key))
        if got is None or left is None:
            unknown += 1
        else:
            earned += got
            remaining += left
            measured += 1
    return earned, remaining, measured, unknown


def mastery_targets(equipment: list[Equipment], collection: Collection) -> list[MasteryTarget]:
    result = []
    for item in equipment:
        progress = collection.item(item.key)
        if not item.masterable:
            continue
        earned, remaining = mastery_points(item, progress)
        if progress.get("mastered") and (remaining is None or remaining == 0):
            continue
        action, missing = foundry_action(item, collection)
        if remaining == 0:
            action = "Отметить прокачку"
        elif progress.get("mastered") and remaining:
            action = "Проверить ранг"
        result.append(MasteryTarget(item, action, progress.get("rank"),
                                    progress.get("highest_rank", progress.get("rank")),
                                    missing, earned, remaining))
    priority = {"Отметить прокачку": 0, "Проверить ранг": 0, "Забрать": 1,
                "Прокачать": 2, "Проверить сборку": 3, "Дождаться": 4, "Добыть": 5}
    return sorted(result, key=lambda target: (priority[target.action],
                                               target.equipment.category,
                                               target.equipment.name.casefold()))
