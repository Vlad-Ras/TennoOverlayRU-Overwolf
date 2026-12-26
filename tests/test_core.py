import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tenno_overlay.catalog import Equipment, Part, parse_catalog
from tenno_overlay.collection import Collection
from tenno_overlay.crafting import component_blueprint_key, foundry_action
from tenno_overlay.edition import load_edition
from tenno_overlay.inventory_import import Found, scan_text
from tenno_overlay.market import Market, MarketError, OrderPrices
from tenno_overlay.mastery import mastery_coverage, mastery_points, mastery_targets
from tenno_overlay.overwolf_sync import SnapshotReader, apply_inventory, observed_inventory
from tenno_overlay.recommendations import Reward, reward_lines
from tenno_overlay.relics import (RelicName, RelicSource, parse_relic_drops,
                                 parse_relic_names, summary_line, value_relic)
from tenno_overlay.recognition import Item, normalize, recognize_items
from tenno_overlay.sets import build_sets


class RecognitionTest(unittest.TestCase):
    def test_edition_configuration_and_manual_default(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(load_edition(root), "manual")
            (root / "edition.json").write_text('{"edition":"overwolf"}', encoding="utf-8")
            self.assertEqual(load_edition(root), "overwolf")
            (root / "edition.json").write_text('{"edition":"invalid"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_edition(root)

    def test_russian_ocr_and_false_positive(self):
        items = [
            Item("braton_prime_receiver", "Приёмник Братон Прайм", "Braton Prime Receiver", 45),
            Item("forma_blueprint", "Чертёж Формы", "Forma Blueprint"),
        ]
        text = "ВЫБЕРИТЕ НАГРАДУ\nПриемник Братон Прайм\nОткрыть чат"
        self.assertEqual([x.slug for x in recognize_items(text, items)], ["braton_prime_receiver"])
        self.assertEqual(normalize("ЁЖ ЙОД"), "еж иод")

    def test_reward_order_follows_ocr_screen_order(self):
        items = [Item("alpha", "Альфа Прайм", "Alpha Prime", 15),
                 Item("beta", "Бета Прайм", "Beta Prime", 45)]
        self.assertEqual([x.slug for x in recognize_items("Бета Прайм\nАльфа Прайм", items)],
                         ["beta", "alpha"])

    def test_market_cache_and_price(self):
        with tempfile.TemporaryDirectory() as directory:
            market = Market(Path(directory))
            calls = []
            def fake_request(path):
                calls.append(path)
                if path == "/items":
                    return [{"slug": "braton_prime_receiver", "ducats": 45,
                             "i18n": {"ru": {"name": "Приёмник Братон Прайм"},
                                      "en": {"name": "Braton Prime Receiver"}}}]
                return {"sell": [{"platinum": 18}, {"platinum": 16}],
                        "buy": [{"platinum": 10}, {"platinum": 12}]}
            with patch.object(market, "_request", side_effect=fake_request):
                self.assertEqual(market.items()[0].name_ru, "Приёмник Братон Прайм")
                self.assertEqual(market.best_sell_price("braton_prime_receiver"), 16)
                self.assertEqual(market.order_prices("braton_prime_receiver"), OrderPrices(12, 16))
            self.assertEqual(calls, ["/items", "/orders/item/braton_prime_receiver/top"])
            self.assertEqual(json.loads((Path(directory) / "items.json").read_text())[0]["slug"],
                             "braton_prime_receiver")

    def test_order_prices_use_per_item_values_and_ignore_invalid_orders(self):
        market = Market()
        orders = {"sell": [{"platinum": 30, "perTrade": 2}, {"platinum": True},
                           {"platinum": 18}],
                  "buy": [{"platinum": 24, "perTrade": 2}, {"platinum": 11},
                          {"platinum": 200, "perTrade": 0}]}
        with patch.object(market, "_request", return_value=orders):
            self.assertEqual(market.order_prices("any"), OrderPrices(12, 15))

    def test_reward_recommendations_use_buy_orders_not_asking_prices(self):
        a = Item("a", "Альфа Прайм", "Alpha Prime", 15)
        b = Item("b", "Бета Прайм", "Beta Prime", 45)
        lines = reward_lines([Reward(a, OrderPrices(30, 100)),
                              Reward(b, OrderPrices(12, 20))])
        self.assertIn("По скупке: Альфа Прайм (30 пл.)", lines)
        self.assertIn("По дукатам: Бета Прайм (45)", lines)

    def test_local_collection_persists_owned_and_mastered_independently(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "collection.json"
            store = Collection(path)
            store.set_item("/Lotus/Frame", owned=False, rank=None, mastered=True)
            store.set_quantity("/Lotus/Part", 2)
            restored = Collection(path)
            self.assertFalse(restored.item("/Lotus/Frame")["owned"])
            self.assertTrue(restored.item("/Lotus/Frame")["mastered"])
            self.assertEqual(restored.quantity("/Lotus/Part"), 2)

    def test_highest_rank_survives_forma_sale_and_legacy_collection(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "collection.json"
            path.write_text(json.dumps({"version": 1, "items": {
                "legacy": {"owned": True, "rank": 23, "mastered": False}}, "parts": {}}))
            store = Collection(path)
            store.set_item("legacy", owned=True, rank=0, mastered=False)
            self.assertEqual(store.item("legacy")["highest_rank"], 23)
            store.set_item("legacy", owned=True, rank=31, mastered=False)
            store.set_item("legacy", owned=False, rank=None, mastered=False)
            self.assertEqual(Collection(path).item("legacy")["highest_rank"], 31)
            # A manually corrected observation may be lowered, but never below current rank.
            store.set_item("legacy", owned=True, rank=20, mastered=False, highest_rank=30)
            self.assertEqual(store.item("legacy")["highest_rank"], 30)
            with self.assertRaisesRegex(ValueError, "выше наибольшего"):
                store.set_item("legacy", owned=True, rank=30, mastered=False, highest_rank=29)
            self.assertEqual(Collection(path).item("legacy")["highest_rank"], 30)

    def test_catalog_resolves_crafting_parts_and_russian_names(self):
        raw = {"Warframes": [{"uniqueName": "/Lotus/Ash", "name": "Ash",
                               "components": [{"uniqueName": "/Lotus/Chassis", "itemCount": 1}]}]}
        components = [{"uniqueName": "/Lotus/Chassis", "name": "Chassis",
                       "drops": [{"location": "Venus/Fossa", "chance": 20.0}]}]
        translations = {"/Lotus/Ash": {"name": "Эш"},
                        "/Lotus/Chassis": {"name": "Каркас"}}
        items = parse_catalog(raw, components, translations)
        self.assertEqual(items[0].name, "Эш")
        self.assertEqual(items[0].parts[0].name, "Каркас")
        self.assertIn("Venus/Fossa", items[0].parts[0].drops[0])

    def test_catalog_max_rank_and_modular_mastery_rules(self):
        data = {
            "Secondary": [{"uniqueName": "/Lotus/KuvaNukor", "name": "Kuva Nukor",
                           "maxLevelCap": 40},
                          {"uniqueName": "/Lotus/Regular", "name": "Regular"}],
            "Melee": [{"uniqueName": "/Lotus/Weapons/Ostron/Melee/ModularMelee01/Tip/TipOne",
                       "name": "Balla"}],
            "Pets": [{"uniqueName": "/Lotus/Types/Friendly/Pets/MoaPets/MoaPetParts/MoaPetHeadOloro",
                      "name": "Oloro Moa"},
                     {"uniqueName": "/Lotus/Types/Friendly/Pets/ZanukaPets/ZanukaPetParts/ZanukaPetPartHeadB",
                      "name": "Bhaira Hound"},
                     {"uniqueName": "/Lotus/Types/Friendly/Pets/CreaturePets/ArmoredInfestedCatbrowPetPowerSuit",
                      "name": "Panzer Vulpaphyla"},
                     {"uniqueName": "/Lotus/Kavat", "name": "Smeeta Kavat"}],
        }
        catalog = {item.name_en: item for item in parse_catalog(data, [], {})}
        self.assertEqual(catalog["Kuva Nukor"].max_rank, 40)
        self.assertEqual(catalog["Regular"].max_rank, 30)
        for name in ("Balla", "Oloro Moa", "Bhaira Hound", "Panzer Vulpaphyla"):
            self.assertTrue(catalog[name].needs_mastery_rank)
        self.assertFalse(catalog["Smeeta Kavat"].needs_mastery_rank)

    def test_mastery_points_use_history_and_verified_gilded_rank(self):
        frame = Equipment("frame", "Фрейм", "Frame", "Фреймы", ())
        kuva = Equipment("kuva", "Кува", "Kuva", "Вторичное оружие", (), max_rank=40)
        moa = Equipment("moa", "MOA", "MOA", "Питомцы", (), needs_mastery_rank=True)
        with tempfile.TemporaryDirectory() as directory:
            store = Collection(Path(directory) / "collection.json")
            store.set_item(frame.key, owned=False, rank=0, highest_rank=30, mastered=True)
            store.set_item(kuva.key, owned=True, rank=30, mastered=True)
            store.set_item(moa.key, owned=True, rank=30, mastered=False)
            self.assertEqual(mastery_points(frame, store.item(frame.key)), (6000, 0))
            self.assertEqual(mastery_points(kuva, store.item(kuva.key)), (3000, 1000))
            self.assertEqual(mastery_points(moa, store.item(moa.key)), (None, None))
            self.assertEqual(mastery_coverage([frame, kuva, moa], store), (9000, 1000, 2, 1))
            self.assertEqual(mastery_targets([kuva], store)[0].action, "Проверить ранг")
            self.assertEqual(mastery_targets([frame], store), [])
            store.set_item(moa.key, owned=True, rank=20, highest_rank=30,
                           mastery_rank=20, mastered=False)
            self.assertEqual(mastery_points(moa, store.item(moa.key)), (4000, 2000))
            store.set_item(moa.key, owned=False, rank=None, mastered=False)
            self.assertEqual(Collection(store.path).item(moa.key)["mastery_rank"], 20)
            with self.assertRaisesRegex(ValueError, "Подтверждённый ранг"):
                store.set_item(moa.key, owned=True, rank=10, highest_rank=10,
                               mastery_rank=20, mastered=False)
            store.set_item(moa.key, owned=True, rank=0, highest_rank=30,
                           mastery_rank=30, mastered=False)
            self.assertEqual(mastery_targets([moa], store)[0].action, "Отметить прокачку")

    def test_relic_probabilities_and_valuation(self):
        self.assertEqual(parse_relic_names("Лит А1\nNeo C12"),
                         [RelicName("Lith", "A1"), RelicName("Neo", "C12")])
        raw = {"rewards": {"Intact": [
            {"itemName": "Alpha Prime Blueprint", "chance": 70, "rarity": "Common"},
            {"itemName": "Beta Prime Chassis", "chance": 30, "rarity": "Rare"}],
            "Radiant": [{"itemName": "Beta Prime Chassis", "chance": 100, "rarity": "Rare"}]}}
        self.assertEqual(parse_relic_drops(raw, "Radiant")[0].chance, 100)
        market = Market()
        items = [Item("alpha", "Альфа", "Alpha Prime Blueprint", 15),
                 Item("beta", "Бета", "Beta Prime Chassis", 45)]
        with patch.object(RelicSource, "load", return_value=parse_relic_drops(raw, "Intact")):
            with patch.object(market, "items", return_value=items), patch.object(
                    market, "order_prices", side_effect=[OrderPrices(10, 12), OrderPrices(50, 70)]):
                value = value_relic(RelicName("Lith", "A1"), "Intact",
                                    RelicSource(Path("unused")), market)
        self.assertAlmostEqual(value.expected_buy, 22.0)
        self.assertAlmostEqual(value.expected_ducats, 24.0)
        self.assertEqual(value.price_coverage, 100.0)
        self.assertIn("22.0 пл.", summary_line(value))
        self.assertIn("24.0 дукатов при сдаче награды", summary_line(value))
        self.assertNotIn("за открытие", summary_line(value))

    def test_unknown_ducats_do_not_appear_as_certain_zero(self):
        from tenno_overlay.relics import RelicDrop, RelicValue, ValuedDrop
        value = RelicValue(RelicName("Meso", "A1"), "Intact", (
            ValuedDrop(RelicDrop("Prime Blueprint", 75, "Common"), 10, 11, 15),
            ValuedDrop(RelicDrop("Forma Blueprint", 25, "Rare"), None, None, None),
        ))
        self.assertEqual(value.ducat_coverage, 75)
        self.assertIn("от 11.2 дукатов при сдаче награды", summary_line(value))
        self.assertIn("данные для 75% шанса", summary_line(value))

    def test_scan_only_imports_unique_lines_and_preserves_mastery(self):
        frames = [Equipment("ash", "Эш", "Ash", "Фреймы", (Part("ash_body", "Каркас", 1),)),
                  Equipment("frost", "Фрост", "Frost", "Фреймы", (Part("frost_body", "Каркас", 1),))]
        found, unknown = scan_text("Эш\nЭш Каркас ×2\nКаркас x3\nФрост", frames)
        self.assertEqual({f.key for f in found}, {"ash", "frost", "ash_body"})
        self.assertEqual(len(unknown), 1)
        with tempfile.TemporaryDirectory() as directory:
            store = Collection(Path(directory) / "collection.json")
            store.set_item("ash", owned=False, rank=None, mastered=True)
            store.set_quantity("ash_body", 4)
            store.apply_scan(found)
            self.assertTrue(store.item("ash")["mastered"])
            self.assertTrue(store.item("ash")["owned"])
            self.assertEqual(store.quantity("ash_body"), 4)
            self.assertTrue(store.undo_last_scan())
            self.assertFalse(store.item("ash")["owned"])
            self.assertTrue(store.item("ash")["mastered"])

    def test_cached_catalog_survives_network_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "items.json"
            cache.write_text('[{"slug":"x","i18n":{"ru":{"name":"Тест"}}}]', encoding="utf-8")
            market = Market(Path(directory))
            with patch.object(market, "_request", side_effect=MarketError("offline")):
                self.assertEqual(market.items()[0].name_ru, "Тест")

    def test_market_set_members_and_required_quantities(self):
        with tempfile.TemporaryDirectory() as directory:
            market = Market(Path(directory))
            raw = [{"id": "root", "slug": "dual_set", "gameRef": "set", "setRoot": True,
                    "setParts": ["a", "b"], "i18n": {"ru": {"name": "Парный набор"}}},
                   {"id": "a", "slug": "blade", "gameRef": "blade", "quantityInSet": 2,
                    "i18n": {"ru": {"name": "Клинок"}}},
                   {"id": "b", "slug": "handle", "gameRef": "handle",
                    "i18n": {"ru": {"name": "Рукоять"}}}]
            with patch.object(market, "_request", return_value=raw):
                items = market.items()
            store = Collection(Path(directory) / "collection.json")
            store.set_quantity("blade", 5)
            store.set_quantity("handle", 2)
            status, = build_sets(items, store)
            self.assertEqual(status.complete, 2)
            self.assertEqual(status.missing, 0)
            store.set_quantity("handle", 0)
            status, = build_sets(items, store)
            self.assertEqual(status.complete, 0)
            self.assertEqual(status.missing, 1)
            self.assertEqual(len(build_sets(items[:-1], store)), 0)

    def test_mastery_helper_keeps_owned_and_mastered_independent(self):
        equipment = [Equipment("a", "А", "A", "Фреймы", (Part("part", "Каркас", 1),)),
                     Equipment("b", "Б", "B", "Фреймы", ()),
                     Equipment("c", "В", "C", "Фреймы", (Part("other", "Система", 2),)),
                     Equipment("d", "Г", "D", "Фреймы", ())]
        with tempfile.TemporaryDirectory() as directory:
            store = Collection(Path(directory) / "collection.json")
            store.set_item("a", owned=False, rank=None, mastered=True)
            store.set_item("b", owned=True, rank=17, mastered=False)
            store.set_quantity("other", 2)
            targets = mastery_targets(equipment, store)
            self.assertEqual([(t.equipment.key, t.action) for t in targets],
                             [("b", "Прокачать"), ("c", "Проверить сборку"), ("d", "Добыть")])
            self.assertEqual(targets[0].rank, 17)
            self.assertEqual(targets[0].highest_rank, 17)

    def test_frame_blueprints_built_components_and_foundry_are_distinct(self):
        raw = {"Warframes": [{"uniqueName": "/Lotus/Frame", "name": "Frame",
                               "buildTime": 259200, "components": [
                                   {"uniqueName": "/Lotus/Recipes/FrameBlueprint"},
                                   {"uniqueName": "/Lotus/Recipes/FrameChassisComponent"}]}]}
        parts = [{"uniqueName": "/Lotus/Recipes/FrameBlueprint", "name": "Blueprint"},
                 {"uniqueName": "/Lotus/Recipes/FrameChassisComponent", "name": "Chassis"}]
        frame, = parse_catalog(raw, parts, {})
        main, chassis = frame.parts
        self.assertEqual((main.role, chassis.role), ("main_blueprint", "crafted_component"))
        self.assertEqual(frame.build_time_seconds, 259200)
        with tempfile.TemporaryDirectory() as directory:
            store = Collection(Path(directory) / "collection.json")
            found, _ = scan_text("Frame Chassis Blueprint", [frame])
            self.assertEqual([(f.kind, f.key) for f in found],
                             [("Чертёж детали", component_blueprint_key(chassis))])
            store.apply_scan(found)
            store.set_quantity(main.key, 1)
            self.assertEqual(foundry_action(frame, store)[0], "Добыть")
            store.set_quantity(chassis.key, 1)
            self.assertEqual(foundry_action(frame, store)[0], "Проверить сборку")
            store.set_item(frame.key, owned=False, rank=None, mastered=False, foundry="building")
            self.assertEqual(foundry_action(frame, store)[0], "Дождаться")
            store.set_item(frame.key, owned=False, rank=None, mastered=False, foundry="ready")
            self.assertEqual(foundry_action(frame, store)[0], "Забрать")
            store.set_item(frame.key, owned=True, rank=0, mastered=False)
            self.assertEqual(foundry_action(frame, store)[0], "Прокачать")
            self.assertEqual(store.item(frame.key)["foundry"], "none")

    def test_overwolf_explicit_counts_can_decrease_without_erasing_missing_items(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Collection(Path(directory) / "collection.json")
            store.set_quantity("/Lotus/Part", 7)
            store.set_quantity("/Lotus/Absent", 3)
            store.set_item("/Lotus/Frame", owned=False, rank=30, mastered=True)
            snapshot = {"MiscItems": [{"ItemType": "Lotus/Part", "ItemCount": 2},
                                      {"ItemType": "Lotus/Blueprint", "ItemCount": 0}],
                        "Warframes": [{"ItemType": "Lotus/Frame", "XP": 900000}]}
            equipment = [Equipment("/Lotus/Frame", "Фрейм", "Frame", "Фреймы", ())]
            result = apply_inventory(store, snapshot, equipment)
            self.assertEqual(result.quantities_changed, 1)
            self.assertEqual(store.quantity("/Lotus/Part"), 2)
            self.assertEqual(store.quantity("/Lotus/Absent"), 3)
            self.assertTrue(store.item("/Lotus/Frame")["owned"])
            self.assertTrue(store.item("/Lotus/Frame")["mastered"])
            self.assertEqual(store.item("/Lotus/Frame")["rank"], 30)

    def test_overwolf_snapshot_reader_ignores_repeated_and_invalid_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "overwolf-snapshot.json"
            reader = SnapshotReader(path)
            self.assertIsNone(reader.read_new())
            path.write_text('{"version":1,"inventory":{"MiscItems":[')
            with self.assertRaises(ValueError):
                reader.read_new()
            path.write_text(json.dumps({"version": 1, "inventory": json.dumps({
                "Recipes": [{"ItemType": "Lotus/A", "ItemCount": 4}]})}))
            snapshot = reader.read_new()
            self.assertEqual(observed_inventory(snapshot)[0]["/Lotus/A"], 4)
            self.assertEqual(observed_inventory({"value": json.dumps(snapshot)})[0]["/Lotus/A"], 4)
            self.assertIsNone(reader.read_new())

    def test_overwolf_equipment_counts_are_ownership_not_parts(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Collection(Path(directory) / "collection.json")
            frame = "/Lotus/Frame"
            weapon = "/Lotus/Weapon"
            store.set_item(frame, owned=True, rank=30, mastered=True, favorite=True)
            store.set_quantity(weapon, 1)  # Older pre-catalog sync saved it as a part.
            snapshot = {"InventoryJson": json.dumps({"Warframes": [
                {"ItemType": frame, "ItemCount": 0},
                {"ItemType": weapon, "ItemCount": 1}],
                "Recipes": [{"ItemType": "/Lotus/Blueprint", "ItemCount": 3}]})}
            gear = [Equipment(frame, "Фрейм", "Frame", "Фреймы", ()),
                    Equipment(weapon, "Оружие", "Weapon", "Основное оружие", ())]
            result = apply_inventory(store, snapshot, gear)
            self.assertEqual((result.owned_marked, result.owned_cleared), (1, 1))
            self.assertEqual(store.quantity(weapon), 0)
            self.assertEqual(store.quantity("/Lotus/Blueprint"), 3)
            self.assertFalse(store.item(frame)["owned"])
            self.assertTrue(store.item(frame)["mastered"])
            self.assertTrue(store.item(frame)["favorite"])
            self.assertTrue(store.item(weapon)["owned"])
            self.assertEqual(Collection(store.path).item(frame)["rank"], 30)


if __name__ == "__main__":
    unittest.main()
