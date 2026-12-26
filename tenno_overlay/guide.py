"""Join WFCD recipes and drop rows to market IDs without conflating parts and prints."""
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from html.parser import HTMLParser

from .catalog import CATEGORIES, _localized, _drops
from .net import fetch
from .recognition import normalize

FILES = [*CATEGORIES, "Components", "Arcanes", "Mods", "Resources", "Relics", "Archwing",
         "Gear", "Misc", "Fish", "Quests", "Railjack", "Skins", "Glyphs", "Sigils", "Honoria"]
LABELS = {**CATEGORIES, "Components":"Компоненты", "Arcanes":"Мистификаторы",
          "Mods":"Моды", "Resources":"Ресурсы", "Relics":"Реликвии", "Gear":"Снаряжение",
          "Archwing":"Арчвинги", "Misc":"Прочее", "Fish":"Рыба", "Quests":"Задания",
          "Railjack":"Рэйлджек", "Skins":"Облики", "Glyphs":"Глифы", "Sigils":"Сигилы",
          "Honoria":"Титулы"}
VENDORS = {
    "Brysko":"Задание «Тау» → основной чертёж. Заказы Форнакса: Lastbloom Lounge → нейрооптика, Manifold 90-BF → системы, Elder Rustgarden → каркас. Альтернатива — Takkatamma, Lastbloom Lounge.",
    "Arcane Pistoleer":"Реле → Арбитры Гексиса → Награды Арбитража · 10 эссенции Витуса",
    "Arcane Persistence":"Санктум Анатомика → La Cathédrale → Роут · 5 Maphica",
    "Cascadia Flare":"Зариман → Кавалеро · 5 500 репутации Неудержимых, ранг 2",
}
@dataclass
class Entry:
    name: str
    en: str
    kind: str
    key: str
    sources: list = field(default_factory=list)
    recipe: list = field(default_factory=list)
    market: object = None
    description: str = ""
    alias: str = ""
    image: str = ""

    def index(self):
        self.alias = normalize(f"{self.name} {self.en} {self.market.slug.replace('_',' ') if self.market else ''}")
        return self

    def wiki_url(self):
        name = self.en
        if self.kind == "Relics":
            name = " ".join(name.split()[:2])
        return "https://wiki.warframe.com/w/" + urllib.parse.quote(name.replace(" ","_"),safe="")

def load_guide(source, market, force=False):
    data, errors = {}, []
    with ThreadPoolExecutor(4) as pool:
        tasks = {pool.submit(source._fetch, k+".json", force=force):k for k in FILES+["i18n/ru"]}
        for job in as_completed(tasks):
            k = tasks[job]
            try:
                data[k] = job.result()
            except Exception:
                errors.append(k)
    try:
        items = market.items()
    except Exception:
        errors.append("Market")
        items = []
    return assemble(data, items), errors

