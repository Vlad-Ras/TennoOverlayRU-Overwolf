from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Iterable


@dataclass(frozen=True)
class Item:
    slug: str
    name_ru: str
    name_en: str
    ducats: int | None = None
    game_ref: str | None = None
    item_id: str | None = None
    set_root: bool = False
    set_parts: tuple[str, ...] = ()
    quantity_in_set: int = 1
    icon: str = ""


def normalize(text: str) -> str:
    text = text.casefold().replace("ё", "е").replace("й", "и")
    return re.sub(r"[^\w]+", " ", text, flags=re.UNICODE).strip()


def recognize_items(ocr_text: str, items: Iterable[Item], limit: int = 4) -> list[Item]:
    """Match full OCR lines or adjacent line pairs to known localized names.

    A high threshold prevents a common word in the chat/HUD being sold as a
    recognized reward. The user can edit the OCR text before a price lookup.
    """
    from collections import Counter
    lines = [normalize(line) for line in ocr_text.splitlines()[:100]]
    lines = [s for s in lines if 2 <= len(s) <= 100]
    candidates = [(i,1,x) for i,x in enumerate(lines)]
    candidates.extend((i,2,a+" "+b) for i,(a,b) in enumerate(zip(lines,lines[1:])))
    by_len = {}
    for item in items:
        for name in {normalize(item.name_ru),normalize(item.name_en)}:
            if len(name)>=5:
                by_len.setdefault(len(name),[]).append((name,item))
    found=[]
    for pos,span,line in candidates:
        n=len(line)
        if n<5:
            continue
        chars=Counter(line)
        for size in range(max(5,n-12),n+max(4,n//4)+1):
            for name,item in by_len.get(size,()):
                if name==line:
                    score=1.0
                elif " "+name+" " in " "+line+" " and span==1:
                    score=.94
                elif abs(n-size)<=max(3,size//5) and name[:2] in line and len(set(name)&chars.keys())>=3:
                    match=SequenceMatcher(None,name,line)
                    if match.quick_ratio()<.84:
                        continue
                    score=match.ratio()
                else:
                    continue
                if score>=.84:
                    found.append((score,size,pos,span,item))
    selected,used,slugs = [],set(),set()
    for score,size,pos,span,item in sorted(found,key=lambda r:(-r[0],-r[1],r[2])):
        occupied=set(range(pos,pos+span))
        if used & occupied or item.slug in slugs:
            continue
        used.update(occupied)
        slugs.add(item.slug)
        selected.append((pos,item))
    return [item for _,item in sorted(selected,key=lambda p:p[0])[:limit]]


def riven_stats(text):
    result={}
    for line in text.splitlines():
        m=re.search(r"([+−-])\s*(\d+(?:[.,]\d+)?)\s*(%?)\s*(.{3,})",line)
        if m:
            label=" ".join(m[4].split()).lower()
            result[(label,m[3])] = float(m[2].replace(",","."))*(1 if m[1]=="+" else -1)
    return result


def compare_rolls(text):
    rolls=re.split(r"(?m)^\s*---+\s*$",text,maxsplit=1)
    first=riven_stats(rolls[0])
    if not first:
        return riven_lines(text)+["Нужны строки вида +90% Урон"]
    if len(rolls)==1:
        return [f"{value:+g}{unit}  {name}" for (name,unit),value in first.items()]+["Для сравнения разделите два списка строкой ---"]
    second=riven_stats(rolls[1])
    if not second:
        return ["Вторая группа свойств не распознана."]
    lines=[]
    for key in dict.fromkeys([*first,*second]):
        left,right=first.get(key),second.get(key)
        name,unit=key
        fmt=lambda v:"—" if v is None else f"{v:+g}{unit}"
        lines.append(f"{name}: {fmt(left)} → {fmt(right)}")
    return lines


def riven_lines(ocr_text: str, limit: int = 9) -> list[str]:
    """Keep readable OCR lines for a riven, without fabricating a grade."""
    lines = [re.sub(r"\s+", " ", line).strip() for line in ocr_text.splitlines()]
    return [line for line in lines if len(line) >= 3][:limit]
