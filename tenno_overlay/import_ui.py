from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from PIL import Image

from .collection import Collection
from .inventory_import import Found, scan_text
from .ocr import read_image


class ImportPage(ttk.Frame):
    def __init__(self, parent, store: Collection, catalog_provider, on_import):
        super().__init__(parent, padding=18)
        self.store, self.catalog_provider, self.on_import = store, catalog_provider, on_import
        self.found: list[Found] = []
        self.status = tk.StringVar(value="Импорт добавляет найденное; отсутствие на скриншоте ничего не удаляет.")
        self._build()

    def _build(self):
        ttk.Label(self, text="Импорт инвентаря", font=("Segoe UI", 16, "bold")).pack(anchor="w")
        ttk.Label(self, text="Откройте инвентарь в игре, сохраните несколько скриншотов и выберите их здесь. "
                  "Текст распознаётся локально. Перед записью проверьте найденные предметы.",
                  wraplength=960).pack(anchor="w", pady=(6, 10))
        buttons = ttk.Frame(self)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Выбрать скриншоты…", command=self.open_images).pack(side="left")
        ttk.Button(buttons, text="Распознать вставленный текст", command=self.from_text).pack(side="left", padx=10)
        ttk.Button(buttons, text="Отменить последний импорт", command=self.undo).pack(side="right", padx=8)
        ttk.Button(buttons, text="Записать выбранное в коллекцию", command=self.apply).pack(side="right")
        ttk.Label(self, text="Текст OCR (его можно исправить вручную):").pack(anchor="w", pady=(12, 4))
        self.text = tk.Text(self, height=8, wrap="word", font=("Segoe UI", 10))
        self.text.pack(fill="x")
        ttk.Label(self, text="Распознанные позиции (выделите нужные строки; Ctrl+A — выбрать все):").pack(
            anchor="w", pady=(10, 3))
        self.table = ttk.Treeview(self, columns=("type", "amount"), show="tree headings",
                                  selectmode="extended")
        self.table.heading("#0", text="Название")
        self.table.heading("type", text="Тип")
        self.table.heading("amount", text="Количество")
        self.table.column("#0", width=540)
        self.table.column("type", width=110)
        self.table.column("amount", width=110, anchor="center")
        self.table.pack(fill="both", expand=True)
        self.table.bind("<Control-a>", self.select_all)
        ttk.Label(self, textvariable=self.status, wraplength=950).pack(anchor="w", pady=8)

    def select_all(self, _event=None):
        self.table.selection_set(self.table.get_children())
        return "break"

    def open_images(self):
        if not self.catalog_provider():
            self.status.set("Сначала дождитесь загрузки каталога в разделе «Коллекция и чертежи».")
            return
        names = filedialog.askopenfilenames(title="Выберите скриншоты инвентаря",
                                            filetypes=[("Изображения", "*.png *.jpg *.jpeg *.bmp *.webp")])
        if not names:
            return
        self.status.set(f"Распознаю изображения: {len(names)}…")
        def worker():
            try:
                blocks = []
                for name in names:
                    with Image.open(Path(name)) as image:
                        blocks.append(read_image(image.copy()))
                self.after(0, lambda: self._set_text("\n".join(blocks)))
            except Exception as exc:
                self.after(0, lambda error=str(exc): self.status.set(error))
        threading.Thread(target=worker, daemon=True).start()

    def _set_text(self, value: str):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", value)
        self.from_text()

    def from_text(self):
        catalog = self.catalog_provider()
        if not catalog:
            self.status.set("Сначала дождитесь загрузки каталога в разделе «Коллекция и чертежи».")
            return
        self.found, unknown = scan_text(self.text.get("1.0", "end"), catalog)
        self.table.delete(*self.table.get_children())
        for index, match in enumerate(self.found):
            self.table.insert("", "end", iid=str(index), text=match.name,
                              values=(match.kind, match.count))
        self.select_all()
        self.status.set(f"Найдено: {len(self.found)}; не сопоставлено строк: {len(unknown)}. "
                        "Проверьте выбор перед записью. Уровень и прокачка не выводятся из этих снимков.")

    def apply(self):
        if not self.found or not self.table.selection():
            self.status.set("Выберите хотя бы одну распознанную позицию.")
            return
        chosen = [self.found[int(key)] for key in self.table.selection()]
        self.store.apply_scan(chosen)
        self.on_import()
        self.status.set(f"В коллекцию добавлено {len(chosen)} позиций. Существующая прокачка сохранена.")

    def undo(self):
        if self.store.undo_last_scan():
            self.on_import()
            self.status.set("Последний импорт отменён. Коллекция восстановлена.")
        else:
            self.status.set("Нет импорта, который можно отменить.")
