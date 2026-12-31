import hashlib,hmac,json,time,unittest
from urllib.parse import urlencode
from shopdb import Shop,Invalid
from app import verify

class ShopTests(unittest.TestCase):
    def setUp(self):
        self.s=Shop(':memory:',1)
        self.addCleanup(self.s.db.close)
        self.s.register(1,'owner')
        self.s.register(2,'user',1)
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
        self.assertEqual(s.state(1)['balance'],5)
        self.assertEqual(s.state(2)['orders'][0]['delivery'],'card')

    def test_promo(self):
        s=self.s
        s.action(1,'code',dict(code='TWINEE',amount=50,limit=2))
        s.action(2,'redeem',dict(code='twinee'))
        self.assertRaises(Invalid,s.action,2,'redeem',dict(code='TWINEE'))
        self.assertEqual(s.state(2)['balance'],50)
        self.assertEqual(s.state(1)['codes'][0]['remaining'],1)
        s.action(1,'disable',dict(code='TWINEE'))
        self.assertRaises(Invalid,s.action,1,'redeem',dict(code='TWINEE'))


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
