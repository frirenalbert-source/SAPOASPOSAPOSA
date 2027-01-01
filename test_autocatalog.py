import unittest
from unittest.mock import AsyncMock, patch
from autocatalog import Importer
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
