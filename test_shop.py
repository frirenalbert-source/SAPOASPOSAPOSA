import hashlib,hmac,json,time,unittest
from urllib.parse import urlencode
from shopdb import Shop,Invalid
from app import verify

class ShopTests(unittest.TestCase):
    def setUp(self):
        self.s=Shop(':memory:',1)
        self.addCleanup(self.s.db.close)
        self.s.register(1,'owner')
        self.s.register(2,'user')
        with self.s.db:
            self.s.db.execute('UPDATE users SET ref=1 WHERE id=2')
        self.product=dict(title='Item',desc='Card',cat=4,price=100,kind='steam',active=True)
        self.s.action(1,'save',self.product)

    def test_auth(self):
        token='12345:testing'
        fields=dict(auth_date=int(time.time()),user=json.dumps(dict(id=2,first_name='Test',is_bot=False)))
        raw='\n'.join(f'{k}={v}' for k,v in sorted(fields.items()))
        key=hmac.digest(b'WebAppData',token.encode(),'sha256')
        data=urlencode(dict(fields,hash=hmac.new(key,raw.encode(),hashlib.sha256).hexdigest()))
        self.assertEqual(verify(token,data).id,2)
        self.assertRaises(Invalid,verify,token,data.replace('Test','Fake'))
        self.assertRaises(Invalid,verify,token,'')

    def test_access(self):
        s=self.s
        for action in ('save','code','disable','reply','resolve'):
            self.assertRaises(Invalid,s.action,2,action,{})
        self.assertNotIn('codes',s.state(2))
        s.action(2,'ticket',{'msg':'Help'})
        s.action(1,'reply',dict(id=1,reply='OK'))
        self.assertEqual(s.state(2)['tickets'][0]['reply'],'OK')

    def test_billing(self):
        s=self.s
        self.assertRaises(Invalid,s.action,2,'topup',dict(amount=49))
        key=s.action(2,'topup',dict(amount=100))
        self.assertFalse(s.checkout(1,key,'XTR',100,'x'))
        self.assertFalse(s.checkout(2,key,'XTR',50,'x'))
        self.assertTrue(s.checkout(2,key,'XTR',100,'x'))
        self.assertFalse(s.checkout(2,key,'XTR',100,'y'))
        self.assertEqual(s.state(2)['balance'],0)
        self.assertTrue(s.paid(2,key,'XTR',100,'charge'))
        self.assertFalse(s.paid(2,key,'XTR',100,'charge'))
        self.assertEqual(s.state(2)['balance'],100)
        p=dict(s.state(2)['products'][0],request='once')
        self.assertRaises(Invalid,s.action,2,'buy',dict(p,price=1))
        s.action(2,'buy',p)
        s.action(2,'buy',p)
        self.assertEqual(len(s.state(2)['orders']),1)
        self.assertRaises(Invalid,s.action,2,'buy',dict(p,request='again'))
        s.action(1,'resolve',dict(number=1,status='cancelled'))
        self.assertRaises(Invalid,s.action,1,'resolve',dict(number=1,status='cancelled'))
        s.action(2,'buy',dict(p,request='again'))
        s.action(1,'resolve',dict(number=2,status='done',delivery='card'))
        self.assertEqual(s.state(2)['balance'],0)
        self.assertEqual(s.state(1)['balance'],0)
        self.assertEqual(s.state(2)['orders'][0]['delivery'],'card')
        report = s.profit(1, 1)
        self.assertEqual((report["sales"], report["refunded"], report["unpriced"]), (12000,12000,12000))
        self.assertEqual(report["profit"], 0)
        self.assertRaises(Invalid, s.profit, 2, 1)
        cost = dict(number=2, cost="108,20")
        self.assertRaises(Invalid, s.save_cost, 2, cost)
        s.save_cost(1, cost)
        self.assertEqual(s.profit(1, 30)["profit"], 1180)

    def test_promo(self):
        s=self.s
        s.action(1,'code',dict(code='TWINEE',amount=50,limit=2))
        s.action(2,'redeem',dict(code='twinee'))
        self.assertRaises(Invalid,s.action,2,'redeem',dict(code='TWINEE'))
        self.assertEqual(s.state(2)['balance'],50)
        self.assertEqual(s.state(1)['codes'][0]['remaining'],1)
        s.action(1,'disable',dict(code='TWINEE'))
        self.assertRaises(Invalid,s.action,1,'redeem',dict(code='TWINEE'))


