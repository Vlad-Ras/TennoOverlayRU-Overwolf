from __future__ import annotations

import threading
from tkinter import messagebox, ttk
import tkinter as tk

from .collection import Collection
from .market import Market
from .relics import squad_value, RelicSource, STATES, parse_relic_names, summary_line, value_relic


class RelicPage(ttk.Frame):
    def __init__(self, parent, store: Collection, source: RelicSource, market: Market):
        super().__init__(parent, padding=18)
        self.store, self.source, self.market = store, source, market
        self.name = tk.StringVar()
        self.state = tk.StringVar(value="Нетронутая")
        self.players = tk.StringVar(value="1")
        self.sequence = 0
        self.quantity = tk.StringVar(value="0")
        self.result = tk.StringVar(value="Введите реликвию, например: Лит A1.")
        self._build()

    def _build(self):
        ttk.Label(self, text="Планировщик реликвий", font=("Segoe UI", 16, "bold")).pack(anchor="w")
        ttk.Label(self, text="Награды и шансы — из таблицы выпадений; цены — из ордеров скупки. Дукаты можно получить при сдаче подходящей награды в киоске.",
                  wraplength=950).pack(anchor="w", pady=(4, 12))
        line = ttk.Frame(self)
        line.pack(fill="x")
        ttk.Label(line, text="Реликвия:").pack(side="left")
        ttk.Entry(line, textvariable=self.name, width=24).pack(side="left", padx=7)
        ttk.Label(line, text="Качество:").pack(side="left", padx=(10, 0))
        ttk.Combobox(line, textvariable=self.state, state="readonly", width=16,
                     values=list(STATES)).pack(side="left", padx=7)
        ttk.Label(line,text="Игроков:").pack(side="left")
        ttk.Combobox(line,textvariable=self.players,values=(1,2,3,4),width=3,state="readonly").pack(side="left")
        ttk.Button(line, text="Рассчитать", command=self.calculate).pack(side="left", padx=8)
        quantity_row = ttk.Frame(self)
        quantity_row.pack(fill="x", pady=10)
        ttk.Label(quantity_row, text="Количество у меня:").pack(side="left")
        ttk.Entry(quantity_row, textvariable=self.quantity, width=7).pack(side="left", padx=8)
        ttk.Button(quantity_row, text="Сохранить", command=self.save_quantity).pack(side="left")
        ttk.Label(quantity_row, text="Учёт количества заполняется здесь вручную.").pack(side="left", padx=16)
        self.table = ttk.Treeview(self, columns=("chance", "buy", "sell", "ducats"), show="tree headings")
        self.table.heading("#0", text="Награда")
        self.table.heading("chance", text="Шанс")
        self.table.heading("buy", text="Скупка")
        self.table.heading("sell", text="Продажа от")
        self.table.heading("ducats", text="Дукаты при сдаче")
        self.table.column("#0", width=410)
        for column, width in (("chance", 100), ("buy", 100), ("sell", 110), ("ducats", 145)):
            self.table.column(column, width=width, anchor="center")
        self.table.pack(fill="both", expand=True)
        ttk.Label(self, textvariable=self.result, font=("Segoe UI", 11, "bold"),
                  wraplength=950).pack(anchor="w", pady=10)

    def _relic(self):
        names = parse_relic_names(self.name.get(), limit=1)
        if not names:
            self.result.set("Укажите название вроде Lith A1 или Лит A1.")
            return None
        return names[0]

    def _stock_key(self, relic):
        return f"relic:{relic.tier}:{relic.code}:{STATES[self.state.get()]}"

    def save_quantity(self):
        relic = self._relic()
        if not relic:
            return
        try:
            count = int(self.quantity.get())
            self.store.set_quantity(self._stock_key(relic), count)
        except (ValueError, KeyError) as exc:
            messagebox.showerror("Количество", f"Укажите целое число от нуля: {exc}")
            return
        self.result.set(f"Записано: {relic.label}, {count} шт.")

    def calculate(self):
        relic = self._relic()
        if not relic:
            return
        state = STATES[self.state.get()]
        self.sequence += 1
        seq, players = self.sequence, int(self.players.get())
        self.quantity.set(str(self.store.quantity(self._stock_key(relic))))
        self.result.set("Загружаю награды и цены…")
        def worker():
            try:
                value = value_relic(relic, state, self.source, self.market)
                self.after(0, lambda: seq==self.sequence and self._render(value,players))
            except Exception as exc:
                self.after(0, lambda error=str(exc): seq==self.sequence and self.result.set(error))
        threading.Thread(target=worker, daemon=True).start()

    def _render(self, value, players):
        self.table.delete(*self.table.get_children())
        for drop in value.drops:
            self.table.insert("", "end", text=drop.drop.name,
                              values=(f"{drop.drop.chance:g}%",
                                      f"{drop.buy_price:g} пл." if drop.buy_price is not None else "—",
                                      f"{drop.sell_price:g} пл." if drop.sell_price is not None else "—",
                                      drop.ducats if drop.ducats is not None else "—"))
        summary=summary_line(value)
        if players>1:
            try:
                estimate=squad_value(value,players)
                sign="от " if value.price_coverage<99 else ""
                summary+=f" · {players} одинаковых реликвии, лучший выбор по скупке: {sign}{estimate:.1f} пл." if value.price_coverage else ""
            except ValueError as exc:
                summary+=" · "+str(exc)
        self.result.set(summary)
