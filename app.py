"""Twine Shop storefront, Telegram Mini App and order worker."""
import asyncio
import json
import logging
import os
import re
import sqlite3
import time
import secrets
from pathlib import Path
from contextlib import suppress
from aiohttp import web
from urllib.parse import urlsplit
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo, LabeledPrice, MenuButtonWebApp, MenuButtonCommands
from aiogram.utils.web_app import safe_parse_webapp_init_data
from shopdb import Shop, Invalid, require
import aiohttp
import fox
import fazer
import steam
from autocatalog import Importer
from web_login import BrowserLogin, same_origin

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("twine")

ROOT=Path(__file__).resolve().parent
DIST=ROOT/"dist"
cfg=json.loads((ROOT/"config.json").read_text("utf8")) if (ROOT/"config.json").exists() else {}
OWNER=int(os.environ.get("TWINE_OWNER",cfg.get("owner",0)))
PORT=int(os.environ.get("TWINE_PORT",os.environ.get("PORT",cfg.get("port",8080))))
HOST=os.getenv("TWINE_HOST",cfg.get("host","127.0.0.1"))
URL=os.getenv("WEBAPP_URL",cfg.get("url",""))
TOKEN_FILE=ROOT.parent/"twine-token.txt"


def load_admins(path):
    try:
        ids = json.loads(path.read_text("utf-8-sig"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        logger.error("Cannot read admins.json, owner access only")
        return []
    if not isinstance(ids, list) or not all(type(uid) is int and 0 < uid < 2**52 for uid in ids):
        logger.error("Invalid admins.json, owner access only")
        return []
    return ids


def get_token():
    return os.getenv("TWINE_TOKEN","").strip() or (TOKEN_FILE.read_text("utf-8-sig").strip() if TOKEN_FILE.exists() else "")


def verify(token, data):
    try:
        info=safe_parse_webapp_init_data(token=token,init_data=data)
        if info.user and not info.user.is_bot and -30 <= time.time()-info.auth_date.timestamp() <= 3600:
            return info.user
    except (ValueError,TypeError,KeyError,AttributeError):
        pass
    raise Invalid("Открой магазин заново через Telegram")


def routes(shop, runtime):
    app=web.Application(client_max_size=16384)
    login = runtime["login"] = BrowserLogin()
    async def index(request):
        return web.FileResponse(DIST/"index.html",headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer",
            "Content-Security-Policy":"frame-ancestors 'self' https://web.telegram.org https://*.telegram.org"})

    async def health(request):
        return web.json_response({"store":True,"bot":bool(runtime.get("bot")),"instance":runtime.get("instance")},headers={"Cache-Control":"no-store"})

    def storefront():
        return dict(steamEnabled=bool(shop.steam_settings()["enabled"] and fox.key()),
                    steamLimits=steam.LIMITS, botName=runtime.get("name"))

    def catalog_version():
        # Every insert and every edit (including stock visibility) advances this sum.
        versions = shop.one("SELECT coalesce(sum(version),0) FROM products")[0]
        return f"{runtime.get('instance', '')}-{versions}"

    async def catalog(request, known=None):
        version = catalog_version()
        products = None if known == version else shop.catalog()
        return web.json_response(dict(**storefront(), guest=True, products=products, catalogVersion=version,
                                      favorites=[], orders=[], tickets=[], payments=[]),
                                 headers={"Cache-Control":"no-store"})

    async def api(request):
        def answer(data, status=200):
            return web.json_response(data,status=status,headers={"Cache-Control":"no-store"})
        browser = request.path == "/web"
        if browser and not same_origin(request, runtime):
            return answer({"error":"Открой сайт магазина по основной ссылке"},403)
        bot=runtime.get("bot")
        if not bot or not OWNER:
            return answer({"error":"Магазин подключается к Telegram"},503)
        try:
            u=login.current(request) if browser else verify(bot.token,request.headers.get("X-Telegram-Init-Data",""))
        except Invalid as exc:
            return answer({"error":str(exc)},401)
        try:
            require(request.content_type=="application/json")
            data=await request.json()
            require(isinstance(data,dict))
            action=data.get("action")
            p=data.get("data",{})
            require(isinstance(p,dict) and isinstance(action,str))
            if browser:
                if action == "begin":
                    response = answer({})
                    link = login.begin(response, runtime["name"])
                    response.text = json.dumps({"link":link})
                    return response
                if action == "login":
                    response = answer({"ok":True})
                    user = login.complete(request, response, p.get("code"))
                    shop.register(user.id, user.first_name)
                    return response
                if action == "logout":
                    response = answer({"ok":True})
                    login.logout(request, response)
                    return response
                if not u:
                    if action == "state":
                        return await catalog(request, p.get("catalogVersion"))
                    return answer({"error":"Войди через Telegram"},401)
                require(action in {"state","favorite","buy","topup","ticket","redeem","steamQuote","steamBuy"},
                        "Доступ закрыт")
                if action != "state":
                    require(data.get("account") == u.id, "Аккаунт изменился. Обнови страницу")
            else:
                shop.register(u.id,u.first_name)
            if action == "profit":
                return answer(shop.profit(u.id, p.get("days")))
            if action == "saveCost":
                shop.save_cost(u.id, p)
                return answer({"ok": True})
            if action == "imports":
                runtime["imports"].configure(u.id, p)
            elif action!="state":
                if action.startswith("fox") or action in ("save","buy"):
                    result=await runtime["fox"].prepare(shop,u.id,action,p)
                    if result is not None:
                        return answer(result)
                if action in ("steamQuote","steamBuy"):
                    result = await runtime["steam"].handle(shop,u.id,action,p)
                    if result is not None:
                        return answer(result)
                if action=="steamSettings":
                    steam.configure(shop,u.id,p)
                if action=="topup":
                    require(shop.one("SELECT 1 FROM products WHERE active=1") or
                            (shop.steam_settings()["enabled"] and fox.key()),"Пополнение временно недоступно")
                if action not in ("foxRetry","foxStockBuy","steamBuy","steamSettings"):
                    payload=shop.action(u.id,action,p)
                if action=="topup":
                    try:
                        url=await bot.create_invoice_link(title="Баланс Twine Shop",
                            description=f'Зачисление {p["amount"] * 120 / 100:.2f} ₽ на баланс Twine Shop',
                            payload=payload,provider_token="",currency="XTR",
                            prices=[LabeledPrice(label="Звёзды",amount=p["amount"])])
                    except Exception:
                        return answer({"error":"Не удалось создать счёт Telegram"},502)
                    return answer({"invoice":url,"payload":payload})
            # Admin listings include live stock and job progress, so always refresh them.
            version = catalog_version() if browser or not shop.is_admin(u.id) else None
            reuse = version and action == "state" and p.get("catalogVersion") == version
            state=shop.state(u.id, customer_only=browser, reuse_catalog=reuse)
            state["catalogVersion"] = version
            state.update(storefront())
            if state["admin"]:
                state["steamSettings"] = shop.steam_settings()
                state["foxConfigured"]=bool(fox.key())
                state["fazerConfigured"]=bool(fazer.key())
                if "imports" in runtime:
                    state["imports"] = runtime["imports"].state()
            if action=="state" and isinstance(p.get("payload"),str):
                state["received"]=bool(shop.one("SELECT 1 FROM invoices WHERE uid=? AND payload=? AND charge IS NOT NULL",u.id,p["payload"]))
            return answer(state)
        except Invalid as exc:
            return answer({"error":str(exc)},400)
        except (ValueError,TypeError,KeyError,OverflowError):
            return answer({"error":"Проверь данные запроса"},400)
        except sqlite3.Error:
            logger.exception("database error while handling API request action=%r", locals().get("action"))
            return answer({"error":"Сервис временно занят. Повтори через несколько секунд"},503)
        except Exception:
            # Never return an HTML 500 page to the Mini App. It is shown as a
            # misleading network error and gives the operator no context.
            logger.exception("unexpected API error action=%r", locals().get("action"))
            return answer({"error":"Внутренняя ошибка сервиса. Попробуй ещё раз"},500)

    app.router.add_get("/",index)
    app.router.add_get("/health",health)
    app.router.add_get("/catalog",catalog)
    app.router.add_static("/assets",DIST/"assets",show_index=False)
    app.router.add_post("/api",api)
    app.router.add_post("/web",api)
    return app


async def sync_menu(bot,url):
    # Use the default chat menu so a change applies without messaging buyers.
    def canonical(value):
        parsed=urlsplit(value)
        return parsed._replace(path=parsed.path or "/").geturl()

    def matches(menu):
        if not url:
            return isinstance(menu,MenuButtonCommands)
        return isinstance(menu,MenuButtonWebApp) and canonical(menu.web_app.url)==canonical(url) and menu.text=="Магазин"
    if matches(await bot.get_chat_menu_button()):
        return
    target=MenuButtonWebApp(text="Магазин",web_app=WebAppInfo(url=canonical(url))) if url else MenuButtonCommands()
    await bot.set_chat_menu_button(menu_button=target)
    current=await bot.get_chat_menu_button()
    if not matches(current):
        print("Twine Shop: menu mismatch",type(current).__name__,
              "title",getattr(current,"text",None)=="Магазин",
              "address",isinstance(current,MenuButtonWebApp) and canonical(current.web_app.url)==canonical(url),flush=True)
        raise RuntimeError("Telegram menu update pending")


async def watch_menu(bot,runtime):
    previous=None
    delay=5
    while True:
        url=runtime.get("url") or ""
        if previous!=url:
            try:
                await sync_menu(bot,url)
                previous=url
                delay=5
                print("Twine Shop: menu verified",url or "commands",flush=True)
            except Exception as exc:
                print("Twine Shop: menu retry",type(exc).__name__,flush=True)
                delay=min(300,delay*2)
                await asyncio.sleep(max(delay,getattr(exc,"retry_after",0) or 0))
                continue
        await asyncio.sleep(2)


async def telegram(shop,runtime):
    while True:
        try:
            token=get_token()
            if token and OWNER:
                break
        except (OSError,ValueError):
            pass
        await asyncio.sleep(5)
    dp=Dispatcher()
    @dp.message(CommandStart())
    async def start(m):
        if m.chat.type!="private":
            return
        web_start = re.fullmatch(r"/start web_([a-zA-Z0-9_-]{24})", m.text or "")
        if web_start:
            code = runtime["login"].issue(web_start[1], m.from_user)
            if not code:
                await m.answer("Ссылка уже использована или устарела. Запроси новую на сайте Twine Shop.")
                return
            host = urlsplit(runtime["url"]).hostname
            await m.answer(f"Код входа в Twine Shop на {host}\n\n<code>{code}</code>\n\n"
                           "Введи его на сайте в течение 5 минут. Никому не передавай код. "
                           "Если ты не запрашивал вход, проигнорируй сообщение.", parse_mode="HTML")
            return
        shop.register(m.from_user.id,m.from_user.first_name)
        url=runtime.get("url")
        if not url:
            await m.answer("Витрина подключается. Повтори /start через минуту.")
            return
        await m.answer("Twine Shop · Цифровые товары\nОткрывай витрину через «Магазин» рядом с полем ввода. Если кнопка из старого сообщения устарела, отправь /start.",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Открыть Twine Shop",web_app=WebAppInfo(url=url))]]))

    @dp.message(Command("paysupport","support"))
    async def help_payment(m):
        if m.chat.type=="private":
            await m.answer("Для вопросов по оплате открой /start → Профиль → Поддержка. Если магазин недоступен, отправь /ticket и текст вопроса.")

    @dp.message(Command("ticket"))
    async def ticket(m):
        if m.chat.type!="private":
            return
        msg=m.text.partition(" ")[2].strip()
        if not 1<=len(msg)<=800:
            await m.answer("Отправь /ticket и вопрос до 800 символов. Не отправляй пароли.")
            return
        shop.register(m.from_user.id,m.from_user.first_name)
        shop.action(m.from_user.id,"ticket",{"msg":msg})
        await m.answer("Обращение принято. Ответ появится в разделе поддержки.")

    @dp.pre_checkout_query()
    async def checkout(q):
        ok=shop.checkout(q.from_user.id,q.invoice_payload,q.currency,q.total_amount,q.id)
        await q.answer(ok=ok,error_message=None if ok else "Открой новый счёт в магазине")

    @dp.message(F.successful_payment)
    async def success(m):
        pay=m.successful_payment
        try:
            credited=shop.paid(m.from_user.id,pay.invoice_payload,pay.currency,pay.total_amount,pay.telegram_payment_charge_id)
        except Invalid:
            print("Twine: unmatched payment, check Telegram transactions",flush=True)
            await m.answer("Нужна сверка платежа. Напиши /paysupport")
            return
        if credited:
            await m.answer(f"На баланс Twine Shop зачислено {pay.total_amount * 120 / 100:.2f} ₽ за {pay.total_amount} ⭐")

    async with Bot(token) as bot:
        me=await bot.get_me()
        runtime.update(bot=bot,name=me.username)
        print("Twine Shop: Telegram online @"+me.username,flush=True)
        menu_task=asyncio.create_task(watch_menu(bot,runtime))
        try:
            await dp.start_polling(bot,handle_signals=False,handle_as_tasks=False,close_bot_session=False)
        finally:
            runtime.pop("bot",None)
            menu_task.cancel()
            await asyncio.gather(menu_task,return_exceptions=True)


async def workers(app):
    async def supervise(name,fn,*args):
        while True:
            try:
                await fn(*args)
            except Exception as exc:
                logger.exception("worker %s failed, retry in 30s",name)
            await asyncio.sleep(30)
    client=aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar(),
        connector=aiohttp.TCPConnector(ttl_dns_cache=5,keepalive_timeout=10))
    runtime["fox"]=fox.Fox(client)
    runtime["steam"]=steam.Steam(runtime["fox"])
    cards = fazer.Fazer(client)
    runtime["fox"].register("FazerCards", cards, {})
    runtime["imports"] = Importer(shop, runtime["fox"], cards)
    tasks=[asyncio.create_task(cards.probe()),
           asyncio.create_task(supervise("catalog", runtime["imports"].worker)),
           asyncio.create_task(supervise("bot",telegram,shop,runtime)),
           asyncio.create_task(supervise("orders",fox.worker,shop,runtime["fox"],runtime)),
           asyncio.create_task(supervise("key check",check_fox,runtime["fox"]))]
    if not URL and cfg.get("quick_tunnel"):
        from tunnel import tunnel
        tasks.append(asyncio.create_task(supervise("tunnel",tunnel,ROOT,PORT,runtime)))
    yield
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks,return_exceptions=True)
    await client.close()
    shop.db.close()


