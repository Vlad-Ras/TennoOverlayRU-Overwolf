"""Local progress: ownership, rank and quantities are independent of public item data."""
from __future__ import annotations

import json
import os
from pathlib import Path

_KEEP_HISTORY = object()


class Collection:
    def __init__(self, path: Path):
        self.path = path
        self.items: dict[str, dict] = {}
        self.parts: dict[str, int] = {}
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("version") != 1:
                raise ValueError("Неподдерживаемая версия файла коллекции")
            self.items = data.get("items", {})
            self.parts = data.get("parts", {})

    def item(self, key: str) -> dict:
        return self.items.get(key, {})

    def quantity(self, key: str) -> int:
        return self.parts.get(key, 0)

    def set_item(self, key: str, *, owned: bool, rank: int | None,
                 mastered: bool, favorite: bool = False, foundry: str | None = None,
                 highest_rank: int | None | object = _KEEP_HISTORY,
                 mastery_rank: int | None | object = _KEEP_HISTORY):
        if rank is not None and not 0 <= rank <= 40:
            raise ValueError("Уровень должен быть от 0 до 40")
        if highest_rank is _KEEP_HISTORY:
            # Old v1 files only have `rank`; retain it as the best known observation.
            previous = self.item(key)
            highest_rank = previous.get("highest_rank", previous.get("rank"))
            if rank is not None:
                highest_rank = max(rank, highest_rank) if highest_rank is not None else rank
        if highest_rank is not None and (type(highest_rank) is not int or not 0 <= highest_rank <= 40):
            raise ValueError("Наибольший достигнутый уровень должен быть от 0 до 40")
        if rank is not None and highest_rank is not None and rank > highest_rank:
            raise ValueError("Текущий уровень не может быть выше наибольшего достигнутого")
        if rank is not None and highest_rank is None:
            raise ValueError("Укажите наибольший достигнутый уровень")
        if mastery_rank is _KEEP_HISTORY:
            mastery_rank = self.item(key).get("mastery_rank")
        if mastery_rank is not None and (type(mastery_rank) is not int or not 0 <= mastery_rank <= 40):
            raise ValueError("Подтверждённый ранг мастерства должен быть от 0 до 40")
        if mastery_rank is not None and (highest_rank is None or mastery_rank > highest_rank):
            raise ValueError("Подтверждённый ранг не может быть выше наибольшего достигнутого")
        if foundry is not None and foundry not in ("none", "building", "ready"):
            raise ValueError("Неизвестный этап кузницы")
        state = foundry if foundry is not None else self.item(key).get("foundry", "none")
        self.items[key] = {**self.item(key), "owned": bool(owned), "rank": rank,
                           "highest_rank": highest_rank,
                           "mastery_rank": mastery_rank,
                           "mastered": bool(mastered), "favorite": bool(favorite),
                           "foundry": "none" if owned else state}
        if self.items[key]["foundry"] != "building":
            self.items[key].pop("finish_at",None)
        self.save()

    def set_quantity(self, key: str, count: int):
        if count < 0:
            raise ValueError("Количество не может быть отрицательным")
        if count:
            self.parts[key] = count
        else:
            self.parts.pop(key, None)
        self.save()

    def apply_scan(self, found):
        """Import reviewed OCR matches, keeping larger known quantities and mastery history."""
        backup = self.path.with_suffix(".pre-import.json")
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_text(json.dumps({"version": 1, "items": self.items,
                                      "parts": self.parts}, ensure_ascii=False, indent=2),
                          encoding="utf-8")
        for match in found:
            if match.kind == "Предмет":
                existing = self.items.get(match.key, {})
                self.items[match.key] = {**existing, "owned": True}
            elif match.kind in ("Часть", "Чертёж детали"):
                self.parts[match.key] = max(self.parts.get(match.key, 0), match.count)
        self.save()

    def undo_last_scan(self) -> bool:
        backup = self.path.with_suffix(".pre-import.json")
        if not backup.exists():
            return False
        data = json.loads(backup.read_text(encoding="utf-8"))
        if data.get("version") != 1:
            raise ValueError("Неверная резервная копия импорта")
        self.items, self.parts = data["items"], data["parts"]
        self.save()
        backup.unlink()
        return True

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps({"version": 1, "items": self.items,
                                    "parts": self.parts}, ensure_ascii=False, indent=2),
                        encoding="utf-8")
        os.replace(temp, self.path)
