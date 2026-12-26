"""Create two PyCharm-ready archives from one shared source tree."""

from __future__ import annotations

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


VERSION = "0.13"
OMIT_DIRS = {".git", ".venv", ".build-edition", "__pycache__", ".pytest_cache", "build", "dist", "tessdata", "qa", "build-env"}


def make_archives(root: Path, destination: Path) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    files = sorted(path for path in root.rglob("*")
                   if path.is_file() and not any(part in OMIT_DIRS for part in path.relative_to(root).parts)
                   and path.suffix not in (".pyc", ".spec") and path.name != ".gitignore")
    archives = []
    for edition, label in (("manual", "Manual"), ("overwolf", "Overwolf")):
        archive = destination / f"TennoOverlayRU-{label}-PyCharm-{VERSION}.zip"
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as bundle:
            bundle.writestr("tenno-overlay-ru/edition.json", json.dumps({"edition": edition}))
            for path in files:
                relative = path.relative_to(root)
                if relative.as_posix() == "edition.json":
                    continue
                if edition == "manual" and (relative.parts[0] == "overwolf-bridge"
                                            or relative.name in ("bridge_probe.py","check_bridge.js")):
                    continue
                bundle.write(path, "tenno-overlay-ru/" + relative.as_posix())
        archives.append(archive)
    return archives


if __name__ == "__main__":
    for path in make_archives(Path(__file__).resolve().parent,
                              Path(__file__).resolve().parent.parent / "release"):
        print(path)
