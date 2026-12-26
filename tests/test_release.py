import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tenno_overlay.guide import Acquisition, assemble, search
from tenno_overlay.market import Market
from tenno_overlay.recognition import Item
from tenno_overlay.trading import Ledger, whisper
from tenno_overlay.collection import Collection
from tenno_overlay.crafting import start_timer, tick_timers
from tenno_overlay.relics import RelicDrop, RelicName, RelicValue, ValuedDrop, squad_value
from tenno_overlay.sets import build_sets


class Release(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.c = Collection(self.folder/"c.json")

    def test_timer_survives_restart(self):
        start_timer(self.c, "x", 5, 10)
        saved = Collection(self.c.path)
        self.assertEqual(tick_timers(saved,309), [])
        self.assertEqual(tick_timers(saved,310), ["x"])
        self.assertFalse(saved.item("x").get("owned"))
        self.assertEqual(tick_timers(saved,311), [])

    def test_timer_cancel(self):
        start_timer(self.c, "x", 1, 0)
        self.c.set_item("x",owned=False,rank=None,mastered=False,foundry="none")
        self.assertNotIn("finish_at",self.c.item("x"))

    def test_market_rank(self):
        market = Market(self.folder)
        order = {"platinum":30,"perTrade":6,"quantity":18,"type":"sell","user":{"ingameName":"A","status":"ingame"}}
        with patch.object(market,"_request",return_value=[dict(order,rank=0),dict(order,rank=5),dict(order,rank=5,user={"status":"offline"})]) as req:
            rows=market.offers("abc",5)
            self.assertEqual(len(market.offers("abc",5,"all")),2)
            req.assert_called_once_with("/orders/item/abc")
            self.assertEqual(len(rows),1)
            item=type("Entry",(),{"en":"ABC"})
            self.assertIn("60 platinum",whisper(item,rows[0],12))
            for qty in (0,1,24):
                with self.assertRaises(ValueError):
                    whisper(item,rows[0],qty)

    def test_market_set_from_separate_response(self):
        market = Market(self.folder)
        rows=[{"id":"s","slug":"abc_set","tags":["set"],"setParts":["s","a"]},
              {"id":"a","slug":"part","quantityInSet":2,"gameRef":"a"}]
        for x in rows:
            x["i18n"]={"en":{"name":x["slug"]}}
        with patch.object(market,"_request",return_value={"items":rows}) as req:
            self.c.set_quantity("a",5)
            self.assertEqual(build_sets(market.members("abc_set"),self.c)[0].complete,2)
            market.members("abc_set")
            req.assert_called_once()

    def test_ledger(self):
        db=Ledger(self.folder/"ledger.db")
        db.add("A",2,-5)
        db.add("B",1,9)
        self.assertEqual(sum(r[-1] for r in db.rows()),4)
        db.remove(db.rows()[0][0])
        self.assertEqual(len(db.rows()),1)

    def test_vendors_and_alias(self):
        item=Item("arcane_pistoleer","Мистический Пистольер","Arcane Pistoleer",game_ref="key")
        rows=assemble({"Arcanes":[{"uniqueName":"key","name":item.name_en,
                                    "drops":[{"location":"Arbitrations","chance":5}]}]},[item])
        self.assertEqual(search(rows,"пистольер"),search(rows,"arcane_pistoleer"))
        self.assertIn("Витуса",rows[0].sources[0])
        self.assertIn("5%",rows[0].sources[1])

    def test_part_is_not_blueprint(self):
        rows=assemble({"Components":[{"uniqueName":"part","name":"Chassis"}],
                       "Warframes":[{"uniqueName":"ash","name":"Ash Prime","components":[{"uniqueName":"part"}]}]},
                      [Item("bp","Чертёж","Ash Prime Chassis Blueprint",game_ref="bp")])
        self.assertEqual(len(rows),3)
        self.assertFalse(next(x for x in rows if x.key=="part").market)

    def test_wiki(self):
        p=Acquisition()
        p.feed('<h2 id="Acquisition">Acquisition</h2><li>Trade</li><script>no</script><h2>Other</h2>')
        self.assertEqual(p.lines(),["Trade"])

    def test_expected_max(self):
        v=RelicValue(RelicName("Lith","A1"),"Intact",tuple(
            ValuedDrop(RelicDrop("a",50,""),bid,None,None) for bid in (2,10)))
        self.assertEqual(squad_value(v,1),6)
        self.assertEqual(squad_value(v,2),8)
        self.assertEqual(squad_value(v,4),9.5)

    def test_roll_comparison(self):
        from tenno_overlay.recognition import compare_rolls
        self.assertIn("урон: +8.5% → +10%", compare_rolls("+8,5% Урон\n---\n+10% Урон"))

    def test_ocr_no_duplicate_fragments(self):
        from tenno_overlay.recognition import recognize_items
        items=[Item("a","Эш Прайм","Ash Prime"),Item("b","Эш Прайм Каркас","Ash Prime Chassis")]
        self.assertEqual(recognize_items("Эш Прайм\nКаркас",items),[items[1]])

    def test_relic_sources(self):
        data={"Relics":[{"name":"Lith A1 Intact","uniqueName":"r",
                         "drops":[{"location":"Example","chance":1}],
                         "rewards":[{"item":{"name":"A Blueprint"},"chance":2}]}]}
        rows=assemble(data,[Item("a","Чертёж","A Blueprint")])
        r=search(rows,"A Blueprint")[0]
        self.assertTrue(any("Example" in s for s in r.sources))

    def test_overwolf_wrapper(self):
        from tenno_overlay.overwolf_sync import observed_inventory
        data={"category":"game_info","key":"inventory","valueLength":90,
              "value":{"Recipes":[{"ItemType":"Lotus/Recipe","ItemCount":2}]}}
        self.assertEqual(observed_inventory(data)[0],{"/Lotus/Recipe":2})
