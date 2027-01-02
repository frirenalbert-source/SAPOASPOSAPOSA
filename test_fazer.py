import unittest
from unittest.mock import AsyncMock, patch

import fazer
import fox
from shopdb import Shop, Invalid
from test_fox import FakeFox


class Integration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.shop = Shop(":memory:", 1)
        self.addCleanup(self.shop.db.close)
        self.shop.register(1, "owner")
        self.shop.register(2, "buyer")
        with self.shop.db:
            self.shop.credit(2, 500, "fixture")
        self.api = FakeFox()
        self.f = fazer.Fazer(None)
        self.f.api = AsyncMock(side_effect=self.service)
        self.api.register("FazerCards", self.f, {})
        self.balance = "100"
        self.card = dict(card_id="card", name="$1", price_usd="0.9500", stock=10,
                         min_order_quantity=1, max_order_quantity=5)
        self.order = dict(id="ord-12", kind="gift_card", status="processing")
        self.posts = []
        self.timeout = False
        self.sku = "fz|giftcards|steam|card"
        self.info = dict(supplier=self.sku, qty=1, deliveryType="code", fields=[],
                         currency="usd", rate="0.01", markup="0")

    async def service(self, path, *, params=None, body=None, idem=None):
        if path == "/me":
            return {"subscriptionActive": True}
        if path == "/giftcards":
            return dict(items=[dict(category_id="steam", name="Steam US")], meta={"has_more": False})
        if path == "/giftcards/cards":
            return dict(category_id="steam", kind="gift_card", name="Steam US", offers=[self.card])
        if path == "/gamekeys/keys":
            return dict(game_id="game", kind="game_key", GameName="Game", region="US",
                        platform="steam", keys=[dict(self.card, key_id="key")])
        if path == "/topups/offers":
            return dict(category_id="pubg", kind="topup", name="PUBG",
                        fields=[dict(key="player_id", type="text")],
                        offers=[dict(offer_id="60", name="60 UC", price_usd="1")])
        if path == "/balance":
            return dict(currency="USD", balance=self.balance)
        if path.endswith("/order"):
            self.posts.append((path, body, idem))
            if self.timeout:
                raise Invalid("timeout")
            return dict(order=self.order)
        if path == "/orders/ord-12":
            return dict(order=self.order)
        raise AssertionError(path)

    async def save(self, **opts):
        config = await self.api.pricing(dict(self.info, **opts))
        data = dict(title="Card", desc="test", kind="steam", cat=4, active=True,
                    price=config["price"], fox=config)
        await self.api.prepare(self.shop, 1, "save", data)
        self.shop.action(1, "save", data)
        self.buy = dict(id=1, version=1, price=data["price"], request="unique", note={})

    async def checkout(self):
        await self.api.prepare(self.shop, 2, "buy", self.buy)
        self.shop.action(2, "buy", self.buy)

    async def tick(self):
        await fox.advance(self.shop, self.api, self.shop.one("SELECT * FROM fox_jobs"))

    async def test_access_catalog_roles(self):
        for op in ("foxFazerCheck", "foxFazerSearch"):
            with self.assertRaises(Invalid):
                await self.api.prepare(self.shop, 2, op, {})
        self.assertFalse(self.f.api.called)
        self.assertTrue((await self.api.prepare(self.shop, 1, "foxFazerCheck", {}))["ok"])
        self.assertEqual((await self.f.search(dict(line="giftcards", query="steam")))["categories"][0]["id"], "steam")
        result = await self.f.search(dict(line="giftcards", category="steam"))
        self.assertEqual(result["products"][0]["supplier"], self.sku)
        self.assertRaises(Invalid, fazer.recipient_fields, [dict(key="password")])
        with self.assertRaises(Invalid):
            await self.f.offer(self.sku, "usd", 6)

    async def test_converted_cost_and_fee(self):
        cfg = dict(self.info, supplier="product_test", fazerSku=self.sku, currency="rub",
                   usdRub="100", fazerFee="2", rate="1")
        q = await self.api.pricing(cfg)
        self.assertEqual((q["provider"], q["total"], q["fazerTotal"]), ("FazerCards", "96.9000", "0.9500"))
        self.assertEqual((await self.api.pricing(dict(cfg, fazerFee="10")))["provider"], "FoxReload")
        self.balance = "0"
        self.assertEqual((await self.api.pricing(cfg, payable=True))["provider"], "FoxReload")
        with self.assertRaises(Invalid):
            await self.api.pricing(dict(cfg, usdRub="0"))

    async def test_timeout_and_delivery(self):
        await self.save()
        await self.checkout()
        self.timeout = True
        with self.assertRaises(Invalid):
            await self.tick()
        self.timeout = False
        await self.tick()
        self.assertEqual(self.posts[0], self.posts[1])
        self.assertEqual(self.posts[0][1], dict(category_id="steam", card_id="card", quantity=1))
        self.order.update(status="completed", cards=["ABC"])
        await self.tick()
        self.assertEqual(len(self.posts), 2)
        self.assertEqual(self.shop.state(2)["orders"][0]["delivery"], "ABC")
        self.assertEqual(self.shop.state(2)["balance"], 405)
        self.assertNotIn("fazerSku", self.shop.state(2)["products"][0]["fox"])

    async def test_balance_guard(self):
        await self.save()
        self.balance = "0.80"
        with self.assertRaises(Invalid):
            await self.checkout()
        self.assertEqual(self.shop.state(2)["balance"], 500)
        self.assertFalse(self.posts)

    async def test_price_change_before_submit(self):
        await self.save()
        await self.checkout()
        self.card["price_usd"] = "1.5"
        await self.tick()
        self.assertFalse(self.posts)
        self.assertEqual(self.shop.state(2)["balance"], 500)

    async def test_stock(self):
        await self.save(mode="stock")
        bill = await self.api.replenish(self.shop, dict(id=1, version=1, packs=2), False)
        await self.api.replenish(self.shop, bill, True)
        self.order.update(status="completed", cards=["A", "B"])
        await self.tick()
        self.assertEqual(self.shop.available(1), 2)
        self.assertEqual(self.posts[0][1]["quantity"], 2)

    async def test_topup(self):
        r = (await self.f.products("topups", "pubg"))[0]
        await self.save(**r)
        self.buy["note"] = {"player_id": "0023", "extra": "ignored"}
        await self.checkout()
        self.order.update(kind="topup", status="completed")
        await self.tick()
        self.assertEqual(self.posts[0][1], dict(category_id="pubg", offer_id="60", fields={"player_id": "0023"}))
        self.assertEqual(self.shop.state(2)["orders"][0]["status"], "done")

    async def test_game_key_and_mismatched_response(self):
        await self.save(supplier="fz|gamekeys|game|key")
        await self.checkout()
        self.order.update(kind="game_key", status="completed", keys=["KEY"], game_id="other")
        with self.assertRaises(Invalid):
            await self.tick()
        self.assertEqual(self.shop.state(2)["orders"][0]["status"], "pending")
        self.order.update(game_id="game")
        await self.tick()
        self.assertEqual(self.shop.state(2)["orders"][0]["delivery"], "KEY")
        self.assertEqual(len(self.posts), 1)

    async def test_refund(self):
        await self.save()
        await self.checkout()
        self.order["status"] = "refunded"
        await self.tick()
        self.assertEqual(self.shop.state(2)["balance"], 500)

    async def test_headers_and_error_redaction(self):
        from unittest.mock import MagicMock
        client = MagicMock()
        response = client.request.return_value.__aenter__.return_value
        response.status = 403
        response.read.return_value = b'{"ok":false,"error":"SECRET"}'
        with patch("fazer.key", return_value="SECRET"):
            with self.assertRaises(fazer.Rejected) as exc:
                await fazer.Fazer(client).api("/giftcards/order", body={}, idem="abc")
        self.assertNotIn("SECRET", str(exc.exception))
        kwargs = client.request.call_args.kwargs
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(kwargs["headers"]["Idempotency-Key"], "abc")
        self.assertEqual(kwargs["headers"]["X-API-Key"], "SECRET")
