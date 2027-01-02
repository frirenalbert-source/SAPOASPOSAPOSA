import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer

import app
from shopdb import Shop
from test_fox import FakeFox
from web_login import FLOW, SESSION


ORIGIN = "https://shop.example.org"


class BrowserShop(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.object(app, "OWNER", 1))
        self.shop = Shop(":memory:", 1)
        self.addCleanup(self.shop.db.close)
        self.shop.register(1, "Owner")
        self.shop.register(2, "Buyer")
        self.shop.action(1, "ticket", {"msg": "private text"})
        item = dict(kind="steam", title="Gift", desc="Item", cat=4, price=50, active=True)
        self.shop.action(1, "save", dict(item, supplier="hidden sku"))
        self.shop.action(1, "save", dict(item, title="unpublished", active=False))
        self.bot = SimpleNamespace(token="12345:testing", create_invoice_link=AsyncMock(return_value="https://t.me/$test"))
        runtime = dict(name="test_bot", bot=self.bot, url=ORIGIN+"/", fox=FakeFox())
        self.client = TestClient(TestServer(app.routes(self.shop, runtime)))
        self.addAsyncCleanup(self.client.close)
        await self.client.start_server()
        self.login = runtime["login"]
        self.cookies = {}

    async def call(self, action, data=None, status=200, origin=ORIGIN):
        res = await self.client.post("/web", headers={"Origin":origin}, cookies=self.cookies,
                                     json={"action":action,"data":data or {}, "account":2})
        body = await res.json()
        self.assertEqual(res.status, status, body)
        for name, value in res.cookies.items():
            self.assertTrue(value["secure"] and value["httponly"])
            self.assertEqual(value["samesite"], "Strict")
            self.assertEqual(value["path"], "/")
            self.cookies[name] = value.value
        return body

    async def challenge(self, uid=2):
        link = (await self.call("begin"))["link"]
        self.assertTrue(link.startswith("https://t.me/test_bot?start=web_"))
        key = link.split("web_")[1]
        user = SimpleNamespace(id=uid, first_name="Test")
        code = self.login.issue(key, user)
        self.assertIsNone(self.login.issue(key, user))
        return code

    async def test_guest(self):
        state = await self.call("state", {"id":1, "admin":True})
        self.assertTrue(state["guest"])
        self.assertNotIn("balance", state)
        self.assertNotIn("hidden sku", str(state))
        self.assertNotIn("unpublished", str(state))
        self.assertNotIn("private text", str(state))
        self.assertEqual(len(state["products"]), 1)
        known = {"catalogVersion": state["catalogVersion"]}
        self.assertIsNone((await self.call("state", known))["products"])
        with self.shop.db:
            self.shop.db.execute("UPDATE products SET version=version+1 WHERE active=1")
        self.assertEqual(len((await self.call("state", known))["products"]), 1)
        for action in ("buy", "ticket", "topup", "steamQuote", "foxCheck"):
            await self.call(action, status=401)
        await self.call("begin", status=403, origin="https://other.example.org")
        self.assertEqual((await self.client.post("/api", json={"action":"state"})).status,401)

    async def test_signin_shared_orders_invoice_logout(self):
        code = await self.challenge()
        flow = self.cookies[FLOW]
        self.cookies.clear()
        await self.call("login", {"code":code}, 400)
        self.cookies[FLOW] = flow
        await self.call("login", {"code":code})
        session = self.cookies[SESSION]
        self.cookies[FLOW] = flow
        await self.call("login", {"code":code}, 400)
        state = await self.call("state")
        self.assertEqual(state["id"], 2)
        self.assertEqual((await self.call("favorite", {"id":1}))["favorites"], [1])
        payload = (await self.call("topup", {"amount":50}))["payload"]
        self.assertFalse((await self.call("state", {"payload":payload}))["received"])
        self.assertTrue(self.shop.checkout(2, payload, "XTR", 50, "check"))
        self.assertTrue(self.shop.paid(2, payload, "XTR", 50, "payment"))
        self.assertTrue((await self.call("state", {"payload":payload}))["received"])
        await self.call("buy", dict(id=1, price=50, version=1, request="once"))
        self.assertEqual(self.shop.state(2)["balance"], 0)
        self.assertEqual(len(self.shop.state(2)["orders"]), 1)
        self.shop.action(1, "resolve", {"number":1,"status":"done","delivery":"code"})
        self.assertEqual((await self.call("state"))["orders"][0]["delivery"], "code")
        await self.call("logout")
        self.cookies[SESSION] = session
        self.assertTrue((await self.call("state"))["guest"])

    async def test_web_customer_only(self):
        await self.call("login", {"code":await self.challenge(1)})
        state = await self.call("state")
        self.assertFalse(state["admin"])
        self.assertNotIn("inbox", state)
        self.assertTrue(self.shop.state(1)["admin"])
        for action in ("foxCheck", "steamSettings", "code", "save", "resolve"):
            await self.call(action, status=400)
        await self.call("favorite", {"id":1}, 400)  # Previous tab still shows buyer 2.
        await self.call("favorite", {"id":1}, 403, origin="https://other.example.org")

    async def test_expiry_and_limits(self):
        code = await self.challenge()
        for _ in range(5):
            await self.call("login", {"code":"wrong"}, 400)
        await self.call("login", {"code":code}, 400)
        code = await self.challenge()
        self.login.pending[self.cookies[FLOW].split(".")[0]].expires = 0
        await self.call("login", {"code":code}, 400)
        await self.call("login", {"code":await self.challenge()})
        token = self.cookies[SESSION]
        self.login.sessions[token] = (0, self.login.sessions[token][1])
        self.assertTrue((await self.call("state"))["guest"])
