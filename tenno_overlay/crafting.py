"""Foundry progress based on confirmed inventory, not inferred gameplay state."""
from __future__ import annotations

from .catalog import Equipment, Part
from .collection import Collection

FOUNDRY_STATES = {"none": "Не начато", "building": "В изготовлении", "ready": "Можно забрать"}


def component_blueprint_key(part: Part) -> str:
    """Local bookkeeping key: actual game blueprint ID is not inferred."""
    return "component-blueprint:" + part.key


def foundry_action(item: Equipment, store: Collection) -> tuple[str, int]:
    progress = store.item(item.key)
    missing = sum(max(0, part.required - store.quantity(part.key)) for part in item.parts)
    if progress.get("owned"):
        return "Прокачать", missing
    if progress.get("foundry") == "ready":
        return "Забрать", missing
    if progress.get("foundry") == "building":
        return "Дождаться", missing
    if item.parts and missing == 0:
        return "Проверить сборку", 0
    return "Добыть", missing


def start_timer(store, key, minutes, now):
    if type(minutes) is not int or not 1 <= minutes <= 525600:
        raise ValueError("Введите от 1 до 525600 минут")
    if store.item(key).get("owned"):
        raise ValueError("Этот предмет уже отмечен как полученный")
    store.items[key] = {**store.item(key), "foundry":"building", "finish_at":now+60*minutes}
    store.save()


def tick_timers(store, now):
    ready = []
    for key, state in store.items.items():
        end = state.get("finish_at")
        if state.get("foundry")=="building" and isinstance(end,(float,int)) and end<=now:
            state["foundry"]="ready"
            state.pop("finish_at",None)
            ready.append(key)
    if ready:
        store.save()
    return ready
