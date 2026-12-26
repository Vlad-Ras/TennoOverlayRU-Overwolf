import threading
import time
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox
from tkinter.scrolledtext import ScrolledText

from .visual import urls, PANEL, GOLD, DIM, ACCENT
from .guide import load_guide, search, LABELS, wiki_info
from .trading import Ledger, whisper


def button(parent, title, action):
    ttk.Button(parent,text=title,command=action).pack(side="left",padx=(0,5))

def bar(parent):
    widget=ttk.Frame(parent)
    widget.pack(fill="x",pady=4)
    return widget

def table(parent,columns,height=8):
    frame=ttk.Frame(parent)
    frame.pack(fill="both",expand=True)
    view=ttk.Treeview(frame,columns=[str(i) for i in range(len(columns))],
                      show="headings",selectmode="browse",height=height)
    for i,(name,width) in enumerate(columns):
        view.heading(str(i),text=name)
        view.column(str(i),width=width,minwidth=38)
    scrollbar=ttk.Scrollbar(frame,command=view.yview)
    view.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right",fill="y")
    view.pack(fill="both",expand=True)
    return view

def launch(page, task, done, failed):
    def worker():
        try:
            result=task()
        except Exception as exc:
            page.after(0,failed,str(exc))
        else:
            page.after(0,done,result)
    threading.Thread(target=worker,daemon=True).start()

