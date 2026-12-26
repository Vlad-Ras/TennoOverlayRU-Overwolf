import sqlite3
import time
from contextlib import closing

class Ledger:
    def __init__(self,path):
        self.path=path
        path.parent.mkdir(parents=True,exist_ok=True)
        self.run("CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY,stamp REAL,title TEXT,qty INTEGER,total INTEGER)")
    def run(self,query,params=()):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(query,params).fetchall()
    def add(self,title,qty,total):
        if not title.strip() or not 1<=qty<=1000000 or not 1<=abs(total)<=100000000:
            raise ValueError("Введите предмет, количество и общую цену")
        self.run("INSERT INTO trades(stamp,title,qty,total) VALUES(?,?,?,?)",(time.time(),title.strip(),qty,total))
    def rows(self):
        return self.run("SELECT * FROM trades ORDER BY id DESC")
    def remove(self,key):
        self.run("DELETE FROM trades WHERE id=?",(key,))

def whisper(entry,offer,qty):
    side,user,rank,price,pack,stock,_=offer
    if not user or qty<1 or qty>stock or qty%pack:
        raise ValueError(f"Количество от 1 до {stock}, кратно {pack}")
    action="buy" if side=="sell" else "sell"
    level="" if rank is None else f" (rank {rank})"
    return f"/w {user} Hi! I want to {action} {qty}x {entry.en}{level} for {qty//pack*price} platinum total. (warframe.market)"