def assemble(data, items):
    tr = data.get("i18n/ru", {})
    by_key, by_name, parts, origins = {}, {}, {}, {}
    for kind in FILES:
        for obj in data.get(kind, []):
            key, en = obj.get("uniqueName"), obj.get("name")
            if not key or not en:
                continue
            ru = _localized(tr,key,en)
            if kind == "Relics":
                state={"Intact":"Нетронутая","Exceptional":"Необычная","Flawless":"Безупречная","Radiant":"Сияющая"}.get(en.split()[-1],en.split()[-1])
                ru = f"{ru} · {state}"
            row = Entry(ru,en,kind,key,list(_drops(obj.get("drops"))))
            row.image = obj.get("imageName") or ""
            row.description = (tr.get(key) or {}).get("description") or obj.get("description") or ""
            if obj.get("vaulted"):
                row.sources.insert(0,"В хранилище Prime · проверьте актуальную ротацию")
            by_key[key] = row
            by_name.setdefault(normalize(en),[]).append(row)
            if obj.get("components"):
                parts[key] = obj["components"]
            if kind == "Relics":
                for reward in obj.get("rewards") or []:
                    item = reward.get("item") or {}
                    title = item.get("name")
                    if title and reward.get("chance") is not None:
                        origins.setdefault(normalize(title),[]).append(f"{en} · {reward['chance']}%")
                        row.sources.append(f"Награда → {title} · {reward['chance']}%")
    for parent, refs in parts.items():
        main = by_key[parent]
        for ref in refs:
            key = ref.get("uniqueName","")
            part = by_key.get(key)
            label = part.name if part else _localized(tr,key,key.split("/")[-1])
            main.recipe.append((label,ref.get("itemCount",1),key))
            if part and part.kind=="Components":
                if main.en.casefold() not in part.en.casefold():
                    part.en = main.en+" "+part.en
                    part.name = main.name+" · "+part.name
                    by_name.setdefault(normalize(part.en),[]).append(part)
                for src in part.sources:
                    main.sources.append(label+" → "+src)
    for it in items:
        row = by_key.get(it.game_ref)
        options = by_name.get(normalize(it.name_en),[])
        if not row and len(options)==1 and not it.game_ref:
            row = options[0]
        if it.set_root or not row or row.market:
            row = Entry(it.name_ru,it.name_en,"Наборы" if it.set_root else "Рынок",it.game_ref or "")
            by_key["market:"+it.slug] = row
        else:
            row.name, row.en = it.name_ru, it.name_en
        row.market = it
        if not any("Relic (" in line for line in row.sources):
            row.sources.extend(origins.get(normalize(it.name_en),[]))
    missions = {}
    for relic in data.get("Relics",[]):
        name = " ".join(relic.get("name","").split()[:2])
        if relic.get("drops"):
            missions.setdefault(name,set()).update(_drops(relic["drops"]))
    for row in by_key.values():
        paths = {}
        for line in row.sources:
            match = re.search(r"((?:Axi|Neo|Lith|Meso) [A-Z]+[0-9]+) ",line)
            if match and match[1] in missions:
                paths[match[1]] = missions[match[1]]
        for name,locations in sorted(paths.items()):
            row.sources.extend(f"Где взять {name} → {place}" for place in sorted(locations))
        if row.kind=="Relics":
            name = " ".join(row.en.split()[:2])
            row.sources.extend(sorted(missions.get(name,[])))
        if row.en in VENDORS:
            row.sources.insert(0,VENDORS[row.en])
        row.sources = list(dict.fromkeys(row.sources))
        row.index()
    return sorted(by_key.values(),key=lambda x:x.name.casefold())

def search(rows, query, kind="Все"):
    q = normalize(query.replace("_"," "))
    words = q.split()
    hits = [r for r in rows if (kind=="Все" or LABELS.get(r.kind,r.kind)==kind)
            and all(w in r.alias for w in words)]
    if q:
        hits.sort(key=lambda i:(q not in (normalize(i.name),normalize(i.en)), i.market is None,
                                not i.alias.startswith(q),len(i.name)))
    return hits

class Acquisition(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.skip = 0
        self.parts = []
    def handle_starttag(self, tag, attrs):
        if tag in ("h1","h2"):
            self.active = False
        if dict(attrs).get("id") in ("Acquisition","Obtaining","Drop_Locations"):
            self.active = True
        if tag in ("script","style","table","sup"):
            self.skip += 1
        if self.active and not self.skip:
            if tag in ("li","p","br","h3"):
                self.parts.append("\n")
            if tag=="img":
                alt = dict(attrs).get("alt") or ""
                if alt and "." not in alt:
                    self.parts.append(" "+alt+" ")
    def handle_endtag(self, tag):
        if tag in ("script","style","table","sup"):
            self.skip = max(0,self.skip-1)
    def handle_data(self, data):
        if self.active and not self.skip and data.strip() not in ("Acquisition","[","edit","|","]","edit source"):
            self.parts.append(data)
    def lines(self):
        lines = [" ".join(x.split()) for x in "".join(self.parts).splitlines()]
        return list(dict.fromkeys(x for x in lines if x and x not in ("Acquisition","[edit]","[edit source]")))

def wiki_info(row, directory):
    import hashlib
    url = row.wiki_url()
    path = directory/"wiki"/(hashlib.sha256(url.encode()).hexdigest()+".txt")
    if path.exists() and time.time()-path.stat().st_mtime < 86400:
        return path.read_text(encoding="utf8")
    page = fetch(urllib.request.Request(url,headers={"User-Agent":"TennoOverlayRU/0.12 (local Warframe companion)"}),12,html=True)
    parser = Acquisition()
    parser.feed(page)
    result = "\n".join(parser.lines())
    if not result:
        return "Раздел получения не найден. Откройте статью и проверьте название."
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(result,encoding="utf8")
    return result
