from __future__ import annotations

import threading
import time
from tkinter import simpledialog
from .crafting import start_timer, tick_timers
import tkinter as tk
from tkinter import messagebox, ttk

from .catalog import CATEGORIES, CatalogSource, Equipment, Part
from .collection import Collection
from .crafting import FOUNDRY_STATES, component_blueprint_key, foundry_action
from .market import Market, MarketError


class CollectionPage(ttk.Frame):
    def __init__(self, parent, store: Collection, source: CatalogSource, market: Market):
        super().__init__(parent, padding=12)
        self.store = store
        self.source = source
        self.market = market
        self.equipment: list[Equipment] = []
        self.by_key: dict[str, Equipment] = {}
        self.current: Equipment | None = None
        self.part: Part | None = None
        self.part_key: str | None = None
        self.category = tk.StringVar(value="Все")
        self.search = tk.StringVar()
        self.filter_status = tk.StringVar(value="Все")
        self.owned = tk.BooleanVar()
        self.mastered = tk.BooleanVar()
        self.favorite = tk.BooleanVar()
        self.rank = tk.StringVar()
        self.highest_rank = tk.StringVar()
        self.mastery_rank = tk.StringVar()
        self.foundry = tk.StringVar(value="Не начато")
        self.status = tk.StringVar(value="Каталог загружается…")
        self.summary = tk.StringVar(value="Нет данных")
        self._build()
        self.reload()
        self.tick()

    def _build(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Коллекция", font=("Segoe UI", 15, "bold")).pack(side="left")
        ttk.Button(bar, text="Обновить каталог", command=lambda: self.reload(force=True)).pack(side="right")
        filters = ttk.Frame(self)
        filters.pack(fill="x", pady=(0, 8))
        ttk.Combobox(filters, textvariable=self.category, state="readonly", width=20,
                     values=["Все", *CATEGORIES.values()]).pack(side="left", padx=(0, 8))
        ttk.Entry(filters, textvariable=self.search, width=32).pack(side="left", fill="x", expand=True)
        ttk.Combobox(filters, textvariable=self.filter_status, state="readonly", width=16,
                     values=["Все", "Есть", "Нет", "Прокачано", "Не прокачано",
                             "Комплект по рецепту", "В изготовлении", "Можно забрать"]).pack(
                         side="left", padx=(8, 0))
        for var in (self.category, self.search, self.filter_status):
            var.trace_add("write", lambda *_: self.refresh())
        ttk.Label(self, textvariable=self.summary).pack(anchor="w", pady=(0, 6))

        split = ttk.Panedwindow(self, orient="horizontal")
        split.pack(fill="both", expand=True)
        left = ttk.Frame(split)
        right = ttk.Frame(split, padding=(12, 0, 0, 0))
        split.add(left, weight=3)
        split.add(right, weight=2)
        self.list = ttk.Treeview(left, columns=("type", "status", "rank"), show="tree headings",
                                 selectmode="browse")
        self.list.heading("#0", text="Предмет")
        self.list.heading("type", text="Категория")
        self.list.heading("status", text="Наличие")
        self.list.heading("rank", text="Сейчас / был")
        self.list.column("#0", width=240)
        self.list.column("type", width=140)
        self.list.column("status", width=110)
        self.list.column("rank", width=100, anchor="center")
        self.list.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(left, orient="vertical", command=self.list.yview)
        scrollbar.pack(side="right", fill="y")
        self.list.configure(yscrollcommand=scrollbar.set)
        self.list.bind("<<TreeviewSelect>>", self.select)

        self.name = ttk.Label(right, text="Выберите предмет", font=("Segoe UI", 14, "bold"),
                              wraplength=390)
        self.name.pack(anchor="w", pady=(0, 6))
        for caption, var in (("Есть в инвентаре", self.owned),
                             ("Прокачано полностью", self.mastered),
                             ("Избранное", self.favorite)):
            ttk.Checkbutton(right, text=caption, variable=var).pack(anchor="w")
        row = ttk.Frame(right)
        row.pack(fill="x", pady=6)
        ttk.Label(row, text="Текущий уровень:").pack(side="left")
        ttk.Entry(row, textvariable=self.rank, width=6).pack(side="left", padx=6)
        ttk.Button(row, text="Сохранить", command=self.save_item).pack(side="right")
        history = ttk.Frame(right)
        history.pack(fill="x", pady=(0, 6))
        ttk.Label(history, text="Наивысший достигнутый:").pack(side="left")
        ttk.Entry(history, textvariable=self.highest_rank, width=6).pack(side="left", padx=6)
        self.mastery_row = ttk.Frame(right)
        ttk.Label(self.mastery_row, text="Подтверждённый ранг мастерства:").pack(side="left")
        ttk.Entry(self.mastery_row, textvariable=self.mastery_rank, width=6).pack(side="left", padx=6)
        self.rank_hint = ttk.Label(right, text="Наивысший ранг сохраняется после Forma и продажи.",
                                   wraplength=380)
        self.rank_hint.pack(anchor="w")
        foundry_row = ttk.Frame(right)
        foundry_row.pack(fill="x", pady=4)
        ttk.Label(foundry_row, text="Кузница:").pack(side="left")
        ttk.Combobox(foundry_row, textvariable=self.foundry, state="readonly", width=18,
                     values=list(FOUNDRY_STATES.values())).pack(side="left", padx=6)
        ttk.Button(foundry_row, text="Таймер", command=self.timer).pack(side="left")
        ttk.Label(right, text="Основной чертёж, готовые компоненты и ресурсы:").pack(anchor="w", pady=(8, 2))
        self.parts = ttk.Treeview(right, columns=("count",), show="tree headings", height=8)
        self.parts.heading("#0", text="Название")
        self.parts.heading("count", text="Есть / нужно")
        self.parts.column("#0", width=240)
        self.parts.column("count", width=95, anchor="center")
        self.parts.pack(fill="both", expand=True)
        self.parts.bind("<<TreeviewSelect>>", self.select_part)
        counts = ttk.Frame(right)
        counts.pack(fill="x", pady=5)
        ttk.Button(counts, text="− 1", command=lambda: self.change_part(-1)).pack(side="left")
        ttk.Button(counts, text="+ 1", command=lambda: self.change_part(1)).pack(side="left", padx=6)
        ttk.Button(counts, text="Цена на маркете", command=self.price_for_part).pack(side="right")
        self.details = tk.Text(right, height=5, wrap="word", state="disabled", font=("Segoe UI", 10))
        self.details.pack(fill="x")
        ttk.Label(right, text="Чертёж детали и изготовленная деталь учитываются отдельно. "
                         "Этап кузницы задаётся вручную.", wraplength=380).pack(anchor="w", pady=(2, 0))
        ttk.Label(self, textvariable=self.status, wraplength=900).pack(anchor="w", pady=(8, 0))

    def timer(self):
        if not self.current:
            self.status.set("Выберите предмет в коллекции.")
            return
        item = self.current
        minutes = simpledialog.askinteger("Таймер кузницы", "Сколько минут осталось до готовности?",
            initialvalue=max(1,(item.build_time_seconds or 3600)//60),minvalue=1,maxvalue=525600,parent=self)
        if minutes:
            try:
                start_timer(self.store,item.key,minutes,time.time())
            except ValueError as exc:
                self.status.set(str(exc))
                return
            self.refresh()
            self.select()
            self.status.set("Таймер сохранён. Заберите готовую вещь вручную в игре.")

    def tick(self):
        ready=tick_timers(self.store,time.time())
        if ready and self.equipment:
            self.refresh()
            self.status.set("Можно забрать: "+", ".join(self.by_key[k].name for k in ready if k in self.by_key))
        self.after(15000,self.tick)

    def reload(self, *, force: bool = False):
        self.status.set("Обновляю каталог…" if force else "Загружаю каталог…")
        def worker():
            try:
                items = self.source.load(force=force)
                self.after(0, lambda: self.loaded(items))
            except Exception as exc:
                self.after(0, lambda error=str(exc): self.status.set(error))
        threading.Thread(target=worker, daemon=True).start()

    def loaded(self, items: list[Equipment]):
        self.equipment = items
        self.by_key = {item.key: item for item in items}
        self.status.set(f"Каталог загружен: {len(items)} предметов. Прогресс сохраняется на этом компьютере.")
        self.refresh()

    def refresh(self):
        if not hasattr(self, "list"):
            return
        selected = self.current.key if self.current else None
        self.list.delete(*self.list.get_children())
        search = self.search.get().casefold().strip()
        category = self.category.get()
        filter_status = self.filter_status.get()
        totals = {"owned": 0, "mastered": 0}
        category_total = 0
        for item in self.equipment:
            if category != "Все" and category != item.category:
                continue
            category_total += 1
            progress = self.store.item(item.key)
            owned, mastered = bool(progress.get("owned")), bool(progress.get("mastered"))
            totals["owned"] += owned
            totals["mastered"] += mastered
            if search and search not in (item.name + " " + item.name_en + " " +
                                         " ".join(part.name for part in item.parts)).casefold():
                continue
            action, _ = foundry_action(item, self.store)
            if filter_status == "Есть" and not owned or filter_status == "Нет" and owned:
                continue
            if filter_status == "Прокачано" and not mastered or filter_status == "Не прокачано" and mastered:
                continue
            if filter_status == "Комплект по рецепту" and action != "Проверить сборку":
                continue
            if filter_status == "В изготовлении" and action != "Дождаться":
                continue
            if filter_status == "Можно забрать" and action != "Забрать":
                continue
            rank = progress.get("rank")
            highest = progress.get("highest_rank", rank)
            self.list.insert("", "end", iid=item.key, text=item.name,
                             values=(item.category, "Есть" if owned else "Нет",
                                     ("—" if rank is None else str(rank)) + " / " +
                                     ("—" if highest is None else str(highest))))
        self.summary.set(f"Всего в категории: {category_total}  ·  есть: {totals['owned']}  ·  "
                         f"прокачано: {totals['mastered']}  ·  нет: {category_total - totals['owned']}")
        if selected and self.list.exists(selected):
            self.list.selection_set(selected)
            self.list.see(selected)

    def select(self, _event=None):
        selected = self.list.selection()
        if not selected:
            return
        item = self.by_key.get(selected[0])
        if not item:
            return
        self.current = item
        self.part = None
        self.part_key = None
        progress = self.store.item(item.key)
        self.name.configure(text=item.name + (" · хранилище Прайм" if item.vaulted else ""))
        cap = str(item.max_rank) if item.max_rank is not None else "неизвестен"
        self.rank_hint.configure(text=f"Предел ранга: {cap}. Наивысший ранг сохраняется после Forma и продажи.")
        if item.needs_mastery_rank:
            self.mastery_row.pack(fill="x", pady=(0, 6), before=self.rank_hint)
        else:
            self.mastery_row.pack_forget()
        self.owned.set(bool(progress.get("owned")))
        self.mastered.set(bool(progress.get("mastered")))
        self.favorite.set(bool(progress.get("favorite")))
        self.rank.set("" if progress.get("rank") is None else str(progress["rank"]))
        highest = progress.get("highest_rank", progress.get("rank"))
        self.highest_rank.set("" if highest is None else str(highest))
        verified_rank = progress.get("mastery_rank")
        self.mastery_rank.set("" if verified_rank is None else str(verified_rank))
        self.foundry.set(FOUNDRY_STATES.get(progress.get("foundry"), "Не начато"))
        if progress.get("foundry")=="building" and progress.get("finish_at"):
            self.status.set("Кузница · готовность "+time.strftime("%d.%m %H:%M",time.localtime(progress["finish_at"])))
        self._refresh_parts()

    def _refresh_parts(self):
        self.parts.delete(*self.parts.get_children())
        if not self.current:
            return
        for part in self.current.parts:
            prefix = {"main_blueprint": "Основной чертёж: ",
                      "crafted_component": "Готовая деталь: ",
                      "resource": "Ресурс: "}.get(part.role, "Часть: ")
            self.parts.insert("", "end", iid=part.key, text=prefix + part.name,
                              values=(f"{self.store.quantity(part.key)} / {part.required}",))
            if part.role == "crafted_component":
                bp_key = component_blueprint_key(part)
                self.parts.insert("", "end", iid=bp_key, text="  Чертёж детали: " + part.name,
                                  values=(f"{self.store.quantity(bp_key)} / {part.required}",))
        if self.current.parts:
            build = self.current.build_time_seconds
            timing = f" Время основной сборки: {build // 3600} ч." if build else ""
            self._set_details("Для запуска сборки нужны основной чертёж и готовые детали. "
                              "Чертежи деталей сами по себе их не заменяют." + timing)
        elif self.current.drops:
            self._set_details("Где добыть предмет:\n" + "\n".join(self.current.drops[:8]))
        else:
            self._set_details("Для этого предмета рецепт и источники в каталоге не указаны.")

    def _set_details(self, value: str):
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", value)
        self.details.configure(state="disabled")

    def select_part(self, _event=None):
        if not self.current or not self.parts.selection():
            return
        key = self.parts.selection()[0]
        self.part_key = key
        self.part = next((part for part in self.current.parts
                          if part.key == key or component_blueprint_key(part) == key), None)
        if self.part:
            extra = ("Отмечайте здесь именно полученный чертёж детали. "
                     "Изготовленную деталь отметьте строкой выше.\n" if key != self.part.key else "")
            self._set_details(extra + "Где добыть:\n" + ("\n".join(self.part.drops[:8])
                                                    if self.part.drops else
                                                    "Для этой части источник в каталоге не указан."))

    def save_item(self):
        if not self.current:
            return
        raw = self.rank.get().strip()
        historical = self.highest_rank.get().strip()
        verified = self.mastery_rank.get().strip() if self.current.needs_mastery_rank else ""
        try:
            rank = int(raw) if raw else None
            highest_rank = int(historical) if historical else None
            mastery_rank = int(verified) if verified else None
            if rank is not None and (highest_rank is None or rank > highest_rank):
                highest_rank = rank
            if mastery_rank is not None and (highest_rank is None or mastery_rank > highest_rank):
                highest_rank = mastery_rank
            self.store.set_item(self.current.key, owned=self.owned.get(), rank=rank,
                                mastered=self.mastered.get(), favorite=self.favorite.get(),
                                highest_rank=highest_rank, mastery_rank=mastery_rank,
                                foundry=next(key for key, label in FOUNDRY_STATES.items()
                                             if label == self.foundry.get()))
        except ValueError as exc:
            messagebox.showerror("Уровень", str(exc))
            return
        self.refresh()
        self.highest_rank.set("" if highest_rank is None else str(highest_rank))
        self.status.set(f"Прогресс «{self.current.name}» сохранён.")

    def change_part(self, delta: int):
        if not self.part or not self.part_key:
            self.status.set("Сначала выберите часть в списке.")
            return
        key = self.part_key
        self.store.set_quantity(key, max(0, self.store.quantity(key) + delta))
        self._refresh_parts()
        self.parts.selection_set(key)
        self.select_part()
        self.refresh()

    def price_for_part(self):
        if not self.part:
            self.status.set("Сначала выберите часть в списке.")
            return
        if self.part_key != self.part.key:
            self.status.set("Цена чертежа детали пока не сопоставлена с рынком; выберите готовую деталь.")
            return
        part = self.part
        self.status.set("Ищу цену выбранной части…")
        def worker():
            try:
                offers = [item for item in self.market.items() if item.game_ref == part.key]
                if not offers:
                    message = "Эта часть не найдена в каталоге Warframe.market."
                else:
                    prices = self.market.order_prices(offers[0].slug)
                    buy = f"{prices.highest_buy:g}" if prices.highest_buy is not None else "—"
                    sell = f"{prices.lowest_sell:g}" if prices.lowest_sell is not None else "—"
                    message = f"{part.name}: скупка {buy} пл.; объявления о продаже от {sell} пл."
            except MarketError as exc:
                message = str(exc)
            self.after(0, lambda: self.status.set(message))
        threading.Thread(target=worker, daemon=True).start()
