from __future__ import annotations

import os
import sys
from pathlib import Path
import shutil
import subprocess
from io import BytesIO


def read_image(image, executable: str | None = None) -> str:
    """Run local OCR; no screenshot is uploaded to a server."""
    executable = executable or os.environ.get("TESSERACT_EXE", "tesseract")
    assets = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "tessdata"
    if not shutil.which(executable) and os.name=="nt":
        for env in ("ProgramFiles","ProgramFiles(x86)"):
            path = Path(os.environ.get(env,""))/"Tesseract-OCR"/"tesseract.exe"
            if path.exists():
                executable=str(path)
                break
    if not assets.exists():
        assets = Path(os.environ.get("LOCALAPPDATA",Path.home()))/"TennoOverlayRU"/"tessdata"
    extra = ["--tessdata-dir",str(assets)] if all((assets/(x+".traineddata")).is_file() for x in ("eng","rus")) else []
    if extra and executable == "tesseract":
        try:
            from tesserocr import PyTessBaseAPI, PSM
        except ImportError:
            pass
        else:
            with PyTessBaseAPI(path=str(assets), lang="rus+eng", psm=PSM.SPARSE_TEXT) as api:
                api.SetImage(image.convert("RGB"))
                return api.GetUTF8Text()
    payload = BytesIO()
    image.save(payload, format="PNG")
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        process = subprocess.run(
            [executable, "stdin", "stdout", *extra, "-l", "rus+eng", "--psm", "11"],
            input=payload.getvalue(), capture_output=True, timeout=12, **options
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("Не найден Tesseract OCR или превышено время распознавания") from exc
    if process.returncode:
        raise RuntimeError(process.stderr.decode("utf-8", "replace").strip())
    return process.stdout.decode("utf-8", "replace")