class Finder(ttk.Frame):
    def __init__(self,parent,market,source,store):
        super().__init__(parent,padding=12)
        self.market,self.source,self.store=market,source,store
        self.rows=[]
        self.current=None
        self.request=0
        self.loading=False
        self.job=None
        self.query=tk.StringVar()
        self.kind=tk.StringVar(value="Все")
        self.online=tk.StringVar(value="В игре")
        self.rank=tk.StringVar(value="Все")
        self.status=tk.StringVar(value="Загрузка справочника…")
        self.market_status=tk.StringVar()
        self.qty=tk.StringVar(value="1")
        self.filter=tk.StringVar()
        self.more=""
        top=bar(self)
        ttk.Label(top,text="Найти предмет",font=("Segoe UI",13,"bold")).pack(side="left",padx=6)
        self.input=ttk.Entry(top,textvariable=self.query)
        self.input.pack(side="left",fill="x",expand=True,padx=6)
        self.input.bind("<Return>",lambda e:self.first())
        self.category=ttk.Combobox(top,textvariable=self.kind,width=19,state="readonly")
        self.category.pack(side="left",padx=6)
        button(top,"Обновить данные",lambda:self.reload(True))
        ttk.Label(self,textvariable=self.status).pack(anchor="w",pady=(0,6))
        split=ttk.Panedwindow(self,orient="horizontal")
        split.pack(fill="both",expand=True)
        left=ttk.Frame(split)
        right=ttk.Frame(split,padding=(12,0,0,0))
        split.add(left,weight=1)
        split.add(right,weight=3)
        self.list=table(left,[("Предмет · RU / EN",235),("Раздел",110)])
        self.art=self.winfo_toplevel().gallery
        self.list.configure(show="tree headings")
        self.list.column("#0",width=62,stretch=False)
        self.list.heading("#0",text=" ")
        self.art.watch(self.list,lambda iid:urls(self.hits[int(iid)]))
        self.list.bind("<<TreeviewSelect>>",self.select)
        self.list.bind("<Double-1>",lambda e:self.prices())
        button(bar(left),"Ещё 300",self.next)
        card=tk.Frame(right,bg=PANEL)
        card.pack(fill="x",pady=(0,10))
        slot=tk.Frame(card,width=124,height=110,bg="#262b46")
        slot.pack(side="left",padx=(0,16))
        slot.pack_propagate(False)
        self.icon=tk.Label(slot,bg="#262b46",fg=GOLD,font=("Segoe UI",24))
        self.icon.pack(fill="both",expand=True)
        self.meta=tk.Label(card,bg=PANEL,fg=ACCENT,font=("Segoe UI",9,"bold"))
        self.meta.pack(anchor="w",pady=(12,0))
        self.name=tk.Label(card,bg=PANEL,fg=GOLD,font=("Segoe UI",16,"bold"),anchor="w",justify="left")
        self.name.pack(anchor="w",fill="x")
        card.bind("<Configure>",lambda e:self.name.configure(wraplength=max(200,e.width-155)))
        self.english=tk.Label(card,bg=PANEL,fg=DIM)
        self.english.pack(anchor="w")
        self.tabs=ttk.Notebook(right)
        self.tabs.pack(fill="both",expand=True)
        info=ttk.Frame(self.tabs,padding=8)
        shop=ttk.Frame(self.tabs,padding=8)
        self.tabs.add(info,text="  Где добыть  ")
        self.tabs.add(shop,text="  Warframe Market  ")
        line=bar(info)
        button(line,"Условия из Wiki",self.wiki)
        button(line,"Открыть Wiki",lambda:self.current and webbrowser.open(self.current.wiki_url()))
        ttk.Label(line,text="Фильтр").pack(side="left")
        ttk.Entry(line,textvariable=self.filter,width=18).pack(side="left",fill="x",expand=True,padx=5)
        self.details=ScrolledText(info,wrap="word",font=("Segoe UI",10),padx=10,pady=8,
                                  bg=PANEL,fg="#e4eef8",relief="flat",width=48,height=12)
        self.details.tag_configure("section",foreground="#72e0d0",font=("Segoe UI",11,"bold"),spacing1=8)
        self.details.pack(fill="both",expand=True)
        self.details.configure(state="disabled")
        line=bar(shop)
        ttk.Label(line,text="Ранг  ").pack(side="left")
        ttk.Combobox(line,textvariable=self.rank,state="readonly",width=5,
                     values=["Все",*range(11)]).pack(side="left",padx=(0,8))
        ttk.Combobox(line,textvariable=self.online,state="readonly",width=10,
                     values=("В игре","В сети","Все")).pack(side="left",padx=(0,8))
        button(line,"Обновить",lambda:self.prices(True))
        button(line,"Открыть на сайте",self.open_market)
        self.orders=table(shop,[("Ордер",78),("Игрок",126),("Ранг",48),("Пл./шт.",68),
                                 ("Партия",62),("Запас",57),("Статус",75)])
        line=bar(shop)
        ttk.Label(line,text="Количество  ").pack(side="left")
        ttk.Entry(line,textvariable=self.qty,width=6).pack(side="left",padx=(0,6))
        button(line,"Копировать /w",self.copy)
        self.orders.bind("<<TreeviewSelect>>",self.pick)
        ttk.Label(shop,textvariable=self.market_status,wraplength=570).pack(anchor="w")
        ttk.Label(shop,text="ПК / кроссплей · кэш 60 с. Сообщение отправляется вручную в игре.").pack(anchor="w")
        for var in (self.query,self.kind):
            var.trace_add("write",self.queue)
        self.filter.trace_add("write",lambda *_:self.render())
        self.rank.trace_add("write",lambda *_:self.maybe_prices())
        self.online.trace_add("write",lambda *_:self.maybe_prices())
        self.tabs.bind("<<NotebookTabChanged>>",lambda e:self.maybe_prices())
        self.reload()

    def reload(self,force=False):
        if self.loading:return
        self.loading=True
        self.status.set("Загружаю каталог WFCD и рынок…")
        launch(self,lambda:load_guide(self.source,self.market,force),self.loaded,self.failed)

    def failed(self,error):
        self.loading=False
        self.status.set("Ошибка обновления: "+error[:105])

    def loaded(self,result):
        self.loading=False
        self.rows,errors=result
        self.art.index(self.rows)
        self.warning="  ·  недоступно: "+", ".join(errors) if errors else ""
        self.category.configure(values=["Все"]+sorted({LABELS.get(x.kind,x.kind) for x in self.rows}))
        self.draw()

    def queue(self,*_):
        if self.job:self.after_cancel(self.job)
        self.job=self.after(200,self.draw)

    def draw(self):
        self.job=None
        if not self.rows:
            if not self.loading:self.status.set("Нет данных. Проверьте сеть и обновите справочник.")
            return
        self.hits=search(self.rows,self.query.get(),self.kind.get())
        self.list.delete(*self.list.get_children())
        self.current=None
        self.art.portrait(self.icon,())
        self.english.configure(text="")
        self.meta.configure(text="КАТАЛОГ")
        self.name.configure(text="Выберите предмет слева" if self.hits else "Ничего не найдено")
        self.clear_orders()
        self.render()
        self.next()
        if self.hits:self.list.selection_set("0")

    def next(self):
        if not hasattr(self,"hits"):return
        start=len(self.list.get_children())
        for i,r in enumerate(self.hits[start:start+300],start):
            self.list.insert("","end",iid=str(i),values=(r.name,LABELS.get(r.kind,r.kind)))
        self.status.set(f"Показано {len(self.list.get_children())} из {len(self.hits)}  ·  WFCD + Warframe Market  ·  Двойной щелчок открывает цены"+self.warning)

    def first(self):
        if self.job:self.after_cancel(self.job)
        self.draw()
        if self.list.exists("0"):self.list.selection_set("0")

    def select(self,*_):
        sel=self.list.selection()
        if not sel:return
        self.current=r=self.hits[int(sel[0])]
        self.more=""
        self.art.portrait(self.icon,urls(r))
        self.meta.configure(text=LABELS.get(r.kind,r.kind).upper()+("    /    "+str(r.market.ducats)+" ДУК." if r.market and r.market.ducats else ""))
        self.name.configure(text=r.name)
        self.english.configure(text=r.en if r.name!=r.en else "")
        self.filter.set("")
        self.clear_orders()
        self.rank.set("Все")
        self.qty.set("1")

    def render(self):
        t=self.details
        t.configure(state="normal")
        t.delete("1.0","end")
        r=self.current
        if r:
            def section(title,lines):
                t.insert("end",title+"\n","section")
                for line in lines:
                    t.insert("end",str(line)+"\n")
            if r.description:section("Описание",[r.description])
            if r.market:
                section("Торговля",["Доступен на Warframe Market"+(f"  ·  {r.market.ducats} дук." if r.market.ducats else "")])
            if r.recipe:
                section("Рецепт · есть / требуется",[f"{name}   {self.store.quantity(key)} / {count}" for name,count,key in r.recipe])
            if self.more:section("Warframe Wiki · Acquisition (EN)",[self.more])
            q=self.filter.get().casefold()
            lines=[s for s in r.sources if q in s.casefold()]
            section(f"Источники и награды · {len(lines)}",lines or ["Нет совпадений. Проверьте раздел «Условия из Wiki»."])
            section("Покрытие",["WFCD · часть названий на английском. Архивные реликвии и временные события могут отсутствовать в текущей ротации."])
        t.configure(state="disabled")

    def wiki(self):
        r=self.current
        if not r:return
        self.more="Загружаю условия получения…"
        self.render()
        def show(text):
            if self.current is r:
                self.more=text
                self.render()
        launch(self,lambda:wiki_info(r,self.market.cache_dir),show,show)

    def clear_orders(self):
        self.request+=1
        self.orders.delete(*self.orders.get_children())
        self.market_status.set("Нажмите «Обновить»." if self.current and self.current.market else "Торговая позиция не найдена.")

    def maybe_prices(self):
        if self.tabs.index("current")==1 and self.current and self.current.market:
            self.prices()

    def prices(self,refresh=False):
        if not self.current or not self.current.market:
            self.tabs.select(1)
            return
        if self.tabs.index("current")!=1:
            self.tabs.select(1)
            return
        self.clear_orders()
        token=self.request
        slug=self.current.market.slug
        status={"В игре":"ingame","В сети":"online","Все":"all"}[self.online.get()]
        rank=None if self.rank.get()=="Все" else int(self.rank.get())
        self.market_status.set("Загружаю предложения…")
        def done(rows):
            if token!=self.request:return
            self.offers=rows
            for i,(side,user,level,price,pack,stock,status) in enumerate(rows):
                self.orders.insert("","end",iid=str(i),values=("Продажа" if side=="sell" else "Скупка",
                    user,"—" if level is None else level,f"{price/pack:g}",pack,stock,status))
            self.market_status.set(f"Ордеров: {len(rows)}  ·  "+("Выберите ордер и укажите количество." if rows else "Нет ордеров для этого ранга."))
        launch(self,lambda:self.market.offers(slug,rank,status,refresh),done,lambda e: token==self.request and self.market_status.set(e))

    def pick(self,*_):
        sel=self.orders.selection()
        if sel:
            row=self.offers[int(sel[0])]
            self.qty.set(str(row[4]))
            self.market_status.set(f"{row[1]} · {row[4]} шт. за {row[3]} пл. · доступно {row[5]} шт.")

    def copy(self):
        sel=self.orders.selection()
        if not sel:return
        try:
            msg=whisper(self.current,self.offers[int(sel[0])],int(self.qty.get()))
        except ValueError as exc:
            self.market_status.set(str(exc))
            return
        self.clipboard_clear()
        self.clipboard_append(msg)
        self.market_status.set("Скопировано: "+msg)

    def open_market(self):
        if self.current and self.current.market:
            import urllib.parse
            webbrowser.open("https://warframe.market/items/"+urllib.parse.quote(self.current.market.slug,safe=""))

