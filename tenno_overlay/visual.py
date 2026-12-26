"""Dark desktop shell and a lazy, local thumbnail cache."""
import hashlib
import io
import queue
import threading
import tkinter as tk
import urllib.parse
import urllib.request
from tkinter import ttk
from collections import OrderedDict
from PIL import Image, ImageTk, ImageOps

BG, PANEL, FIELD, LINE = "#10131e", "#191e2e", "#222940", "#303954"
TEXT, DIM, GOLD, ACCENT = "#edf1ff", "#a9b5d1", "#ffcb75", "#82dcd9"


def theme(root):
    root.configure(bg=BG)
    for k,v in {"background":PANEL,"foreground":TEXT,"insertBackground":ACCENT,
                "selectBackground":"#414d81","selectForeground":"white","highlightThickness":0,
                "relief":"flat","borderWidth":0}.items():
        root.option_add("*Text."+k,v)
    root.option_add("*TCombobox*Listbox.background",FIELD)
    root.option_add("*TCombobox*Listbox.foreground",TEXT)
    s=ttk.Style(root)
    s.theme_use("clam")
    s.configure(".",background=BG,foreground=TEXT,font=("Segoe UI",10),
                bordercolor=LINE,lightcolor=BG,darkcolor=BG,focuscolor=ACCENT,
                fieldbackground=PANEL,arrowcolor=DIM,troughcolor=BG)
    s.configure("TButton",background=FIELD,padding=(8,5),borderwidth=0)
    s.configure("Accent.TButton",background="#50499c",foreground="white")
    for c in ("TButton","Accent.TButton","TCheckbutton","TRadiobutton","TScrollbar"):
        s.map(c,background=[("pressed","#514698"),("active","#343e64")],
              foreground=[("disabled","#76809b"),("active","white")])
    for c in ("TCheckbutton","TRadiobutton"):
        s.map(c,indicatorbackground=[("selected",ACCENT),("!selected",FIELD)])
    for c in ("TEntry","TCombobox","TSpinbox"):
        s.configure(c,padding=6,insertcolor=TEXT,lightcolor=PANEL,darkcolor=PANEL)
        s.map(c,fieldbackground=[("readonly",FIELD),("!disabled",PANEL)],
              foreground=[("readonly",TEXT)],background=[("active",LINE),("!disabled",FIELD)],
              bordercolor=[("focus",ACCENT)])
    s.configure("Treeview",rowheight=29,background=PANEL,fieldbackground=PANEL,borderwidth=0)
    s.configure("Art.Treeview",rowheight=48)
    s.configure("Treeview.Heading",background=FIELD,foreground=DIM,padding=6,borderwidth=0)
    s.map("Treeview.Heading",background=[("active",LINE)])
    s.map("Treeview",background=[("selected","#403e74")],foreground=[("selected","white")])
    s.configure("TNotebook",borderwidth=0,tabmargins=0)
    s.configure("TNotebook.Tab",background=PANEL,foreground=DIM,padding=(13,8),borderwidth=0)
    s.map("TNotebook.Tab",background=[("selected","#353354"),("active",LINE)],
          foreground=[("selected",GOLD)])
    s.layout("Shell.TNotebook.Tab",[])
    s.configure("TScrollbar",background=LINE,arrowsize=12,borderwidth=0)
    s.configure("Horizontal.TProgressbar",background=ACCENT)


def shell(root,edition):
    rail=tk.Frame(root,bg=PANEL)
    rail.pack(side="left",fill="y")
    tk.Label(rail,text="◈  TENNO",font=("Segoe UI",15,"bold"),fg=GOLD,bg=PANEL).pack(pady=(20,0))
    tk.Label(rail,text="O V E R L A Y   /   R U",font=("Segoe UI",8),fg=DIM,bg=PANEL).pack(pady=(0,22))
    tk.Label(rail,text=("Overwolf" if edition=="overwolf" else "Manual")+"   ·   0.13",
             fg=DIM,bg=PANEL,pady=14).pack(side="bottom")
    book=ttk.Notebook(root,style="Shell.TNotebook")
    book.pack(fill="both",expand=True)
    links=[]
    def refresh(*_):
        for i,b in enumerate(links):
            active=book.index("current")==i
            b.config(bg="#343354" if active else PANEL,fg=GOLD if active else DIM)
    def populate():
        for i,icon in enumerate("⌕ ◇ ▦ ◉ ↓ ▤ ☆ ⇄".split()):
            b=tk.Label(rail,text=icon+"   "+book.tab(i,"text"),font=("Segoe UI",10,"bold"),
                       padx=12,pady=11,anchor="w",cursor="hand2")
            b.pack(fill="x",padx=5,pady=2)
            b.bind("<Button-1>",lambda e,n=i:book.select(n))
            b.bind("<Enter>",lambda e:e.widget.config(fg=TEXT))
            b.bind("<Leave>",refresh)
            links.append(b)
        refresh()
        book.bind("<<NotebookTabChanged>>",refresh,add="+")
    root.after_idle(populate)
    return book


