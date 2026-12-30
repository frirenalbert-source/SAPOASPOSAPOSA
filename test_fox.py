import unittest
from unittest.mock import patch
from shopdb import Shop,Invalid
from fox import Fox,advance,RemoteError,product,quote,note_for

class FakeFox(Fox):
    def __init__(self):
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
        self.s.register(2,"buyer",1)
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
        self.assertEqual(self.s.state(1)["balance"],4)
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
