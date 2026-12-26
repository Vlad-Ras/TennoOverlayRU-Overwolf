from __future__ import annotations

import ctypes
import os
import threading
import tkinter as tk
from ctypes import wintypes
from tkinter import messagebox, ttk

from PIL import ImageGrab

from .catalog import CatalogSource
from .collection import Collection
from .collection_ui import CollectionPage
from .edition import load_edition
from .import_ui import ImportPage
from .finder import Finder, History
from .market import Market, MarketError
from .mastery_ui import MasteryPage
from .ocr import read_image
from .overwolf_sync import SnapshotReader, apply_inventory
from .recommendations import Reward, reward_lines
from .recognition import recognize_items, compare_rolls
from .relics import RelicSource, parse_relic_names, summary_line, value_relic
from .relic_ui import RelicPage
from .sets_ui import SetsPage

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x20
WS_EX_TOOLWINDOW = 0x80
WS_EX_NOACTIVATE = 0x08000000

MODES = {
    1: "Награды реликвии",
    2: "Выбор реликвии",
    3: "Мод разлома из чата",
    4: "Перекрутка мода разлома",
}


class Point(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class Rect(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


def active_window_bounds() -> tuple[int, int, int, int] | None:
    if os.name != "nt":
        return None
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(Rect)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(Point)]
    hwnd = user32.GetForegroundWindow()
    title = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, title, 512)
    if "Warframe" not in title.value:
        return None
    rect = Rect()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    point = Point()
    if not user32.ClientToScreen(hwnd, ctypes.byref(point)):
        return None
    return (point.x, point.y, point.x + rect.right, point.y + rect.bottom)


from .hud import Overlay
from .visual import theme, shell, Gallery

