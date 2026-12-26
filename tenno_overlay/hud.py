import ctypes
import json
import os
import tkinter as tk
from ctypes import wintypes
from .visual import PANEL, TEXT, GOLD, ACCENT, FIELD, DIM


def position(value,width,height,sx,sy):
    if not isinstance(value,(list,tuple)) or len(value)!=2 or not all(type(v)==int for v in value):
        value=(sx-width-30,100)
    return max(0,min(sx-width,value[0])),max(0,min(sy-height,value[1]))


class Overlay:
    def __init__(self,root,path):
        self.root=root
        self.path=path/"positions.json"
        try:
            self.saved=json.loads(self.path.read_text("utf8"))
            if not isinstance(self.saved,dict):self.saved={}
        except (OSError,ValueError):self.saved={}
        self.window=w=tk.Toplevel(root)
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost",True)
        w.attributes("-alpha",0.97)
        w.configure(bg=PANEL,highlightbackground="#6359a9",highlightthickness=1)
        self.head=tk.Label(w,bg="#37345b",fg=GOLD,font=("Segoe UI",11,"bold"),padx=14,pady=9,anchor="w")
        self.head.pack(fill="x")
        self.head.bind("<ButtonPress-1>",self.press)
        self.head.bind("<B1-Motion>",self.drag)
        self.head.bind("<ButtonRelease-1>",self.release)
        self.body=tk.Frame(w,bg=PANEL)
        self.body.pack(fill="both",expand=True,padx=8,pady=7)
        self.done=tk.Button(w,text="Закрепить   ·   Ctrl+Alt+9",command=self.lock,
                            bg=FIELD,fg=ACCENT,relief="flat",cursor="hand2")
        self.edit=False
        self.token=self.origin=self.title=None
        self.lines=[]

    def press(self,e):
        if self.edit:self.origin=(e.x_root-self.window.winfo_x(),e.y_root-self.window.winfo_y())

    def drag(self,e):
        if self.origin and self.edit:
            self.place((e.x_root-self.origin[0],e.y_root-self.origin[1]))

    def place(self,xy):
        w=self.window
        sx,sy=w.winfo_screenwidth(),w.winfo_screenheight()
        width,height=min(570,sx),min(sy,w.winfo_reqheight())
        x,y=position(xy,width,height,sx,sy)
        w.geometry(f"{width}x{height}+{x}+{y}")
        self.xy=[x,y]

    def release(self,e=None):
        self.origin=None
        self.saved[self.title]=self.xy
        self.persist()

    def persist(self):
        try:
            tmp=self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.saved),"utf8")
            tmp.replace(self.path)
        except OSError:
            self.head.configure(text="Не удалось сохранить позицию")

    def toggle(self,title):
        if self.edit:return self.lock()
        if self.window.state()=="withdrawn":
            self.title,self.lines=title,["Перетащите окно за верхнюю полосу и закрепите."]
        self.edit=True
        self.show(self.title,self.lines)

    def lock(self):
        self.release()
        self.edit=False
        self.show(self.title,self.lines)

    def reset(self,title):
        self.saved.pop(title,None)
        self.persist()
        if self.title==title:self.place(None)

    def show(self,title,lines,seconds=35):
        if self.token:self.root.after_cancel(self.token)
        self.token=None
        if title!=self.title:self.origin=None
        self.title,self.lines=title,lines
        self.head.configure(text=("⠿   "+title+"    /    Перемещение" if self.edit else title+"     ·     Ctrl+Alt+9"),
                            cursor="fleur" if self.edit else "")
        if self.edit:self.done.pack(fill="x")
        else:self.done.pack_forget()
        for child in self.body.winfo_children():child.destroy()
        for line in lines[:10]:
            name,sep,details=line.partition(" — ")
            paths=self.root.gallery.lookup.get(name) if sep else None
            row=tk.Frame(self.body,bg=FIELD if paths else PANEL)
            row.pack(fill="x",pady=2)
            if paths:
                art=tk.Label(row,bg=FIELD,fg=DIM)
                art.pack(side="left",padx=8)
                self.root.gallery.portrait(art,paths,42)
            tk.Label(row,text=name+"\n"+details if paths else line,bg=row["bg"],
                     fg=ACCENT if line.startswith("По ") else TEXT,font=("Segoe UI",10),
                     justify="left",anchor="w",wraplength=460 if paths else 515,pady=5).pack(side="left",padx=7)
        w=self.window
        w.update_idletasks()
        if not self.origin:self.place(self.saved.get(title))
        w.deiconify()
        w.update_idletasks()
        if os.name=="nt":
            user=ctypes.windll.user32
            user.GetParent.argtypes=[wintypes.HWND]
            user.GetParent.restype=wintypes.HWND
            hwnd=user.GetParent(w.winfo_id()) or w.winfo_id()
            user.GetWindowLongW.argtypes=[wintypes.HWND,ctypes.c_int]
            user.SetWindowLongW.argtypes=[wintypes.HWND,ctypes.c_int,ctypes.c_long]
            flags=user.GetWindowLongW(hwnd,-20) | 0x80
            bits=0x08000000|0x20
            user.SetWindowLongW(hwnd,-20,flags & ~bits if self.edit else flags | bits)
        if not self.edit:self.token=self.root.after(seconds*1000,self.hide)

    def hide(self):
        if self.token:self.root.after_cancel(self.token)
        self.token=self.origin=None
        self.edit=False
        self.window.withdraw()
