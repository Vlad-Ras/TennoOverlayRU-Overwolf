"""Conservative OCR matching: a screenshot can add known items, never erase progress."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .catalog import Equipment
from .crafting import component_blueprint_key
from .recognition import normalize

_QUANTITY_SUFFIX = re.compile(r"\s*[×xх]\s*(\d{1,5})\s*$", re.I)
_QUANTITY_PREFIX = re.compile(r"^\s*(\d{1,5})\s*[×xх]\s*", re.I)


@dataclass(frozen=True)
class Found:
    kind: str
    key: str
    name: str
    count: int


def _add(index: dict[str, list[Found]], text: str, found: Found):
    key = normalize(text)
    if len(key) >= 2 and found not in index.setdefault(key, []):
        index[key].append(found)


def scan_text(text: str, catalog: list[Equipment]) -> tuple[list[Found], list[str]]:
    index: dict[str, list[Found]] = {}
    for item in catalog:
        for label in {item.name, item.name_en}:
            _add(index, label, Found("Предмет", item.key, item.name, 1))
        for part in item.parts:
            label = f"{item.name} {part.name}"
            for variant in {part.name, label, f"{part.name} {item.name}",
                            f"{item.name_en} {part.name}"}:
                _add(index, variant, Found("Часть", part.key, label, 1))
            if part.role == "crafted_component":
                for variant in {f"{item.name} {part.name} чертёж",
                                f"Чертёж {part.name} {item.name}",
                                f"{item.name_en} {part.name} Blueprint"}:
                    _add(index, variant, Found("Чертёж детали", component_blueprint_key(part),
                                               f"Чертёж: {label}", 1))
    results: dict[tuple[str, str], Found] = {}
    unknown = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        count = 1
        suffix = _QUANTITY_SUFFIX.search(line)
        prefix = _QUANTITY_PREFIX.search(line)
        if suffix:
            count, line = int(suffix.group(1)), line[:suffix.start()]
        elif prefix:
            count, line = int(prefix.group(1)), line[prefix.end():]
        if not 1 <= count <= 99999:
            unknown.append(raw)
            continue
        candidates = index.get(normalize(line), [])
        # "Blueprint", "Chassis" etc. can refer to many different parts.
        unique = {(candidate.kind, candidate.key): candidate for candidate in candidates}
        if len(unique) != 1:
            unknown.append(raw)
            continue
        candidate = next(iter(unique.values()))
        found = Found(candidate.kind, candidate.key, candidate.name, count)
        identity = (found.kind, found.key)
        if identity not in results or results[identity].count < count:
            results[identity] = found
    return list(results.values()), unknown
