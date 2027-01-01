import json
import unittest
from decimal import Decimal
from unittest.mock import AsyncMock, patch
from autocatalog import Importer, card_key, listing
from fox import product
from shopdb import Shop, Invalid
from test_fox import FakeFox
from fazer import Fazer


class Imports(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.shop = Shop(":memory:", 1)
        self.addCleanup(self.shop.db.close)
        self.fox = FakeFox()
        self.cards = Fazer(None)
        self.fox.register("FazerCards", self.cards, {})
        self.imp = Importer(self.shop, self.fox, self.cards)
        sleep = patch("autocatalog.asyncio.sleep", new_callable=AsyncMock)
        sleep.start()
        self.addCleanup(sleep.stop)

    async def test_updates(self):
        async def sync():
            await self.imp.sync("FoxReload", self.imp.fox_rows)
        await sync()
        await sync()
        row, = self.shop.catalog(admin=True)
        self.assertEqual((row["price"], row["version"]), (92, 1))
        self.assertEqual(row["fox"], await self.fox.pricing(row["fox"]))
        self.assertNotIn("total", self.shop.catalog()[0]["fox"])
        self.assertEqual(self.fox.pays, 0)
        self.fox.raw["quantity"] = 0
        await sync()
        self.assertFalse(self.shop.catalog())
        self.fox.raw.update(price="120", quantity=2)
        await sync()
        row, = self.shop.catalog(admin=True)
        self.assertEqual((row["id"], row["price"], row["version"]), (1, 110, 3))
        self.shop.action(1, "save", dict(row, title="Manual"))
        await sync()
        row, = self.shop.catalog(admin=True)
        self.assertEqual(row["title"], "Manual")
        self.assertIsNone(row["imported"])

    def test_strict_identity(self):
        cfg = dict(currency="rub", deliveryType="code", mode="direct", qty=1)
        def key(title, kind="steam", **overrides):
            return card_key(dict(kind=kind,title=title,desc="Код"), dict(cfg, **overrides))
        for kind, a, b in [
            ("roblox","Roblox 205 Robux (Россия)", "Roblox (RU) · 205 Robux"),
            ("steam","Steam Wallet 10 USD (СНГ)", "Steam (CIS) · 10 USD"),
            ("ps","PlayStation Store 25 GBP (Великобритания)", "PlayStation (UK) · 25 GBP"),
            ("xbox","Xbox Gift Card 15 EUR (Ирландия)", "Xbox Gift Cards (IE) · 15 EUR"),
            ("apple","Apple Gift Card 50 EUR (Франция)", "Apple Gift Card (FR) · 50 EUR"),
        ]:
            self.assertTrue(key(a, kind))
            self.assertEqual(key(a, kind), key(b, kind))
        a = "Steam Wallet 10 USD (США)"
        for b in ["Steam (CIS) · 10 USD", "Steam (US) · 11 USD", "Steam (US) · 10 EUR",
                  "Steam (US) · 10 USD Deluxe", "Steam 10 USD", "Steam Game (US) · 10 USD"]:
            self.assertNotEqual(key(a), key(b))
        for changes in [dict(qty=2),dict(mode="stock"),dict(fields=["login"]),dict(deliveryType="direct_topup")]:
            self.assertIsNone(key(a, **changes))
        self.assertNotEqual(key("Apple Gift Card 50 USD (США)", "apple"),
                            key("App Store & iTunes (US) · 50 USD", "apple"))

    async def test_pair_checkout_and_recovery(self):
        self.fox.raw.update(name="Steam Wallet 1 USD (США)")
        sku = "fz|giftcards|steam|offer"
        card = dict(supplier=sku, name="Steam Wallet (US) · 1 USD", unit="1", currency="usd",
                    stock=10, minimum=1, maximum=5, fields=[], deliveryType="code", label="Подарочная карта")
        cards = {sku: listing("FazerCards", "steam", card, "10", Decimal("90"))}
        fox = {"product_test": listing("FoxReload", "steam", product(self.fox.raw), "10", None)}
        self.cards.products = AsyncMock(return_value=[card])
        self.cards.funded = AsyncMock(return_value=True)
        self.imp.publish("FazerCards", cards, True)
        self.shop.register(2,"buyer")
        self.shop.action(2,"favorite",dict(id=1))
        self.imp.publish("FoxReload", fox, True)
        row, = self.shop.catalog(admin=True)
        self.assertEqual(self.shop.state(2)["favorites"], [row["id"]])
        self.assertEqual((row["price"], row["fox"]["provider"]), (83, "FazerCards"))
        self.assertEqual(row["fox"], await self.fox.pricing(row["fox"], payable=True))
        self.imp.publish("FazerCards", cards, True)
        self.imp.publish("FoxReload", fox, True)
        self.assertEqual(self.shop.catalog(admin=True), [row])
        self.assertEqual(Importer(self.shop,self.fox,self.cards).pairs, 1)
        self.fox.raw["price"] = "80"
        self.assertEqual((await self.fox.pricing(row["fox"], payable=True))["provider"], "FoxReload")
        self.fox.balance = "0"
        with self.shop.db:
            self.shop.credit(2, 100, "test")
        buy = dict(self.shop.catalog()[0], request="test",note={})
        await self.fox.prepare(self.shop, 2, "buy", buy)
        self.shop.action(2, "buy", buy)
        job = json.loads(self.shop.one("SELECT config FROM fox_jobs")[0])
        self.assertEqual((job["provider"], job["sku"], job["fazerTotal"]), ("FazerCards",sku,"1.0000"))
        self.imp.publish("FoxReload", {}, False)
        self.assertEqual(self.imp.pairs, 1)
        self.imp.publish("FoxReload", {}, True)
        self.assertEqual(self.shop.state(2)["favorites"], [1])
        self.assertEqual(len(self.shop.catalog()), 1)
        self.imp.publish("FoxReload", fox, True)
        self.imp.publish("FazerCards", {}, True)
        self.assertEqual(self.shop.catalog(admin=True)[0]["fox"]["provider"], "FoxReload")
        self.assertEqual(len(self.shop.catalog()), 1)
        self.assertEqual(self.shop.one("SELECT supplier FROM orders")[0], sku)

    def test_legacy_fox_robux_card(self):
        sku = "fz|giftcards|ru|205"
        card = dict(supplier=sku, name="Roblox (RU) · 205 Robux", unit="2.50", currency="usd",
                    stock=10, minimum=1, maximum=5, fields=[], deliveryType="code", label="Подарочная карта")
        cards = {sku: listing("FazerCards", "roblox", card, "10", Decimal("80"))}
        cfg = dict(supplier="product_legacy", currency="rub", qty=1, rate="1.20", markup="10",
                   deliveryType="code", fields=[], total="250.0000", unit="250", price=230)
        self.shop.action(1, "save", dict(title="Roblox 205 Robux (Россия)", desc="Код", cat=4,
                         supplier=cfg["supplier"], kind="roblox", active=1, price=230, fox=cfg))
        self.imp.publish("FazerCards", cards, True)
        row, = self.shop.catalog(admin=True)
        self.assertEqual((row["id"], row["price"], row["fox"]["sku"]), (1, 184, sku))
        self.assertEqual(row["fox"]["mode"], "direct")
        self.imp.publish("FazerCards", {}, True)
        self.assertEqual(self.shop.catalog(admin=True)[0]["fox"], cfg)
        cfg.update(mode="stock", currency="usd", total="3.0000", unit="3", rate="0.015")
        with self.shop.db:
            self.shop.db.execute("UPDATE products SET fox=?,feed=NULL WHERE id=1", (json.dumps(cfg),))
        self.imp.publish("FazerCards", cards, True)
        row, = self.shop.catalog(admin=True)
        self.assertEqual((row["fox"]["mode"],row["fox"]["total"]), ("stock","2.5000"))

    def test_catalog_variety(self):
        for kind in ["roblox"]*30 + ["steam","ps","apple","xbox"]*2:
            self.shop.action(1, "save", dict(title=kind,desc="Card",kind=kind,cat=4,price=15,active=1))
        for admin in (True,False):
            rows = self.shop.catalog(admin=admin)
            self.assertEqual(len({r["kind"] for r in rows[:5]}), 5)
            self.assertEqual(len({r["id"] for r in rows}), 38)

    async def test_failure_and_config(self):
        await self.imp.sync("FoxReload", self.imp.fox_rows)
        self.fox.api = AsyncMock(side_effect=Invalid("unavailable"))
        await self.imp.sync("FoxReload", self.imp.fox_rows)
        self.assertTrue(self.imp.status["FoxReload"]["error"])
        self.assertTrue(self.shop.catalog())
        data = dict(brands=["apple"], markup="15")
        self.assertRaises(Invalid, self.imp.configure, 2, data)
        self.imp.configure(1, data)
        self.assertFalse(self.shop.catalog())
        self.assertEqual(Importer(self.shop, self.fox, self.cards).settings, data)
        self.assertEqual(self.shop.steam_settings()["markup"], "2")

    async def test_fazer(self):
        async def api(path, params=None):
            if path == "/steam-topup/rates":
                return dict(base="USD", rates={"RUB": "90"})
            if path == "/giftcards/cards":
                return dict(name="Xbox", category_id="abc", kind="gift_card", region="US",
                            offers=[dict(card_id="def", name="$10", price_usd="9.5", stock=2)])
            return dict(items=[dict(category_id="abc",name="Xbox US")], meta={"has_more":False})
        self.cards.api = api
        await self.imp.sync("FazerCards", self.imp.card_rows)
        row, = self.shop.catalog(admin=True)
        self.assertEqual(row["kind"], "xbox")
        self.assertEqual(row["price"], 784)
        self.assertEqual(row["fox"], await self.fox.pricing(row["fox"]))
        self.shop.register(2,"buyer")
        with self.shop.db:
            self.shop.credit(2, 784, "test")
        self.cards.funded = AsyncMock(return_value=True)
        data = dict(row, request="test")
        await self.fox.prepare(self.shop, 2, "buy", data)
        self.shop.action(2, "buy", data)
        self.assertEqual(self.shop.profit(1,0)["pending"], 1)
        self.shop.action(1,"resolve",dict(number=1,status="done",delivery="code"),automatic=True)
        self.assertEqual(self.shop.profit(1,0)["providers"]["FazerCards"]["profit"], 8580)
