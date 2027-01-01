import unittest
from unittest.mock import patch
from shopdb import Shop,Invalid
from fox import Fox,advance,RemoteError,product,quote,note_for

class FakeFox(Fox):
    def __init__(self):
        super().__init__(None)
        self.raw=dict(id="product_test",deliveryType="code",name="Steam sample",
            price="100.00",currency="rub",quantity=20)
        self.calls=[]
        self.latest=None
        self.timeout=False
        self.reject=False
        self.status="active"
        self.data=["TEST-CODE"]
        self.pays=0

    async def api(self,path,currency="rub",params=None,body=None,post=False):
        self.calls.append(path)
        if path=="/access/me":
            return {"id":"fake"}
        if path=="/access/me/balances/":
            return [dict(currency=currency, available=getattr(self, "balance", "1000000"))]
        if path=="/products/search":
            return [self.raw]
        if path=="/products/product_test":
            return self.raw
        if path=="/orders/" and post:
            self.latest=body
            if self.reject:
                raise RemoteError(400,"OFFER_PRICE_NOT_MATCHED")
            if self.timeout:
                raise RemoteError(0)
            return {"id":"order-test"}
        if path=="/orders/":
            assert params["idempotencyKey"]==self.latest["idempotencyKey"]
            return {"items":[{"id":"order-test","idempotencyKey":params["idempotencyKey"]}]}
        if path=="/orders/order-test/pay":
            assert post
            self.pays+=1
            return {"id":"payment"}
        if path=="/orders/order-test":
            return dict(id="order-test",status=self.status,price="100",currency="rub",isMock=False,
              idempotencyKey=self.latest["idempotencyKey"],paymentProvider=None,
              items=[dict(product={"id":"product_test"},quantity=1,fulfillmentStatus=self.status,
                          externalData=self.data if self.status=="completed" else [])])
        raise AssertionError(path)


