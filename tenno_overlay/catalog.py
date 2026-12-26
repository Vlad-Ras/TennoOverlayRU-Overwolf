"""Public Warframe item catalog; personal progress never leaves this computer."""
from __future__ import annotations

import json
import os
import time
import urllib.request
from .net import fetch
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

SOURCES = (
    "https://raw.githubusercontent.com/WFCD/warframe-items/master/data/json/",
    "https://cdn.jsdelivr.net/gh/WFCD/warframe-items@master/data/json/",
)
CATEGORIES = {
    "Warframes": "Фреймы",
    "Primary": "Основное оружие",
    "Secondary": "Вторичное оружие",
    "Melee": "Ближний бой",
    "Arch-Gun": "Арч оружие",
    "Arch-Melee": "Арч ближний бой",
    "Sentinels": "Стражи",
    "SentinelWeapons": "Оружие стражей",
    "Pets": "Питомцы",
}


@dataclass(frozen=True)
class Part:
    key: str
    name: str
    required: int
    drops: tuple[str, ...] = ()
    role: str = "component"


@dataclass(frozen=True)
class Equipment:
    key: str
    name: str
    name_en: str
    category: str
    parts: tuple[Part, ...]
    drops: tuple[str, ...] = ()
    vaulted: bool = False
    masterable: bool = True
    mastery_required: int | None = None
    build_time_seconds: int | None = None
    max_rank: int | None = 30
    needs_mastery_rank: bool = False


def _localized(translations: dict, key: str, fallback: str) -> str:
    entry = translations.get(key, {})
    if isinstance(entry, dict):
        entry = entry.get("ru", entry)
        if isinstance(entry, dict):
            return entry.get("name") or fallback
    return fallback


def _drops(raw: object) -> tuple[str, ...]:
    if not isinstance(raw, list):
        return ()
    result = []
    for drop in raw:
        if not isinstance(drop, dict) or not drop.get("location"):
            continue
        location = str(drop["location"])
        rotation = drop.get("rotation")
        chance = drop.get("chance")
        suffix = f" · ротация {rotation}" if rotation else ""
        if type(chance) in (int, float):
            suffix += f" · {chance:g}%"
        label = location + suffix
        if label not in result:
            result.append(label)
    return tuple(result)


def _needs_mastery_rank(category: str, key: str, name: str) -> bool:
    """Modular identities require a separate user-verified rank for mastery."""
    if category == "Melee" and "/ModularMelee" in key:
        return True  # Zaw strike.
    if category == "Pets":
        return ("/MoaPets/MoaPetParts/MoaPetHead" in key
                or "/ZanukaPets/ZanukaPetParts/ZanukaPetPartHead" in key
                or name.endswith(("Predasite", "Vulpaphyla")))
    return False


def parse_catalog(category_data: dict[str, list], components: list,
                  translations: dict) -> list[Equipment]:
    by_key = {entry["uniqueName"]: entry for entry in components
              if isinstance(entry, dict) and entry.get("uniqueName")}
    result = []
    for category, entries in category_data.items():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            key, name = entry.get("uniqueName"), entry.get("name")
            if not key or not name or entry.get("masterable") is False:
                continue
            parts = []
            for ref in entry.get("components") or []:
                if not isinstance(ref, dict) or not ref.get("uniqueName"):
                    continue
                part_key = ref["uniqueName"]
                full = by_key.get(part_key, ref)
                label_en = full.get("name") or part_key.rsplit("/", 1)[-1]
                label = _localized(translations, part_key, label_en)
                count = ref.get("itemCount", 1)
                count = count if type(count) is int and count > 0 else 1
                if part_key.rsplit("/", 1)[-1].endswith("Blueprint"):
                    role = "main_blueprint"
                elif (category == "Warframes" and label_en.casefold() in
                      {"chassis", "neuroptics", "systems"}):
                    role = "crafted_component"
                elif "/MiscItems/" in part_key:
                    role = "resource"
                else:
                    role = "component"
                parts.append(Part(part_key, label, count, _drops(full.get("drops")), role))
            rank = entry.get("masteryReq")
            build_time = entry.get("buildTime")
            level_cap = entry.get("maxLevelCap")
            max_rank = (30 if level_cap is None else level_cap
                        if type(level_cap) is int and 1 <= level_cap <= 40 else None)
            result.append(Equipment(
                key, _localized(translations, key, name), name,
                CATEGORIES.get(category, category), tuple(parts), _drops(entry.get("drops")),
                entry.get("vaulted") is True, entry.get("masterable") is not False,
                rank if type(rank) is int else None,
                build_time if type(build_time) is int and build_time >= 0 else None,
                max_rank, _needs_mastery_rank(category, key, name),
            ))
    return sorted(result, key=lambda item: (item.category, item.name.casefold()))


class CatalogSource:
    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir / "catalog"

    def _fetch(self, filename: str, *, force: bool = False) -> object:
        path = self.cache_dir / filename.replace("/", "_")
        if path.exists() and not force and time.time() - path.stat().st_mtime < 7 * 86400:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        last_error = None
        for base in SOURCES:
            try:
                request = urllib.request.Request(base + filename,
                                                 headers={"User-Agent": "TennoOverlayRU/0.12 (catalog)"})
                data = fetch(request, timeout=12)
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                import threading
                temp = path.with_suffix(f".{threading.get_ident()}.tmp")
                temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                os.replace(temp, path)
                return data
            except (OSError, ValueError) as exc:
                last_error = exc
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        raise RuntimeError(f"Не удалось загрузить каталог {filename}: {last_error}")

    def load(self, *, force: bool = False) -> list[Equipment]:
        files = [*(f"{category}.json" for category in CATEGORIES),
                 "Components.json", "i18n/ru.json"]
        with ThreadPoolExecutor(max_workers=5) as executor:
            downloaded = list(executor.map(lambda filename: self._fetch(filename, force=force), files))
        data = dict(zip(CATEGORIES, downloaded[:len(CATEGORIES)]))
        components, translations = downloaded[-2:]
        if not isinstance(components, list) or not isinstance(translations, dict):
            raise RuntimeError("Каталог вернул неожиданный формат данных")
        return parse_catalog(data, components, translations)
