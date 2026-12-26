from __future__ import annotations

import json
import os
import threading
import time
import urllib.parse
import urllib.request
from .net import fetch
from dataclasses import dataclass
from pathlib import Path

from .recognition import Item

BASE = "https://api.warframe.market/v2"


class MarketError(RuntimeError):
    pass


@dataclass(frozen=True)
class OrderPrices:
    """Current offers for one item, expressed in platinum per item."""

    highest_buy: float | None
    lowest_sell: float | None


def _unit_prices(orders: object) -> list[float]:
    if not isinstance(orders, list):
        return []
    prices = []
    for order in orders:
        if not isinstance(order, dict):
            continue
        platinum = order.get("platinum")
        per_trade = order.get("perTrade", 1)
        if (type(platinum) is int and platinum > 0
                and type(per_trade) is int and per_trade > 0):
            prices.append(platinum / per_trade)
    return prices


class Market:
    def __init__(self, cache_dir: Path | None = None):
        if cache_dir is None:
            cache_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "TennoOverlayRU"
        self.cache_dir = cache_dir
        self._orders = {}
        self._prices: dict[str, tuple[float, OrderPrices]] = {}
        self._last_request = 0.0
        self._index_lock = threading.Lock()
        self._request_lock = threading.Lock()

    def _request(self, path: str) -> object:
        # The public limit is 3 req/s. Use a larger interval and cache prices.
        with self._request_lock:
            delta = time.monotonic() - self._last_request
            if delta < 0.5:
                time.sleep(0.5 - delta)
            self._last_request = time.monotonic()
            request = urllib.request.Request(
                BASE + path,
                headers={
                    "User-Agent": "TennoOverlayRU/0.12 (Russian local overlay)",
                    "Language": "ru",
                    "Platform": "pc",
                    "Crossplay": "true",
                    "Accept": "application/json",
                },
            )
            try:
                envelope = fetch(request, timeout=7)
            except Exception as exc:
                raise MarketError(f"Нет ответа Warframe.market: {exc}") from exc
        if envelope.get("error") or envelope.get("data") is None:
            raise MarketError("Warframe.market вернул ошибку API")
        return envelope["data"]

    def items(self) -> list[Item]:
        with self._index_lock:
            return self._items()

    def _items(self):
        cache = self.cache_dir / "items.json"
        data = None
        if cache.exists():
            try:
                if time.time() - cache.stat().st_mtime < 24 * 3600:
                    data = json.loads(cache.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        if data is None:
            try:
                data = self._request("/items")
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                if not isinstance(data, list) or not data:
                    raise MarketError("Пустой каталог рынка")
                temp = cache.with_suffix(".tmp")
                temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                temp.replace(cache)
            except MarketError:
                if not cache.exists():
                    raise
                data = json.loads(cache.read_text(encoding="utf-8"))
        return self.parse_items(data)

    @staticmethod
    def parse_items(data):
        result = []
        for item in data:
            i18n = item.get("i18n") or {}
            en = (i18n.get("en") or {}).get("name", "")
            ru = (i18n.get("ru") or {}).get("name", en)
            if item.get("slug") and (ru or en):
                count = item.get("quantityInSet", 1)
                result.append(Item(item["slug"], ru or en, en or ru,
                                   item.get("ducats"), item.get("gameRef"), item.get("id"),
                                   item.get("setRoot") is True or "set" in (item.get("tags") or []),
                                   tuple(item.get("setParts") or ()),
                                   count if type(count) is int and count > 0 else 1,
                                   (i18n.get("en") or {}).get("icon") or ""))
        return result

    def members(self, slug):
        import re
        if not re.fullmatch(r"[a-z0-9_-]+", slug):
            raise MarketError("Некорректный набор")
        path = self.cache_dir / "sets" / (slug+".json")
        if path.exists() and time.time()-path.stat().st_mtime < 7*86400:
            try:
                return self.parse_items(json.loads(path.read_text(encoding="utf8")))
            except (OSError, ValueError):
                pass
        try:
            raw = self._request("/item/"+slug+"/set")["items"]
        except MarketError:
            if path.exists():
                return self.parse_items(json.loads(path.read_text(encoding="utf8")))
            raise
        if not any(x.get("slug")==slug and x.get("setParts") for x in raw):
            raise MarketError("Состав набора не указан")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf8")
        return self.parse_items(raw)

    def offers(self, slug, rank=None, status="ingame", refresh=False):
        safe = urllib.parse.quote(slug, safe="")
        stamp, raw = self._orders.get(slug,(0,None))
        if refresh or raw is None or time.monotonic()-stamp>60:
            rows = self._request(f"/orders/item/{safe}")
            if not isinstance(rows,list):
                raise MarketError("Нет списка ордеров")
            raw = {s:[o for o in rows if isinstance(o,dict) and o.get("type")==s] for s in ("sell","buy")}
            if len(self._orders)>=12:
                self._orders.pop(next(iter(self._orders)))
            self._orders[slug]=(time.monotonic(),raw)
        result = []
        for side in ("sell", "buy"):
            for o in raw.get(side) or []:
                if not _unit_prices([o]) or not o.get("visible", True):
                    continue
                if rank is not None and o.get("rank", 0) != rank:
                    continue
                u = o.get("user") or {}
                if status=="ingame" and u.get("status")!="ingame":
                    continue
                if status=="online" and u.get("status") not in ("online","ingame"):
                    continue
                result.append((side, u.get("ingameName", ""), o.get("rank"), o["platinum"],
                               o.get("perTrade",1), o.get("quantity",1), u.get("status","")))
        return sorted(result,key=lambda r:(r[0]=="buy",r[3]/r[4]*(1 if r[0]=="sell" else -1),-r[5]))

    def order_prices(self, slug: str) -> OrderPrices:
        cached = self._prices.get(slug)
        if cached and time.monotonic() - cached[0] < 90:
            return cached[1]
        safe_slug = urllib.parse.quote(slug, safe="")
        data = self._request(f"/orders/item/{safe_slug}/top")
        if not isinstance(data, dict):
            raise MarketError("Warframe.market вернул неверный список ордеров")
        buys = _unit_prices(data.get("buy"))
        sells = _unit_prices(data.get("sell"))
        prices = OrderPrices(max(buys, default=None), min(sells, default=None))
        self._prices[slug] = (time.monotonic(), prices)
        return prices

    def best_sell_price(self, slug: str) -> float | None:
        """Compatibility with the initial version of the overlay."""
        return self.order_prices(slug).lowest_sell
