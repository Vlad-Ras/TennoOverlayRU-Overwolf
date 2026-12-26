from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk, simpledialog

from .collection import Collection
from .market import Market, MarketError
from .sets import SetStatus, build_sets


class SetsPage(ttk.Frame):
    def __init__(self, parent, store: Collection, market: Market):
        super().__init__(parent, padding=12)
        self.store, self.market = store, market
        self.statuses: list[SetStatus] = []
        self.pending = set()
        self.details = {}
        self.loaded = False
        self.loading = False
        self.search = tk.StringVar()
        self.filter_status = tk.StringVar(value="Все")
        self.summary = tk.StringVar(value="Откройте вкладку для загрузки состава наборов.")
        self.message = tk.StringVar(value="Количество деталей берётся из вашей локальной коллекции.")
        self._build()

    def _build(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Торговые наборы", font=("Segoe UI", 15, "bold")).pack(side="left")
        ttk.Button(bar, text="Обновить", command=self.reload).pack(side="right")
        filters = ttk.Frame(self)
        filters.pack(fill="x", pady=(0, 8))
        ttk.Entry(filters, textvariable=self.search, width=38).pack(side="left", fill="x", expand=True)
        ttk.Combobox(filters, textvariable=self.filter_status, state="readonly", width=16,
                     values=("Все", "Готовые", "Неполные", "Есть части")).pack(side="left", padx=(8, 0))
        for var in (self.search, self.filter_status):
            var.trace_add("write", lambda *_: self.refresh())
        ttk.Label(self, textvariable=self.summary).pack(anchor="w", pady=(0, 6))
        split = ttk.Panedwindow(self, orient="horizontal")
        split.pack(fill="both", expand=True)
        left = ttk.Frame(split)
        right = ttk.Frame(split, padding=(12, 0, 0, 0))
        split.add(left, weight=3)
        split.add(right, weight=2)
        self.list = ttk.Treeview(left, columns=("complete", "missing"), show="tree headings")
        for column, title, width in (("#0", "Набор", 350), ("complete", "Готовых", 75),
                                     ("missing", "Не хватает", 85)):
            self.list.heading(column, text=title)
            self.list.column(column, width=width, anchor="w" if column == "#0" else "center")
        self.list.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.list.yview)
        scroll.pack(side="right", fill="y")
        self.list.configure(yscrollcommand=scroll.set)
        self.list.bind("<<TreeviewSelect>>", self.select)
        self.name = ttk.Label(right, text="Выберите набор", font=("Segoe UI", 14, "bold"), wraplength=360)
        self.name.pack(anchor="w", pady=(0, 8))
        self.parts = ttk.Treeview(right, columns=("have", "need"), show="tree headings")
        for column, title, width in (("#0", "Деталь", 235), ("have", "Есть", 65),
                                     ("need", "Нужно", 65)):
            self.parts.heading(column, text=title)
            self.parts.column(column, width=width, anchor="w" if column == "#0" else "center")
        self.parts.pack(fill="both", expand=True)
        ttk.Button(right, text="Изменить количество детали", command=self.edit).pack(anchor="e")
        ttk.Button(right, text="Цена готового набора", command=self.price).pack(anchor="e", pady=8)
        ttk.Label(self, textvariable=self.message, wraplength=950).pack(anchor="w", pady=(8, 0))

    def reload(self):
        if self.loading:
            return
        self.loading = True
        self.message.set("Загружаю состав наборов…")
        def worker():
            try:
                items = self.market.items()
                self.after(0, lambda: self._loaded(items))
            except (MarketError, OSError, ValueError) as exc:
                self.after(0, lambda error=str(exc): self._failed(error))
        threading.Thread(target=worker, daemon=True).start()

    def _loaded(self, items):
        self.loading = False
        self.loaded = True
        self.items = items
        self.refresh()
        self.message.set("Наборы рассчитаны по отмеченным деталям. Выберите набор для просмотра.")

    def _failed(self, error):
        self.loading = False
        self.message.set(f"Не удалось загрузить наборы: {error}")

    def refresh(self):
        if not self.loaded:
            return
        selected = self.list.selection()
        selected = selected[0] if selected else None
        all_items = {i.item_id:i for i in self.items}
        for group in self.details.values():
            all_items.update({i.item_id:i for i in group})
        self.statuses = build_sets(list(all_items.values()), self.store)
        self.list.delete(*self.list.get_children())
        search, mode = self.search.get().casefold().strip(), self.filter_status.get()
        for status in self.statuses:
            if search and search not in status.root.name_ru.casefold() and search not in status.root.name_en.casefold():
                continue
            if mode == "Готовые" and not status.complete:
                continue
            if mode == "Неполные" and (status.complete or not status.owned_parts):
                continue
            if mode == "Есть части" and not status.owned_parts:
                continue
            self.list.insert("", "end", iid=status.root.slug, text=status.root.name_ru,
                             values=(status.complete, status.missing))
        ready = {s.root.slug for s in self.statuses}
        roots = [i for i in self.items if i.set_root]
        if mode == "Все":
            for item in roots:
                if item.slug not in ready and search in (item.name_ru+" "+item.name_en).casefold():
                    self.list.insert("", "end", iid=item.slug, text=item.name_ru, values=("…","…"))
        self.summary.set(f"Наборов: {len(roots)}  ·  проверено: {len(ready)}  ·  "
                         f"можно собрать: {sum(bool(s.complete) for s in self.statuses)}  ·  "
                         f"с частями: {sum(bool(s.owned_parts) for s in self.statuses)}")
        if selected and self.list.exists(selected):
            self.list.selection_set(selected)
            self.select()
        else:
            self.name.configure(text="Выберите набор")
            self.parts.delete(*self.parts.get_children())
    def edit(self):
        choice = self.parts.selection()
        parent = self.list.selection()
        if not choice or not parent:
            self.message.set("Выберите деталь набора.")
            return
        status = next((s for s in self.statuses if s.root.slug==parent[0]), None)
        if not status:
            return
        part = status.parts[int(choice[0])]
        count = simpledialog.askinteger("Запас", part.item.name_ru, initialvalue=part.owned,
                                        minvalue=0, parent=self)
        if count is not None:
            self.store.set_quantity(part.item.game_ref, count)
            self.refresh()

    def fetched(self, slug, group, error):
        self.pending.discard(slug)
        if group:
            self.details[slug] = group
            self.refresh()
        if self.list.selection()==(slug,):
            self.message.set(error or "Состав загружен. Количество можно изменить вручную.")

    def select(self, _event=None):
        selected = self.list.selection()
        if not selected:
            return
        status = next((s for s in self.statuses if s.root.slug == selected[0]), None)
        if status is None:
            self.parts.delete(*self.parts.get_children())
            slug = selected[0]
            self.name.configure(text=self.list.item(slug,"text"))
            if slug in self.pending or slug in self.details:
                return
            self.pending.add(slug)
            self.message.set("Загружаю детали набора…")
            def worker():
                try:
                    group = self.market.members(slug)
                    if not build_sets(group, self.store):
                        raise MarketError("Не все детали имеют игровые ключи")
                    self.after(0, self.fetched, slug, group, "")
                except Exception as exc:
                    self.after(0, self.fetched, slug, None, str(exc))
            threading.Thread(target=worker, daemon=True).start()
            return
        self.name.configure(text=f"{status.root.name_ru} · готовых: {status.complete}")
        self.parts.delete(*self.parts.get_children())
        for index, part in enumerate(status.parts):
            self.parts.insert("", "end", iid=str(index), text=part.item.name_ru,
                              values=(part.owned, part.required))

    def price(self):
        selected = self.list.selection()
        if not selected:
            self.message.set("Сначала выберите набор.")
            return
        status = next((s for s in self.statuses if s.root.slug == selected[0]), None)
        if status is None:
            return
        self.message.set("Ищу ордера набора…")
        def worker():
            try:
                prices = self.market.order_prices(status.root.slug)
                buy = f"{prices.highest_buy:g}" if prices.highest_buy is not None else "—"
                sell = f"{prices.lowest_sell:g}" if prices.lowest_sell is not None else "—"
                message = f"{status.root.name_ru}: скупка {buy} пл.; продажа от {sell} пл."
            except MarketError as exc:
                message = str(exc)
            self.after(0, lambda: self.message.set(message))
        threading.Thread(target=worker, daemon=True).start()
