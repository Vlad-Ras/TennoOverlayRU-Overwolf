import unittest
from tenno_overlay.hud import position
from tenno_overlay.visual import urls
from tenno_overlay.guide import assemble
from tenno_overlay.market import Market


class PresentationTests(unittest.TestCase):
    def test_positions(self):
        for bad in (None, {}, [5], ["200", 1], [True, 1]):
            self.assertEqual(position(bad,570,120,1280,720),(680,100))
        self.assertEqual(position([-15,800],570,120,1280,720),(0,600))
        self.assertEqual(position([20,50],570,120,1280,720),(20,50))

    def test_artwork(self):
        rows=assemble({"Warframes":[{"name":"Ash","uniqueName":"/Lotus/Ash",
                                     "imageName":"Ash.png"}]},[])
        self.assertTrue(urls(rows[0])[0].endswith("/Ash.png"))
        rows[0].image="../other.png"
        self.assertFalse(urls(rows[0]))

    def test_market_icon(self):
        items=Market.parse_items([{"slug":"ash_prime_set","i18n":{
            "en":{"name":"Ash Prime Set","icon":"items/images/en/ash.png"}}}])
        self.assertEqual(urls(assemble({},items)[0])[0],
                         "https://warframe.market/static/assets/items/images/en/ash.png")
