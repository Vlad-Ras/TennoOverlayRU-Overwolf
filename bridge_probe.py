"""Print only snapshot structure/counts, never account names or item names."""
import json
import os
from pathlib import Path

from tenno_overlay.overwolf_sync import inventory_object, observed_inventory


def main():
    path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "TennoOverlayRU" / "overwolf-snapshot.json"
    if not path.exists():
        print("Снимок ещё не получен. Запустите расширение Overwolf, Warframe и Tenno Overlay RU.")
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        snapshot = data["inventory"]
        print("Разделы:", ", ".join(sorted(inventory_object(snapshot).keys())))
        counts, instances = observed_inventory(snapshot)
        print("Записей с количеством:", len(counts))
        print("Записей с экземплярами:", len(instances))
        print("Размер файла:", path.stat().st_size, "байт")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print("Ошибка чтения снимка:", exc)


if __name__ == "__main__":
    main()