def urls(row):
    paths=[]
    name=getattr(row,"image","")
    icon=getattr(getattr(row,"market",None),"icon","")
    if icon and icon.startswith("items/images/") and ".." not in icon:
        paths.append("https://warframe.market/static/assets/"+urllib.parse.quote(icon))
    if name and "/" not in name and name.lower().endswith((".png",".webp",".jpg")):
        for host in ("https://raw.githubusercontent.com/WFCD/warframe-items/master/data/img/",
                     "https://cdn.jsdelivr.net/gh/WFCD/warframe-items@master/data/img/"):
            paths.append(host+urllib.parse.quote(name))
    return tuple(paths)


class Gallery:
    def __init__(self,root,path):
        self.root=root
        self.path=path/"art"
        self.path.mkdir(exist_ok=True,parents=True)
        self.jobs=queue.Queue()
        self.ready=queue.Queue()
        self.pending=set()
        self.images=OrderedDict()
        self.lookup={}
        self.views=[]
        self.portraits={}
        self.blank=ImageTk.PhotoImage(Image.new("RGBA",(42,42)))
        for _ in range(4):
            threading.Thread(target=self.worker,daemon=True).start()
        root.after(100,self.poll)

    def index(self,rows):
        self.lookup.clear()
        for row in rows:
            paths=urls(row)
            if not paths: continue
            for key in (row.key,row.name,row.en,getattr(row.market,"slug",None)):
                if key:self.lookup.setdefault(key,paths)

    def watch(self,tree,key):
        tree.configure(style="Art.Treeview")
        tree.tag_configure("odd",background="#1d2336")
        self.views.append((tree,key,{}))

    def worker(self):
        while True:
            paths=self.jobs.get()
            image=None
            for url in paths:
                cache=self.path/hashlib.sha256(url.encode()).hexdigest()
                try:
                    if cache.exists():
                        data=cache.read_bytes()
                    else:
                        with urllib.request.urlopen(url,timeout=6) as response:
                            data=response.read(5_000_001)
                    if len(data)>5_000_000: continue
                    with Image.open(io.BytesIO(data)) as original:
                        if original.width*original.height>12000000: continue
                        image=original.convert("RGBA")
                    if not cache.exists():cache.write_bytes(data)
                    break
                except Exception:
                    image=None
                    try:cache.unlink(missing_ok=True)
                    except OSError:pass
            self.ready.put((paths,image))

    def get(self,paths,size):
        if not paths:return None
        if paths not in self.images:
            if paths not in self.pending and len(self.pending)<28:
                self.pending.add(paths)
                self.jobs.put(paths)
            return None
        self.images.move_to_end(paths)
        return self.images[paths].get(size)

    def portrait(self,label,paths,size=100):
        self.portraits[label]=(paths,size)
        label.configure(image="",text="◇")
        label.photo=None

    def poll(self):
        while not self.ready.empty():
            paths,im=self.ready.get_nowait()
            self.pending.discard(paths)
            self.images[paths]={n:ImageTk.PhotoImage(ImageOps.contain(im,(n,n),Image.Resampling.LANCZOS))
                                for n in (42,100) if im is not None}
            if len(self.images)>240:self.images.popitem(last=False)
        for label,(paths,size) in list(self.portraits.items()):
            if not label.winfo_exists():
                del self.portraits[label]
                continue
            photo=self.get(paths,size)
            if photo and label.photo is not photo:
                label.configure(image=photo,text="")
                label.photo=photo
        for tree,key,refs in self.views:
            if not tree.winfo_ismapped():continue
            visible=list(dict.fromkeys(tree.identify_row(y) for y in range(0,tree.winfo_height(),20)))
            for iid in set(refs)-set(visible):
                if tree.exists(iid):tree.item(iid,image=self.blank)
                del refs[iid]
            for i,iid in enumerate(visible):
                if not iid:continue
                photo=self.get(key(iid),42) or self.blank
                if refs.get(iid) is not photo or not tree.item(iid,"image"):
                    tree.item(iid,image=photo,tags=("odd",) if tree.index(iid)%2 else ())
                    refs[iid]=photo
        self.root.after(120,self.poll)
