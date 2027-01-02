import unittest
from unittest.mock import AsyncMock

import steam
from fox import Fox, advance
from shopdb import Shop, Invalid
from test_fox import FakeFox


class SteamFox(FakeFox):
    def __init__(self):
        super().__init__()
        self.send = AsyncMock(return_value={"login": "demo", "isValid": True})
        self.balance = "2000"
        self.items = [
            dict(id=sku, name="Steam", currency="rub", deliveryType="direct_topup",
                 requiredNoteFields=["login"], price=price, quantity=100000)
            for skus in steam.CHANNELS.values() for sku, price in zip(skus, ["1.1", "1"])
        ]

    async def api(self, path, currency="rub", params=None, body=None, post=False):
        if path == "/products/":
            assert params["categoryId"] == "steam-balance-top-up" and currency == "rub"
            return dict(items=self.items)
        if path == "/access/me/balances/":
            return [dict(currency="rub", available=self.balance)]
        result = await super().api(path, currency, params, body, post)
        if path == "/orders/order-test":
            item = self.latest["items"][0]
            result["items"][0].update(product={"id": item["itemId"]}, quantity=item["quantity"],
                                      note=item["note"])
        return result


class SteamTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.shop = Shop(":memory:", 1)
        self.addCleanup(self.shop.db.close)
        self.shop.register(2, "buyer")
        self.fox = SteamFox()
        self.api = steam.Steam(self.fox)
        self.data = dict(login="demo", wallet="RUB", amount=100)
        with self.shop.db:
            self.shop.credit(2, 200, "test")

    async def quote(self):
        return await self.api.handle(self.shop, 2, "steamQuote", self.data)

    async def buy(self, quote):
        await self.api.handle(self.shop, 2, "steamBuy", quote)

    async def tick(self):
        await advance(self.shop, self.fox, self.shop.one("SELECT * FROM fox_jobs"))

    async def test_purchase_replay_and_fulfillment(self):
        q = await self.quote()
        self.assertEqual(q["price"], 85)  # 100 RUB + 2% = 102 RUB = 85 XTR
        self.assertNotIn("sku", q)
        self.fox.send.assert_awaited_once_with("/steam/check-login", "rub", {"login":"demo"}, None, False)
        await self.buy(dict(q, price=1, wallet="USD", amount=10, login="other", provider="FazerCards"))
        await self.buy(q)
        self.assertEqual(self.shop.state(2)["balance"], 115)
        self.assertEqual(len(self.shop.state(2)["orders"]), 1)
        await self.tick()
        self.assertEqual(self.fox.latest["items"], [dict(itemId=steam.CHANNELS["RUB"][1],
                         quantity=100, totalPrice="100.0000", note={"login":"demo"})])
        await self.tick()
        self.fox.status, self.fox.data = "completed", []
        await self.tick()
        self.assertEqual(self.shop.state(2)["orders"][0]["status"], "done")
        self.assertEqual(self.fox.pays, 1)

    async def test_mismatch_prevents_payment(self):
        await self.buy(await self.quote())
        await self.tick()
        self.fox.latest["items"][0]["note"]["login"] = "other"
        with self.assertRaises(Invalid):
            await self.tick()
        self.assertFalse(self.fox.pays)

    async def test_invalid_query_and_login(self):
        for wallet, amount in [("EUR", 100), ("RUB", 99), ("UAH", 7751), ("KZT", 499), ("USD", 1.5)]:
            with self.assertRaises(Invalid):
                await self.api.quote(self.shop, 2, dict(self.data, wallet=wallet, amount=amount))
        self.fox.send.assert_not_awaited()
        self.fox.send.return_value["isValid"] = False
        with self.assertRaises(Invalid):
            await self.quote()
        self.assertFalse(self.api.quotes)

    async def test_all_wallets_and_primary_fallback(self):
        for currency, (minimum, maximum) in steam.LIMITS.items():
            service = steam.Steam(self.fox)
            q = await service.quote(self.shop, 2, dict(self.data, wallet=currency, amount=minimum))
            self.assertEqual(q["amount"], minimum)
            self.assertEqual(service.quotes[2][-1]["sku"], steam.CHANNELS[currency][1])
            self.fox.items = [r for r in self.fox.items if r["id"] != steam.CHANNELS[currency][1]]
            cfg = await service.price(currency, maximum, self.shop.steam_settings())
            self.assertEqual(cfg["sku"], steam.CHANNELS[currency][0])

    async def test_stale_price_foreign_quote_and_insufficient_funds(self):
        q = await self.quote()
        with self.assertRaises(Invalid):
            await self.api.buy(self.shop, 3, q)
        self.fox.balance = "99.99"
        with self.assertRaises(Invalid):
            await self.buy(q)
        self.fox.balance = "2000"
        self.fox.items[1]["price"] = "1.01"
        with self.assertRaises(Invalid):
            await self.buy(q)
        self.assertEqual(self.shop.state(2)["balance"], 200)
        self.assertIsNone(self.shop.one("SELECT 1 FROM fox_jobs"))

    async def test_settings_and_refund(self):
        settings = dict(enabled=False, markup="3")
        self.assertRaises(Invalid, steam.configure, self.shop, 2, settings)
        steam.configure(self.shop, 1, settings)
        with self.assertRaises(Invalid):
            await self.quote()
        steam.configure(self.shop, 1, dict(enabled=True, markup="2"))
        await self.buy(await self.quote())
        self.fox.reject = True
        await self.tick()
        self.assertEqual(self.shop.state(2)["balance"], 200)
        self.assertEqual(self.shop.state(2)["orders"][0]["status"], "cancelled")