class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.edition = load_edition()
        self.root.title("Tenno Overlay RU 0.13 — " + ("Overwolf" if self.edition == "overwolf" else "без Overwolf"))
        width=min(1440,root.winfo_screenwidth()-40)
        height=min(900,root.winfo_screenheight()-90)
        self.root.geometry(f"{width}x{height}")
        theme(root)
        self.market = Market()
        self.collection = Collection(self.market.cache_dir / "collection.json")
        self.sync_reader = (SnapshotReader(self.market.cache_dir / "overwolf-snapshot.json")
                            if self.edition == "overwolf" else None)
        self.sync_status = tk.StringVar(value=("Синхронизация Overwolf: ожидаю событие инвентаря."
                                               if self.sync_reader else
                                               "Версия без Overwolf: коллекция заполняется вручную или через проверенный импорт скриншотов."))
        self.last_sync_snapshot = None
        self.sync_equipment_ready = False
        self.relic_source = RelicSource(self.market.cache_dir)
        root.gallery = Gallery(root,self.market.cache_dir)
        self.overlay = Overlay(root,self.market.cache_dir)
        self.busy = False
        self.status = tk.StringVar(value="Готово. Запустите Warframe и нажмите Ctrl+Alt+1…4.")
        self.mode = tk.IntVar(value=1)
        self.hotkeys: list[int] = []
        self.hotkey_thread_id: int | None = None
        self._build()
        if self.sync_reader:
            self.root.after(1500, self._poll_overwolf)
        self._register_hotkeys()
        threading.Thread(target=self._warm_catalog, daemon=True).start()
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def _warm_catalog(self):
        try:
            self.market.items()
        except MarketError:
            pass

    def _poll_overwolf(self):
        try:
            snapshot = self.sync_reader.read_new()
            if snapshot is not None:
                self.last_sync_snapshot = snapshot
                self.sync_equipment_ready = False
                self._apply_overwolf(snapshot)
                self.sync_equipment_ready = bool(self.collection_page.equipment)
            if (self.last_sync_snapshot is not None and not self.sync_equipment_ready
                    and self.collection_page.equipment):
                self._apply_overwolf(self.last_sync_snapshot)
                self.sync_equipment_ready = True
        except (OSError, ValueError) as exc:
            self.sync_status.set(f"Синхронизация Overwolf: {exc}")
        finally:
            self.root.after(1500, self._poll_overwolf)

    def _apply_overwolf(self, snapshot):
        result = apply_inventory(self.collection, snapshot, self.collection_page.equipment)
        self.collection_page.refresh()
        if self.collection_page.list.selection():
            self.collection_page.select()
        if self.sets_page.loaded:
            self.sets_page.refresh()
        self.mastery_page.refresh(self.collection_page.equipment)
        self.sync_status.set(f"Синхронизация Overwolf: увидено {result.observed}, "
                             f"обновлено количеств {result.quantities_changed}, "
                             f"добавлено вещей {result.owned_marked}, "
                             f"снято наличие {result.owned_cleared}. "
                             "Отсутствующие в снимке позиции пока не удаляются.")

    def _build(self):
        notebook = shell(self.root,self.edition)
        self.notebook = notebook
        self.finder = Finder(notebook, self.market, CatalogSource(self.market.cache_dir), self.collection)
        notebook.add(self.finder, text="Поиск и рынок")
        frame = ttk.Frame(notebook, padding=18)
        notebook.add(frame, text="Оверлеи")
        collection = CollectionPage(notebook, self.collection, CatalogSource(self.market.cache_dir), self.market)
        self.collection_page = collection
        notebook.add(collection, text="Коллекция")
        relic = RelicPage(notebook, self.collection, self.relic_source, self.market)
        notebook.add(relic,
                     text="Реликвии")
        notebook.add(ImportPage(notebook, self.collection, lambda: collection.equipment,
                                collection.refresh), text="Импорт")
        sets_page = SetsPage(notebook, self.collection, self.market)
        self.sets_page = sets_page
        art=self.root.gallery
        for tree in (collection.list,collection.parts,sets_page.list):
            art.watch(tree,lambda iid:art.lookup.get(iid))
        for tree in (relic.table,sets_page.parts):
            art.watch(tree,lambda iid,t=tree:art.lookup.get(t.item(iid,"text")))
        notebook.add(sets_page, text="Наборы")
        mastery_page = MasteryPage(notebook, self.collection)
        self.mastery_page = mastery_page
        notebook.add(mastery_page, text="Мастерство")
        notebook.add(History(notebook, self.market.cache_dir), text="Сделки")
        self.root.bind("<Control-f>", lambda _: (notebook.select(0), self.finder.input.focus_set()))
        def on_tab_changed(_event):
            current = notebook.select()
            if current == str(sets_page):
                if sets_page.loaded:
                    sets_page.refresh()
                else:
                    sets_page.reload()
            elif current == str(mastery_page):
                mastery_page.refresh(collection.equipment)
        notebook.bind("<<NotebookTabChanged>>", on_tab_changed)
        ttk.Label(frame, textvariable=self.sync_status, wraplength=930).pack(anchor="w", pady=(0, 8))
        ttk.Label(frame, text="Распознавание на русском и английском",
                  font=("Segoe UI", 16, "bold")).pack(anchor="w", pady=(0, 12))
        layout=ttk.Frame(frame)
        layout.pack(fill="x",pady=5)
        ttk.Button(layout,text="Переместить / закрепить    Ctrl+Alt+9",style="Accent.TButton",
                   command=lambda:self.overlay.toggle(MODES[self.mode.get()])).pack(side="left")
        ttk.Button(layout,text="Сбросить позицию",command=lambda:self.overlay.reset(MODES[self.mode.get()])).pack(side="left",padx=8)
        ttk.Label(frame,text="Выберите режим, откройте перемещение и потяните за верхнюю полосу. Позиции сохраняются отдельно.").pack(anchor="w")
        for key, title in MODES.items():
            row = ttk.Frame(frame)
            row.pack(fill="x", pady=3)
            ttk.Radiobutton(row, text=title, value=key, variable=self.mode).pack(side="left")
            ttk.Button(row, text=f"Ctrl+Alt+{key}", command=lambda k=key: self.capture(k)).pack(side="right")
        ttk.Label(frame, text="Текст распознавания (можно исправить вручную):").pack(anchor="w", pady=(16, 4))
        self.text = tk.Text(frame, height=8, wrap="word", font=("Segoe UI", 11))
        self.text.pack(fill="both", expand=True)
        actions = ttk.Frame(frame)
        actions.pack(fill="x", pady=10)
        ttk.Button(actions, text="Показать по введённому тексту",
                   command=self.show_from_text).pack(side="left")
        ttk.Button(actions, text="Скрыть оверлей", command=self.overlay.hide).pack(side="right")
        ttk.Label(frame, textvariable=self.status, wraplength=610).pack(anchor="w")

    def _register_hotkeys(self):
        if os.name != "nt":
            self.status.set("Для игрового оверлея требуется Windows 10/11.")
            return
        threading.Thread(target=self._hotkey_loop, daemon=True).start()

    def _hotkey_loop(self):
        user32 = ctypes.windll.user32
        user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                        wintypes.UINT, wintypes.UINT]
        self.hotkey_thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        for key in MODES:
            if user32.RegisterHotKey(None, key, MOD_CONTROL | MOD_ALT, ord(str(key))):
                self.hotkeys.append(key)
        if user32.RegisterHotKey(None, 10, MOD_CONTROL | MOD_ALT, ord("0")):
            self.hotkeys.append(10)
        if user32.RegisterHotKey(None,9,MOD_CONTROL | MOD_ALT,ord("9")):
            self.hotkeys.append(9)
        if len(self.hotkeys) < 6:
            self.root.after(0, lambda: self.status.set(
                "Часть горячих клавиш занята другой программой. Используйте кнопки окна."))
        message = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == WM_HOTKEY:
                    key = int(message.wParam)
                    if key == 10:
                        self.root.after(0, self.overlay.hide)
                    elif key==9:
                        self.root.after(0,lambda:self.overlay.toggle(MODES[self.mode.get()]))
                    elif key in MODES:
                        self.root.after(0, lambda k=key: self.capture(k))
        finally:
            for key in self.hotkeys:
                user32.UnregisterHotKey(None, key)

    def capture(self, mode: int):
        if self.busy:
            return
        bounds = active_window_bounds()
        if bounds is None:
            self.status.set("Сначала откройте Warframe. Для проверки без игры можно ввести текст вручную.")
            return
        self.busy = True
        self.mode.set(mode)
        self.overlay.hide()
        self.status.set("Снимок экрана и локальное распознавание…")
        # Yield one frame so the overlay cannot appear in its own screenshot.
        self.root.after(120, lambda: self._capture_image(bounds, mode))

    def _capture_image(self, bounds, mode):
        try:
            image = ImageGrab.grab(bbox=bounds, all_screens=True)
        except Exception as exc:
            self.busy = False
            self.status.set(f"Не удалось получить изображение игры: {exc}")
            return

        def worker():
            try:
                text = read_image(image)
                self.root.after(0, lambda: self._finish_capture(text, mode))
            except Exception as exc:
                self.root.after(0, lambda e=str(exc): self._failed(e))

        threading.Thread(target=worker, daemon=True).start()

    def _failed(self, error):
        self.busy = False
        self.status.set(error)
        messagebox.showerror("Распознавание", error)

    def _finish_capture(self, text, mode):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.busy = False
        self.show_from_text(mode)

    def show_from_text(self, mode: int | None = None):
        if self.busy:
            return
        mode = mode or self.mode.get()
        raw = self.text.get("1.0", "end").strip()
        if not raw:
            self.status.set("Текст не распознан. Проверьте язык rus+eng в Tesseract.")
            return
        self.busy = True
        self.status.set("Сопоставление названий и загрузка цен…")
        self.overlay.show(MODES[mode], ["Распознаю названия и цены…"], seconds=45)

        def worker():
            try:
                if mode in (3, 4):
                    lines = compare_rolls(raw)
                elif mode == 2:
                    relics = parse_relic_names(raw)
                    if not relics:
                        lines = ["Не удалось распознать названия реликвий.",
                                 "Пример: Lith A1 или Лит A1. Исправьте текст и повторите."]
                    else:
                        lines = []
                        complete = []
                        for relic in relics:
                            try:
                                value = value_relic(relic, "Intact", self.relic_source, self.market)
                                lines.append(summary_line(value))
                                if value.price_coverage >= 99:
                                    complete.append(value)
                            except (RuntimeError, ValueError, MarketError) as exc:
                                lines.append(f"{relic.label}: {exc}")
                        if len(complete) == len(relics) and complete:
                            best = max(complete, key=lambda v: v.expected_buy)
                            lines.append(f"По ожидаемой скупке: {best.name.label}")
                else:
                    matches = recognize_items(raw, self.market.items())
                    if mode == 1 and matches:
                        rewards = [Reward(item, marked_quantity=self.collection.quantity(item.game_ref))
                                   if item.game_ref else Reward(item) for item in matches]
                        self.root.after(0, lambda current=reward_lines(rewards, loading=True):
                                        self.overlay.show(MODES[mode], current, seconds=45))
                        for index, item in enumerate(matches):
                            try:
                                rewards[index] = Reward(item, self.market.order_prices(item.slug),
                                                        marked_quantity=rewards[index].marked_quantity)
                            except MarketError:
                                rewards[index] = Reward(item, error=True,
                                                        marked_quantity=rewards[index].marked_quantity)
                            self.root.after(0, lambda current=reward_lines(rewards, loading=True): self.overlay.show(
                                MODES[mode], current, seconds=35))
                        lines = reward_lines(rewards)
                    else:
                        lines = ["Не удалось уверенно сопоставить названия наград.",
                                 "Исправьте текст в окне приложения и повторите."]
                self.root.after(0, lambda: self._show_result(mode, lines))
            except Exception as exc:
                self.root.after(0, lambda e=str(exc): self._failed(e))

        threading.Thread(target=worker, daemon=True).start()

    def _show_result(self, mode, lines):
        self.busy = False
        self.overlay.show(MODES[mode], lines)
        self.status.set("Оверлей открыт. Ctrl+Alt+0 — скрыть.")

    def close(self):
        if os.name == "nt" and self.hotkey_thread_id:
            ctypes.windll.user32.PostThreadMessageW(self.hotkey_thread_id, WM_QUIT, 0, 0)
        self.root.destroy()


def main():
    if os.name == "nt":
        kernel = ctypes.windll.kernel32
        kernel.CreateMutexW.restype = wintypes.HANDLE
        mutex = kernel.CreateMutexW(None,False,"Local\\TennoOverlayRU.Collection")
        if mutex and kernel.GetLastError()==183:
            ctypes.windll.user32.MessageBoxW(None,"Tenno Overlay RU уже запущен.","Tenno Overlay RU",0)
            return
        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