class AdminTests(unittest.IsolatedAsyncioTestCase):
    def test_config(self):
        from app import load_admins
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as folder:
            path = Path(folder) / "admins.json"
            self.assertEqual(load_admins(path), [])
            path.write_text("[8000000001]", encoding="utf-8-sig")
            self.assertEqual(load_admins(path), [8000000001])
            for bad in ("{}", "[true]", "[1.0]", "[2, -1]", '["3"]', "[", "[0]"):
                path.write_text(bad, encoding="utf8")
                with self.assertLogs("twine", level="ERROR"):
                    self.assertEqual(load_admins(path), [])

    async def test_admin_permissions(self):
        from test_fox import FakeFox
        from unittest.mock import AsyncMock
        admin = 8000000001
        shop = Shop(":memory:", 1, [admin])
        self.addCleanup(shop.db.close)
        for uid in (1, admin, 2):
            shop.register(uid, "test")
        self.assertEqual(shop.owner, 1)
        self.assertTrue(shop.state(1)["admin"])
        self.assertTrue(shop.state(admin)["admin"])
        self.assertFalse(shop.state(2)["admin"])
        self.assertNotIn("allOrders", shop.state(2))
        shop.action(2, "ticket", {"msg": "test"})
        shop.action(admin, "reply", {"id": 1, "reply": "ok"})
        self.assertEqual(shop.state(2)["tickets"][0]["reply"], "ok")
        shop.action(admin, "code", {"code": "TEST", "amount": 100, "limit": 1})
        self.assertEqual(shop.state(1)["codes"][0]["code"], "TEST")
        api = FakeFox()
        api.register("FazerCards", AsyncMock(), {})
        await api.prepare(shop, admin, "foxCheck", {})
        await api.prepare(shop, admin, "foxFazerCheck", {})
        for op in ("foxCheck", "foxFazerCheck", "foxFazerSearch", "foxStockBuy", "save"):
            with self.assertRaises(Invalid):
                await api.prepare(shop, 2, op, {"admin": True, "uid": admin})


class TelegramMenuTests(unittest.IsolatedAsyncioTestCase):
    async def test_url_rotation_and_disconnect(self):
        from app import sync_menu,MenuButtonCommands,MenuButtonWebApp
        from unittest.mock import AsyncMock
        bot=AsyncMock()
        bot.get_chat_menu_button.return_value=MenuButtonCommands()
        async def change(menu_button):
            bot.get_chat_menu_button.return_value=menu_button
            return True
        bot.set_chat_menu_button.side_effect=change
        for url in ("https://one.example.org","https://two.example.org"):
            await sync_menu(bot,url)
            await sync_menu(bot,url)
            current=await bot.get_chat_menu_button()
            self.assertIsInstance(current,MenuButtonWebApp)
            self.assertEqual(current.web_app.url,url+"/")
            bot.get_chat_menu_button.return_value=MenuButtonWebApp(text="Магазин",web_app={"url":url})
            await sync_menu(bot,url+"/")
        self.assertEqual(bot.set_chat_menu_button.await_count,2)
        await sync_menu(bot,"")
        self.assertIsInstance(await bot.get_chat_menu_button(),MenuButtonCommands)

    async def test_menu_requires_readback(self):
        from app import sync_menu,MenuButtonCommands
        from unittest.mock import AsyncMock
        bot=AsyncMock()
        bot.get_chat_menu_button.return_value=MenuButtonCommands()
        with self.assertRaises(RuntimeError):
            await sync_menu(bot,"https://one.example.org")
