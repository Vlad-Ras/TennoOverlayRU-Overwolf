from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .catalog import Equipment
from .collection import Collection
from .mastery import MasteryTarget, mastery_coverage, mastery_targets


class MasteryPage(ttk.Frame):
    def __init__(self, parent, store: Collection):
        super().__init__(parent, padding=12)
        self.store = store
        self.targets: list[MasteryTarget] = []
        self.equipment: list[Equipment] = []
        self.search = tk.StringVar()
        self.action = tk.StringVar(value="Все")
        self.summary = tk.StringVar(value="Загружается каталог коллекции…")
        self.details = tk.StringVar(value="Выберите вещь, чтобы посмотреть недостающие части.")
        self._build()

    def _build(self):
        ttk.Label(self, text="Что прокачать дальше", font=("Segoe UI", 15, "bold")).pack(anchor="w", pady=(0, 8))
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Entry(bar, textvariable=self.search, width=40).pack(side="left", fill="x", expand=True)
        ttk.Combobox(bar, textvariable=self.action, state="readonly", width=16,
                     values=("Все", "Отметить прокачку", "Проверить ранг", "Забрать", "Прокачать", "Проверить сборку",
                             "Дождаться", "Добыть")).pack(side="left", padx=(8, 0))
        for var in (self.search, self.action):
            var.trace_add("write", lambda *_: self._draw())
        ttk.Label(self, textvariable=self.summary).pack(anchor="w", pady=(0, 6))
        self.list = ttk.Treeview(self, columns=("category", "action", "rank", "points", "missing"),
                                 show="tree headings")
        for column, title, width in (("#0", "Предмет", 320), ("category", "Категория", 165),
                                     ("action", "Следующий шаг", 145), ("rank", "Сейчас / был", 105),
                                     ("points", "До предела", 100),
                                     ("missing", "Частей не хватает", 120)):
            self.list.heading(column, text=title)
            self.list.column(column, width=width, anchor="w" if column in ("#0", "category") else "center")
        self.list.pack(fill="both", expand=True)
        self.list.bind("<<TreeviewSelect>>", self.select)
        ttk.Label(self, textvariable=self.details, wraplength=950).pack(anchor="w", pady=(10, 0))
        ttk.Label(self, text="Прогресс и количество деталей берутся из локальной коллекции; "
                         "цифры относятся только к отмеченным рангам экипировки, не ко всему MR аккаунта. "
                         "Для модульных предметов нужен отдельно подтверждённый ранг мастерства.",
                  wraplength=950).pack(anchor="w", pady=6)

    def refresh(self, equipment: list[Equipment]):
        if not equipment:
            return
        self.equipment = equipment
        self.targets = mastery_targets(equipment, self.store)
        self._draw()

    def _draw(self):
        if not hasattr(self, "list"):
            return
        selected = self.list.selection()
        selected = selected[0] if selected else None
        self.list.delete(*self.list.get_children())
        query, action = self.search.get().casefold().strip(), self.action.get()
        for target in self.targets:
            item = target.equipment
            if query and query not in item.name.casefold() and query not in item.name_en.casefold():
                continue
            if action != "Все" and target.action != action:
                continue
            self.list.insert("", "end", iid=item.key, text=item.name,
                             values=(item.category, target.action,
                                     ("—" if target.rank is None else str(target.rank)) + " / " +
                                     ("—" if target.highest_rank is None else str(target.highest_rank)),
                                     "?" if target.remaining_points is None else target.remaining_points,
                                     "—" if target.action in ("Забрать", "Дождаться") else target.missing))
        counts = {name: sum(t.action == name for t in self.targets)
                  for name in ("Забрать", "Прокачать", "Проверить сборку", "Дождаться", "Добыть")}
        earned, remaining, measured, unknown = mastery_coverage(self.equipment, self.store)
        self.summary.set("Отмеченные ранги: {:,} очков · потенциал учтённых вещей: {:,} · "
                         "рассчитано: {} · без данных: {} · действий: {}".format(
                             earned, remaining, measured, unknown, len(self.targets)).replace(",", " "))
        if selected and self.list.exists(selected):
            self.list.selection_set(selected)
            self.select()
        else:
            self.details.set("Выберите вещь, чтобы посмотреть недостающие части.")

    def select(self, _event=None):
        selected = self.list.selection()
        if not selected:
            return
        target = next((t for t in self.targets if t.equipment.key == selected[0]), None)
        if target is None:
            return
        if target.action == "Отметить прокачку":
            detail = "наивысший записанный ранг достиг предела; проверьте в игре и отметьте прокачку в коллекции."
        elif target.action == "Проверить ранг":
            detail = (f"отмечено «прокачано полностью», но записанный максимум ниже "
                      f"{target.equipment.max_rank}; проверьте историю и отметку в игре.")
        elif target.action in ("Забрать", "Дождаться"):
            detail = "этап кузницы отмечен вручную; список материалов уже не показывает расход в процессе."
        else:
            missing = [f"{part.name}: {self.store.quantity(part.key)}/{part.required}"
                       for part in target.equipment.parts if self.store.quantity(part.key) < part.required]
            detail = "; ".join(missing) if missing else "детали отмечены; проверьте требования кузницы в игре."
        history = (" Уже достигнутые ранги после Forma не дадут повторных очков мастерства."
                   if target.rank is not None and target.highest_rank is not None
                   and target.rank < target.highest_rank else "")
        modular = (" Для расчёта подтвердите ранг, дающий мастерство: у Zaw, MOA и питомцев "
                   "Деймоса — после улучшения; у Гончей сверьте профиль игры."
                   if target.equipment.needs_mastery_rank and target.remaining_points is None else "")
        extended = (" Дополнительные ранги выше 30 открываются после поляризации."
                    if target.equipment.max_rank == 40 and target.highest_rank is not None
                    and target.highest_rank >= 30 and target.remaining_points else "")
        self.details.set(f"{target.equipment.name}: " + detail + history + modular + extended)