async def check_fox(api):
    previous=None
    while True:
        current=fox.key()
        if current!=previous:
            if current:
                try:
                    await api.api("/access/me")
                    print("Twine FoxReload: access verified",flush=True)
                    result=await api.search({"query":"Steam","currency":"rub"})
                    print("Twine FoxReload: catalog verified, matches",len(result["products"]),flush=True)
                    items = await runtime["steam"].catalog()
                    print("Twine Steam channels:", {w: sum(s in items for s in skus)
                          for w, skus in steam.CHANNELS.items()}, flush=True)
                except Invalid as exc:
                    print("Twine FoxReload:",str(exc),flush=True)
                    await asyncio.sleep(90)
                    continue
            else:
                print("Twine FoxReload: waiting for key file",flush=True)
            previous=current
        await asyncio.sleep(15)


if __name__=="__main__":
    os.umask(0o077)
    shop=Shop(ROOT/"twine.sqlite3",OWNER,load_admins(ROOT/"admins.json"))
    print("Twine Shop: additional admins:", len(shop.admins - {OWNER}), flush=True)
    runtime={"url":URL,"instance":secrets.token_hex(12)}
    app=routes(shop,runtime)
    app.cleanup_ctx.append(workers)
    print("Twine Shop: web ready; owner configured:",bool(OWNER),"token provided:",bool(get_token()),flush=True)
    web.run_app(app,host=HOST,port=PORT,access_log=None)