class History(ttk.Frame):
    def __init__(self,parent,directory):
        super().__init__(parent,padding=16)
        self.db=Ledger(directory/"trades.sqlite")
        self.summary=tk.StringVar()
        ttk.Label(self,text="Журнал сделок",font=("Segoe UI",16,"bold")).pack(anchor="w")
        ttk.Label(self,text="Записывайте завершённые сделки вручную. Итог указан в платине за всё количество.").pack(anchor="w")
        line=bar(self)
        self.side=tk.StringVar(value="Продажа")
        ttk.Combobox(line,textvariable=self.side,values=["Продажа","Покупка"],state="readonly",width=10).pack(side="left")
        self.fields=[]
        for label,width in [("Предмет",30),("Кол-во",6),("Итого",7)]:
            ttk.Label(line,text="  "+label+"  ").pack(side="left")
            e=ttk.Entry(line,width=width)
            e.pack(side="left")
            self.fields.append(e)
        button(line,"Записать",self.add)
        self.table=table(self,[("Дата",140),("Предмет",330),("Кол-во",75),("Платина",100)])
        button(bar(self),"Удалить запись",self.remove)
        ttk.Label(self,textvariable=self.summary,font=("Segoe UI",12,"bold")).pack(anchor="w")
        self.refresh()

    def refresh(self):
        rows=self.db.rows()
        self.table.delete(*self.table.get_children())
        for key,stamp,title,qty,total in rows:
            self.table.insert("","end",iid=str(key),values=(time.strftime("%d.%m.%Y %H:%M",time.localtime(stamp)),title,qty,f"{total:+}"))
        sales=sum(x[-1] for x in rows if x[-1]>0)
        net=sum(x[-1] for x in rows)
        self.summary.set(f"Сделок: {len(rows)}    Продажи: {sales}    Покупки: {sales-net}    Баланс сделок: {net:+}")

    def add(self):
        title,qty,total=[e.get().strip() for e in self.fields]
        try:
            if int(total)<=0:raise ValueError
            self.db.add(title,int(qty),int(total)*(1 if self.side.get()=="Продажа" else -1))
        except ValueError:
            messagebox.showwarning("Проверьте ввод","Укажите предмет и два целых положительных числа.")
            return
        self.refresh()
        for e in self.fields:e.delete(0,"end")

    def remove(self):
        sel=self.table.selection()
        if sel and messagebox.askyesno("Журнал","Удалить выбранную запись?"):
            self.db.remove(int(sel[0]))
            self.refresh()
