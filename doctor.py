"""Preflight checks that can be run directly from PyCharm."""

import os
import shutil
import subprocess
import sys


def main() -> int:
    errors = []
    print(f"Python: {sys.version.split()[0]} ({sys.executable})")
    if sys.version_info < (3, 11):
        errors.append("Нужен Python 3.11 или новее.")
    if os.name != "nt":
        errors.append("Игровой оверлей рассчитан на Windows.")
    try:
        import PIL
        print(f"Pillow: {PIL.__version__}")
    except ImportError:
        errors.append("Pillow отсутствует: установите requirements.txt в интерпретатор PyCharm.")
    try:
        import tkinter
        print(f"Tkinter: Tcl {tkinter.TclVersion}")
    except ImportError:
        errors.append("Tkinter отсутствует в выбранном Python.")

    executable = os.environ.get("TESSERACT_EXE", "tesseract")
    path = shutil.which(executable)
    from pathlib import Path
    models=Path(__file__).resolve().parent/"tessdata"
    if all((models/(code+".traineddata")).is_file() for code in ("rus","eng")):
        try:
            from tesserocr import PyTessBaseAPI
            with PyTessBaseAPI(path=str(models),lang="rus+eng"):
                print("OCR: tesserocr rus+eng")
        except Exception as exc:
            errors.append(str(exc))
    elif not path:
        errors.append(
            "Tesseract не найден. Добавьте его в PATH или укажите полный путь "
            "к tesseract.exe в переменной TESSERACT_EXE конфигурации PyCharm."
        )
    else:
        print(f"Tesseract: {path}")
        try:
            result = subprocess.run([path, "--list-langs"], capture_output=True, text=True, timeout=8)
            languages = {line.strip() for line in (result.stdout + "\n" + result.stderr).splitlines()}
            missing = {"rus", "eng"} - languages
            if result.returncode or missing:
                errors.append("В Tesseract нужны языковые данные rus и eng.")
            else:
                print("OCR языки: rus, eng")
        except (OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f"Не удалось проверить Tesseract: {exc}")
    if errors:
        for error in errors:
            print(f"ОШИБКА: {error}")
        return 1
    print("Окружение готово. Запустите run.py в PyCharm.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
