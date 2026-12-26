from __future__ import annotations

from dataclasses import dataclass

from .market import OrderPrices
from .recognition import Item


@dataclass(frozen=True)
class Reward:
    item: Item
    prices: OrderPrices | None = None
    error: bool = False
    marked_quantity: int | None = None


def _amount(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:g}"


def reward_lines(rewards: list[Reward], loading: bool = False) -> list[str]:
    if not rewards:
        return ["Не удалось распознать награды. Проверьте текст в окне приложения."]

    best_buy = max((reward.prices.highest_buy for reward in rewards
                    if reward.prices and reward.prices.highest_buy is not None), default=None)
    best_ducats = max((reward.item.ducats for reward in rewards
                       if reward.item.ducats is not None), default=None)
    lines = []
    for reward in rewards:
        prices = reward.prices
        if reward.error:
            value = "цены недоступны"
        elif prices is None and loading:
            value = "загружаю цены…"
        else:
            value = (f"скупка {_amount(prices.highest_buy if prices else None)} / "
                     f"продажа от {_amount(prices.lowest_sell if prices else None)} пл.")
        ducats = f"; {reward.item.ducats} дук." if reward.item.ducats is not None else ""
        marked = (f"; учтено {reward.marked_quantity}" if reward.marked_quantity is not None else "")
        lines.append(f"{reward.item.name_ru} — {value}{ducats}{marked}")

    if not loading:
        if best_buy is not None:
            names = ", ".join(r.item.name_ru for r in rewards
                              if r.prices and r.prices.highest_buy == best_buy)
            lines.append(f"По скупке: {names} ({_amount(best_buy)} пл.)")
        if best_ducats is not None:
            names = ", ".join(r.item.name_ru for r in rewards
                              if r.item.ducats == best_ducats)
            lines.append(f"По дукатам: {names} ({best_ducats})")
        if best_buy is None and best_ducats is None:
            lines.append("Нет данных для сравнения наград.")
    return lines
