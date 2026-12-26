"""Read the local file written by the optional Overwolf Game Events adapter.

Only explicitly present ItemType/ItemCount values can change quantities. An
absent item does not mean zero: GEP may deliver incomplete snapshots.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from .catalog import Equipment
from .collection import Collection

MAX_SNAPSHOT_BYTES = 16 * 1024 * 1024


def _object(value):
    for _ in range(3):
        if not isinstance(value, str):
            break
        value = json.loads(value)
    return value


def inventory_object(value):
    """Handle both the GEP payload and the InventoryJson wrapper it may carry."""
    for _ in range(4):
        value = _object(value)
        if not isinstance(value, dict):
            break
        if value.get("key")=="inventory" and "value" in value:
            value = value["value"]
        elif "inventory" in value:
            value = value["inventory"]
        elif "InventoryJson" in value:
            value = value["InventoryJson"]
        elif "value" in value and len(value) <= 3:
            value = value["value"]
        else:
            return value
    if not isinstance(value, dict):
        raise ValueError("Нет объекта инвентаря")
    return value


def _key(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 500:
        return None
    value = value.strip()
    if not value.startswith(("Lotus/", "/Lotus/")):
        return None
    return "/" + value.lstrip("/")


def observed_inventory(snapshot: object) -> tuple[dict[str, int], set[str]]:
    """Extract explicit stack counts and equipment instance IDs from GEP data."""
    snapshot = inventory_object(snapshot)
    counts: dict[str, int] = {}
    instances: set[str] = set()
    stack = [(snapshot, 0)]
    scanned = 0
    while stack:
        node, depth = stack.pop()
        scanned += 1
        if scanned > 250_000:
            raise ValueError("Снимок инвентаря слишком большой")
        if isinstance(node, dict):
            key = _key(node.get("ItemType"))
            if key:
                count = node.get("ItemCount")
                if type(count) is int and 0 <= count <= 1_000_000:
                    counts[key] = max(count, counts.get(key, 0))
                elif "ItemCount" not in node:
                    instances.add(key)
            if depth < 12:
                stack.extend((value, depth + 1) for value in node.values()
                             if isinstance(value, (list, dict)))
        elif isinstance(node, list) and depth < 12:
            stack.extend((value, depth + 1) for value in node
                         if isinstance(value, (list, dict)))
    if not counts and not instances:
        raise ValueError("В снимке нет записей ItemType — коллекция не изменена")
    return counts, instances


@dataclass(frozen=True)
class SyncResult:
    quantities_changed: int
    owned_marked: int
    observed: int
    owned_cleared: int = 0


def apply_inventory(collection: Collection, snapshot: object,
                    equipment: list[Equipment] = ()) -> SyncResult:
    counts, instances = observed_inventory(snapshot)
    equipment_keys = {item.key for item in equipment}
    changed = marked = cleared = 0
    for key, count in counts.items():
        if key in equipment_keys:
            # Equipment is an owned object, not a stack of crafting parts.
            if key in collection.parts:
                collection.parts.pop(key)
                changed += 1
            existing = collection.item(key)
            owned = count > 0
            if bool(existing.get("owned")) != owned:
                collection.items[key] = {**existing, "owned": owned,
                                         "foundry": "none" if owned else existing.get("foundry", "none")}
                if owned:
                    marked += 1
                else:
                    cleared += 1
            continue
        if collection.quantity(key) != count:
            if count:
                collection.parts[key] = count
            else:
                collection.parts.pop(key, None)
            changed += 1
    explicitly_absent = {key for key, count in counts.items() if count == 0}
    for key in instances & (equipment_keys - explicitly_absent):
        existing = collection.item(key)
        if not existing.get("owned"):
            collection.items[key] = {**existing, "owned": True, "foundry": "none"}
            marked += 1
    if changed or marked or cleared:
        collection.save()
    return SyncResult(changed, marked, len(counts) + len(instances), cleared)


class SnapshotReader:
    def __init__(self, path: Path):
        self.path = path
        self.last_digest: int | None = None
        self.last_stamp: tuple[int, int] | None = None

    def read_new(self) -> object | None:
        try:
            info = self.path.stat()
            stamp = (info.st_mtime_ns, info.st_size)
            if stamp == self.last_stamp or time.time() - info.st_mtime > 600:
                return None
            if info.st_size > MAX_SNAPSHOT_BYTES:
                raise ValueError("Снимок Overwolf превышает лимит 16 МБ")
            data = self.path.read_bytes()
            if len(data) > MAX_SNAPSHOT_BYTES:
                raise ValueError("Снимок Overwolf превышает лимит 16 МБ")
        except FileNotFoundError:
            return None
        digest = hash(data)
        if digest == self.last_digest:
            self.last_stamp = stamp
            return None
        envelope = json.loads(data.decode("utf-8-sig"))
        if not isinstance(envelope, dict) or envelope.get("version") != 1:
            raise ValueError("Неизвестный формат снимка Overwolf")
        snapshot = envelope.get("inventory")
        # Mark a snapshot handled only after the payload has been checked.
        observed_inventory(snapshot)
        self.last_digest = digest
        self.last_stamp = stamp
        return snapshot
