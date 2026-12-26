"""Count tradable sets using the market's explicit member IDs and local quantities."""
from __future__ import annotations

from dataclasses import dataclass

from .collection import Collection
from .recognition import Item


@dataclass(frozen=True)
class SetPart:
    item: Item
    required: int
    owned: int

    @property
    def missing(self) -> int:
        return max(0, self.required - self.owned)


@dataclass(frozen=True)
class SetStatus:
    root: Item
    parts: tuple[SetPart, ...]
    complete: int

    @property
    def missing(self) -> int:
        return sum(part.missing for part in self.parts)

    @property
    def owned_parts(self) -> int:
        return sum(min(part.owned, part.required) for part in self.parts)


def build_sets(items: list[Item], collection: Collection) -> list[SetStatus]:
    """Only return sets whose entire membership has a usable inventory key."""
    by_id = {item.item_id: item for item in items if item.item_id}
    result = []
    for root in items:
        if not root.set_root or not root.set_parts:
            continue
        members = [by_id.get(item_id) for item_id in root.set_parts if item_id != root.item_id]
        if not members or any(member is None or not member.game_ref for member in members):
            continue
        parts = tuple(SetPart(member, member.quantity_in_set,
                              collection.quantity(member.game_ref)) for member in members)
        result.append(SetStatus(root, parts,
                                min(part.owned // part.required for part in parts)))
    return sorted(result, key=lambda status: status.root.name_ru.casefold())