class Fulfillment(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fox=FakeFox()
        self.s=Shop(":memory:",1)
        self.addCleanup(self.s.db.close)
        self.s.register(1,"owner")
        self.s.register(2,"buyer")
        with self.s.db:
            self.s.credit(2,200,"fixture")
        cfg=await self.fox.pricing(dict(product(self.fox.raw),qty=1,rate="1.25",markup="20"))
        self.p=dict(fox=cfg,price=96,title="Sample",desc="Steam",active=True,kind="steam",cat=4)
        await self.fox.prepare(self.s,1,"save",self.p)
        self.s.action(1,"save",self.p)
        self.buy=dict(id=1,version=1,request="test-request",price=96,note={})

    async def buy_one(self):
        await self.fox.prepare(self.s,2,"buy",self.buy)
        self.s.action(2,"buy",self.buy)
        self.s.action(2,"buy",self.buy)
        self.assertEqual(self.s.state(2)["balance"],104)

    async def tick(self):
        job=self.s.one("SELECT * FROM fox_jobs WHERE phase!='closed'")
        if job:
            await advance(self.s,self.fox,job)

    async def test_complete(self):
        await self.buy_one()
        await self.tick()
        self.assertEqual(self.fox.latest["items"],[dict(itemId="product_test",quantity=1,totalPrice="100.0000")])
        self.assertRaises(Invalid,self.s.action,1,"resolve",dict(number=1,status="cancelled"))
        await self.tick()
        await self.tick()
        self.assertEqual(self.fox.pays,1)
        self.fox.status="completed"
        await self.tick()
        await self.tick()
        self.assertEqual(self.s.state(2)["orders"][0]["delivery"],"TEST-CODE")
        self.assertEqual(self.s.state(1)["balance"],0)
        self.assertNotIn("unit",self.s.state(2)["products"][0]["fox"])

    async def test_timeout(self):
        await self.buy_one()
        self.fox.timeout=True
        with self.assertRaises(RemoteError):
            await self.tick()
        await self.tick()
        await self.tick()
        self.assertEqual(self.fox.pays,1)
        self.fox.status="failed"
        await self.tick()
        self.assertEqual(self.s.state(2)["balance"],200)

    async def test_changed_price(self):
        self.fox.raw["price"]="120.01"
        with self.assertRaises(Invalid):
            await self.buy_one()
        state=self.s.state(2)
        self.assertEqual(state["products"][0]["price"],116)
        self.assertEqual(state["balance"],200)
        self.assertFalse(state["orders"])

    async def test_rejected(self):
        await self.buy_one()
        self.fox.reject=True
        await self.tick()
        await self.tick()
        self.assertEqual(self.s.state(2)["balance"],200)
        self.assertEqual(self.s.state(2)["orders"][0]["status"],"cancelled")

    async def test_unknown_completion(self):
        await self.buy_one()
        await self.tick()
        self.fox.status="completed"
        self.fox.data=[]
        with self.assertRaises(Invalid):
            await self.tick()
        self.assertEqual(self.s.state(2)["orders"][0]["status"],"pending")

    async def test_roles(self):
        for op in ("foxCheck","foxSearch","foxQuote","foxRetry","save"):
            with self.assertRaises(Invalid):
                await self.fox.prepare(self.s,2,op,{})
        self.assertEqual(quote("1.23456",1,"1","0"),("1.2346",2))
        self.assertRaises(Invalid,quote,10,1,"0",20)
        self.assertRaises(Invalid,product,dict(self.fox.raw,deliveryType="login_topup"))
        fields=product(dict(self.fox.raw,deliveryType="direct_topup",requiredNoteFields=["player_id"],
            noteFieldTypes={"player_id":"integer"}))["fields"]
        self.assertEqual(note_for(fields,{"player_id":"123","extra":"unwanted"}),{"player_id":123})

    async def stock_quote(self,packs=1):
        self.p["fox"]["mode"]="stock"
        self.p.update(id=1,version=1)
        await self.fox.prepare(self.s,1,"save",self.p)
        self.s.action(1,"save",self.p)
        self.buy["version"]=2
        return await self.fox.prepare(self.s,1,"foxStockQuote",dict(id=1,version=2,packs=packs))

    async def test_stock_then_direct(self):
        bill=await self.stock_quote()
        self.assertFalse(self.s.stock_job(1))
        for _ in range(2):
            await self.fox.prepare(self.s,1,"foxStockBuy",bill)
        await self.tick()
        await self.tick()
        self.fox.status="completed"
        await self.tick()
        self.assertEqual(self.fox.pays,1)
        self.assertEqual(self.s.available(1),1)
        self.assertFalse(self.s.state(1)["allOrders"])
        self.assertNotIn("available",self.s.state(2)["products"][0])
        self.assertNotIn("TEST-CODE",str(self.s.state(1)))
        self.fox.calls.clear()
        await self.buy_one()
        self.assertFalse(self.fox.calls)
        self.assertEqual(self.s.available(1),0)
        self.assertEqual(self.s.state(2)["orders"][0]["delivery"],"TEST-CODE")
        self.assertEqual(self.s.state(1)["balance"],0)
        self.buy["request"]="next"
        await self.fox.prepare(self.s,2,"buy",self.buy)
        self.s.action(2,"buy",self.buy)
        self.assertEqual(self.s.state(2)["balance"],8)
        self.assertEqual(self.s.state(2)["orders"][0]["status"],"pending")
        self.assertEqual(self.fox.calls,["/products/product_test"])
        self.assertEqual(self.s.one("SELECT count(*) FROM fox_jobs WHERE phase='queued'")[0],1)

    async def test_stock_guard(self):
        bill=await self.stock_quote(2)
        self.assertEqual(bill["total"],"200.0000")
        for action in ("foxStockQuote","foxStockBuy"):
            with self.assertRaises(Invalid):
                await self.fox.prepare(self.s,2,action,bill)
        self.fox.raw["price"]="101"
        with self.assertRaises(Invalid):
            await self.fox.prepare(self.s,1,"foxStockBuy",bill)
        self.assertFalse(self.s.stock_job(1))
        self.fox.raw["price"]="100"
        await self.fox.prepare(self.s,1,"foxStockBuy",bill)
        with self.assertRaises(Invalid):
            await self.fox.prepare(self.s,1,"foxStockBuy",dict(bill,request="another"))
        n=self.s.stock_job(1)["number"]
        from fox import finish
        for codes in [["a"],["a","a"]]:
            with self.assertRaises(Invalid):
                finish(self.s,n,"done",codes)
            self.assertEqual(self.s.available(1),0)
        finish(self.s,n,"done",["a","b"])
        self.assertEqual(self.s.available(1),2)
        self.assertEqual(self.s.profit(1, 7)["cost"], 0)
        self.s.register(3,"other")
        with self.s.db:
            self.s.credit(3,100,"test")
        await self.buy_one()
        await self.fox.prepare(self.s,3,"buy",self.buy)
        self.s.action(3,"buy",self.buy)
        self.assertEqual(self.s.state(2)["orders"][0]["delivery"],"a")
        self.assertEqual(self.s.state(3)["orders"][0]["delivery"],"b")
        self.assertEqual(self.s.profit(1, 7)["cost"], 20000)
        self.assertEqual(self.s.available(1),0)

    async def test_stock_refusal(self):
        bill=await self.stock_quote()
        await self.fox.prepare(self.s,1,"foxStockBuy",bill)
        self.fox.reject=True
        await self.tick()
        self.assertEqual(self.s.stock_job(1)["status"],"cancelled")
        self.assertEqual(self.s.available(1),0)
        self.assertFalse(self.s.state(1)["payments"])

    async def test_read_retry_only(self):
        from unittest.mock import AsyncMock
        api=Fox(None)
        api.send=AsyncMock(side_effect=[RemoteError(503),RemoteError(0),{"ok":1}])
        with patch("fox.asyncio.sleep",new_callable=AsyncMock):
            self.assertEqual(await api.api("/access/me"),{"ok":1})
        for status,post in [(401,False),(403,False),(503,True),(0,True)]:
            api.send=AsyncMock(side_effect=RemoteError(status))
            with self.assertRaises(RemoteError):
                await api.api("/orders/",post=post)
            self.assertEqual(api.send.await_count,1)


    def add_supplier(self, total="80", qty=1):
        from unittest.mock import AsyncMock
        from fox import Offer
        api = AsyncMock()
        api.offer.return_value = Offer("steam-ru", "rub", qty, total, "code", [])
        self.fox.register("Second", api, {"product_test": "steam-ru"})
        return api

    async def test_best_offer_and_pinned_fulfillment(self):
        from fox import finish
        api = self.add_supplier()
        # A new wholesale price must be reconfirmed before debiting Stars.
        with self.assertRaises(Invalid):
            await self.fox.prepare(self.s, 2, "buy", self.buy)
        state = self.s.state(2)
        self.assertEqual(state["balance"], 200)
        self.assertEqual(state["products"][0]["price"], 77)
        self.assertNotIn("offers", state["products"][0]["fox"])
        cfg = self.s.state(1)["products"][0]["fox"]
        self.assertEqual([o["provider"] for o in cfg["offers"]], ["Second", "FoxReload"])
        self.buy.update(version=2, price=77, _quoted={"provider": "FoxReload"})
        await self.fox.prepare(self.s, 2, "buy", self.buy)
        self.s.action(2, "buy", self.buy)
        order = self.s.state(1)["allOrders"][0]
        self.assertEqual((order["provider"], order["supplier"]), ("Second", "steam-ru"))
        self.fox.raw["price"] = "50"
        api.advance.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            await self.tick()
        registered = self.fox.providers.pop("Second")
        with self.assertRaises(Invalid):
            await self.tick()
        self.fox.providers["Second"] = registered
        api.advance.side_effect = lambda shop, job, cfg: finish(shop, job["number"], "done", "CODE")
        await self.tick()
        self.assertEqual([call.args[1]["idem"] for call in api.advance.await_args_list],
                         [order["idem"], order["idem"]])
        self.assertIsNone(self.fox.latest)
        self.assertEqual(self.s.state(2)["orders"][0]["delivery"], "CODE")
        self.assertEqual(self.s.state(2)["balance"], 123)

    async def test_incompatible_offers_and_ties(self):
        from dataclasses import replace
        api = self.add_supplier()
        original = api.offer.return_value
        for changes in (dict(currency="usd"), dict(qty=2), dict(sku="other"),
                        dict(total="0"), dict(total="100"), dict(total="101"),
                        dict(delivery_type="esim"), dict(fields=[{"name":"email"}])):
            with self.subTest(changes=changes):
                api.offer.return_value = replace(original, **changes)
                cfg = await self.fox.pricing(self.p["fox"])
                self.assertEqual(cfg["provider"], "FoxReload")
        api.offer.side_effect = TimeoutError
        self.assertEqual((await self.fox.pricing(self.p["fox"]))["provider"], "FoxReload")
        self.fox.raw["quantity"] = 0
        with self.assertRaises(Invalid):
            await self.fox.prepare(self.s, 2, "buy", self.buy)
        self.assertEqual(self.s.state(2)["balance"], 200)
        self.assertFalse(self.s.state(2)["orders"])

    async def test_equal_cost_switch_before_order(self):
        self.add_supplier("100")
        self.fox.raw["quantity"] = 0
        await self.buy_one()
        self.assertEqual(self.s.state(1)["allOrders"][0]["provider"], "Second")

    async def test_stock_confirms_supplier_and_full_lot(self):
        api = self.add_supplier("150", qty=2)
        bill = await self.stock_quote(2)
        api.offer.assert_awaited_with("steam-ru", "rub", 2)
        self.assertEqual((bill["provider"], bill["total"]), ("Second", "150.0000"))
        self.fox.raw["price"] = "75"
        with self.assertRaises(Invalid):
            await self.fox.prepare(self.s, 1, "foxStockBuy", bill)
        self.assertFalse(self.s.stock_job(1))
        self.fox.raw["price"] = "100"
        await self.fox.prepare(self.s, 1, "foxStockBuy", bill)
        self.assertEqual(self.s.state(1)["products"][0]["restock"]["provider"], "Second")
        await self.tick()
        api.advance.assert_awaited_once()
        self.assertIsNone(self.fox.latest)

    async def test_legacy_job_defaults_to_fox(self):
        import json
        await self.buy_one()
        cfg = json.loads(self.s.one("SELECT config FROM fox_jobs")[0])
        for key in ("provider", "sku", "offers"):
            cfg.pop(key)
        with self.s.db:
            self.s.db.execute("UPDATE fox_jobs SET config=?", (json.dumps(cfg),))
        self.add_supplier()
        await self.tick()
        self.assertEqual(self.fox.latest["items"][0]["itemId"], "product_test")
