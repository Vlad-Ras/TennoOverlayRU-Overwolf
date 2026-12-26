"""Configuration of the two distributions built from the same source tree."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def load_edition(base: Path | None = None) -> str:
    if base is None:
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    config = base / "edition.json"
    if not config.exists():
        return "manual"
    data = json.loads(config.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("edition") not in ("manual", "overwolf"):
        raise ValueError(f"Некорректный режим в {config}: ожидается manual или overwolf")
    return data["edition"]
