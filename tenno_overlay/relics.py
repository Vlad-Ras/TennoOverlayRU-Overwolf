"""Relic drop probabilities from the community mirror of official Warframe drop data."""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from .net import fetch
from dataclasses import dataclass
from pathlib import Path

from .market import Market, MarketError
from .recognition import normalize

TIERS = {"lith": "Lith", "лит": "Lith", "мезо": "Meso", "meso": "Meso",
         "нео": "Neo", "neo": "Neo", "акси": "Axi", "axi": "Axi"}
STATES = {"Нетронутая": "Intact", "Необычная": "Exceptional",
          "Безупречная": "Flawless", "Сияющая": "Radiant"}
SOURCES = (
    "https://drops.warframestat.us/data/relics/{tier}/{code}.json",
    "https://raw.githubusercontent.com/WFCD/warframe-drop-data/main/data/relics/{tier}/{code}.json",
)


@dataclass(frozen=True)
class RelicName:
    tier: str
    code: str

    @property
    def label(self) -> str:
        return f"{self.tier} {self.code}"


@dataclass(frozen=True)
class RelicDrop:
    name: str
    chance: float
    rarity: str


@dataclass(frozen=True)
class ValuedDrop:
    drop: RelicDrop
    buy_price: float | None
    sell_price: float | None
    ducats: int | None


@dataclass(frozen=True)
class RelicValue:
    name: RelicName
    state: str
    drops: tuple[ValuedDrop, ...]

    @property
    def expected_buy(self) -> float:
        return sum(d.drop.chance / 100 * (d.buy_price or 0) for d in self.drops)

    @property
    def expected_ducats(self) -> float:
        return sum(d.drop.chance / 100 * (d.ducats or 0) for d in self.drops)

    @property
    def price_coverage(self) -> float:
        return sum(d.drop.chance for d in self.drops if d.buy_price is not None)

    @property
    def ducat_coverage(self) -> float:
        return sum(d.drop.chance for d in self.drops if d.ducats is not None)


_CYRILLIC = str.maketrans("АВСЕНКМОРТХУ", "ABCEHKMOPTX Y".replace(" ", ""))
_RELIC = re.compile(r"\b(lith|лит|meso|мезо|neo|нео|axi|акси)\s+([a-zа-я]\s*\d{1,3})\b", re.I)


def parse_relic_names(text: str, limit: int = 4) -> list[RelicName]:
    found = []
    for match in _RELIC.finditer(text):
        tier = TIERS[match.group(1).lower()]
        code = match.group(2).upper().replace(" ", "").translate(_CYRILLIC)
        value = RelicName(tier, code)
        if value not in found:
            found.append(value)
    return found[:limit]


def parse_relic_drops(raw: object, state: str) -> tuple[RelicDrop, ...]:
    if not isinstance(raw, dict):
        raise ValueError("Некорректные данные реликвии")
    rewards = raw.get("rewards", {})
    if isinstance(rewards, dict):
        rewards = rewards.get(state)
    elif isinstance(rewards, list):
        rewards = [r for r in rewards if raw.get("state") == state]
    if not isinstance(rewards, list) or not rewards:
        raise ValueError("Для выбранной реликвии нет списка наград")
    result = []
    for item in rewards:
        if not isinstance(item, dict):
            continue
        name, chance = item.get("itemName"), item.get("chance")
        if name and type(chance) in (int, float) and 0 <= chance <= 100:
            result.append(RelicDrop(str(name), float(chance), str(item.get("rarity", ""))))
    if not result:
        raise ValueError("Нет корректных шансов выпадения наград")
    return tuple(result)


class RelicSource:
    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir / "relics"

    def load(self, relic: RelicName, state: str = "Intact") -> tuple[RelicDrop, ...]:
        if relic.tier not in {"Lith", "Meso", "Neo", "Axi"} or not re.fullmatch(r"[A-Z]\d{1,3}", relic.code):
            raise ValueError("Некорректное имя реликвии")
        if state not in STATES.values():
            raise ValueError("Неизвестное качество реликвии")
        path = self.cache_dir / f"{relic.tier}_{relic.code}.json"
        if path.exists() and time.time() - path.stat().st_mtime < 7 * 86400:
            try:
                return parse_relic_drops(json.loads(path.read_text(encoding="utf-8")), state)
            except (OSError, ValueError):
                pass
        error = None
        for source in SOURCES:
            try:
                request = urllib.request.Request(
                    source.format(tier=relic.tier, code=relic.code),
                    headers={"User-Agent": "TennoOverlayRU/0.12 (relic planner)"})
                data = fetch(request, timeout=10)
                result = parse_relic_drops(data, state)
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                temp = path.with_suffix(".tmp")
                temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                os.replace(temp, path)
                return result
            except (OSError, ValueError) as exc:
                error = exc
        if path.exists():
            return parse_relic_drops(json.loads(path.read_text(encoding="utf-8")), state)
        raise RuntimeError(f"Не удалось загрузить награды {relic.label}: {error}")


def value_relic(relic: RelicName, state: str, source: RelicSource, market: Market) -> RelicValue:
    drops = source.load(relic, state)
    names = {normalize(item.name_en): item for item in market.items()}
    valued = []
    for drop in drops:
        item = names.get(normalize(drop.name))
        prices = None
        if item:
            try:
                prices = market.order_prices(item.slug)
            except MarketError:
                pass
        valued.append(ValuedDrop(drop,
                                 prices.highest_buy if prices else None,
                                 prices.lowest_sell if prices else None,
                                 item.ducats if item else None))
    return RelicValue(relic, state, tuple(valued))


def summary_line(value: RelicValue) -> str:
    coverage = value.price_coverage
    if coverage <= 0:
        price = "цен скупки нет"
    elif coverage < 99:
        price = f"от {value.expected_buy:.1f} пл. (цены для {coverage:g}% шанса)"
    else:
        price = f"{value.expected_buy:.1f} пл."
    if value.ducat_coverage <= 0:
        ducats = "эквивалент дукатов неизвестен"
    elif value.ducat_coverage < 99:
        ducats = (f"от {value.expected_ducats:.1f} дукатов при сдаче награды "
                  f"(данные для {value.ducat_coverage:g}% шанса)")
    else:
        ducats = f"{value.expected_ducats:.1f} дукатов при сдаче награды"
    return f"{value.name.label}: {price}; {ducats}"


def squad_value(value, players):
    """Expected highest known bid for independent rolls of identical relics."""
    if players not in (1,2,3,4):
        raise ValueError("От одного до четырёх игроков")
    total = sum(d.drop.chance for d in value.drops)
    if not 99 <= total <= 101:
        raise ValueError("Неполная таблица выпадения")
    cdf = expected = 0.0
    for d in sorted(value.drops, key=lambda x:x.buy_price or 0):
        end = cdf + d.drop.chance/total
        expected += (end**players - cdf**players)*(d.buy_price or 0)
        cdf = end
    return expected
