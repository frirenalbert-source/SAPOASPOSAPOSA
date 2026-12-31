"""Steam wallet top-ups. Wallet currency and FoxReload billing currency are separate."""
import asyncio
import re
import secrets
from time import monotonic

from fox import RemoteError, decimal, lot_cost, product, retail_price
from shopdb import Invalid, number, require, text


# FoxReload dashboard /steam → API, primary then reserve. Quantity is in wallet units.
CHANNELS = {
    "RUB": ("product_01kjp6vtkme90ba0r0dpdvkapv", "product_01m41eakpyfh09epsfc0tvp566"),
    "KZT": ("product_01kjp6vtm9ez19ckmjwxdgy7ky", "product_01m41eakqbff18xbgy7e0v35ty"),
    "UAH": ("product_01kv84qc6tfxsbkn4t50etgbt4", "product_01m41eakr4fws9h66qdgvp1rjk"),
    "USD": ("product_01kjp6vtmjf8rbbxw88719wz3b", "product_01m41eakqqfbsb42bmsy7n7yj8"),
}
LIMITS = {"RUB": (100, 15000), "KZT": (500, 75000), "UAH": (50, 7750), "USD": (1, 175)}
STALE = "Расчёт устарел. Проверь стоимость ещё раз"
UNAVAILABLE = "Пополнение Steam временно недоступно. Попробуй позже"


def configure(shop, uid, p):
    require(shop.is_admin(uid), "Доступ закрыт")
    markup = str(decimal(p.get("markup"), "0", "10000"))
    require(type(p.get("enabled")) is bool)
    with shop.db:
        shop.db.execute("INSERT OR REPLACE INTO steam_settings(id,markup,enabled) VALUES(1,?,?)",
                        (markup, p["enabled"]))


class Steam:
    def __init__(self, fox):
        self.fox = fox
        self.quotes = {}
        self.next_check = 0

    async def catalog(self):
        data = await self.fox.api("/products/", "rub", {"categoryId": "steam-balance-top-up", "limit": 50})
        items = {}
        for raw in data["items"]:
            try:
                item = product(raw)
            except Invalid:
                continue
            if (item["currency"] == "rub" and item["deliveryType"] == "direct_topup"
                    and item["fields"] == [dict(name="login", type="string", options=[])]):
                items[item["supplier"]] = item
        return items

    async def price(self, wallet, qty, settings):
        items = await self.catalog()
        offers = []
        for sku in CHANNELS[wallet]:
            item = items.get(sku)
            if (item and item["minimum"] <= qty <= item["stock"]
                    and (item["maximum"] is None or qty <= item["maximum"])):
                offers.append((lot_cost(item["unit"], qty), sku))
        require(offers, "Эта сумма сейчас недоступна. Выбери другую сумму или попробуй позже")
        cost, sku = min(offers, key=lambda offer: offer[0])
        price = retail_price(cost, "1.20", settings["markup"])
        return dict(provider="FoxReload", supplier=sku, sku=sku, wallet=wallet, qty=qty,
                    currency="rub", deliveryType="direct_topup", total=str(cost), price=price)

    async def quote(self, shop, uid, p):
        settings = shop.steam_settings()
        require(settings["enabled"], UNAVAILABLE)
        login = text(p.get("login"), 64)
        require(re.fullmatch(r"[a-zA-Z0-9_.@+-]+", login), "Проверь имя аккаунта Steam")
        wallet = text(p.get("wallet"), 3)
        require(wallet in CHANNELS, "Выбери валюту кошелька Steam")
        qty = number(p.get("amount"), *LIMITS[wallet])
        require(monotonic() >= self.next_check, "Подожди секунду и повтори проверку")
        self.next_check = monotonic() + 1.05
        # A single check per submitted login, never on every keystroke.
        check = await self.fox.send("/steam/check-login", "rub", {"login": login}, None, False)
        require(check.get("login") == login and check.get("isValid") is True,
                "Steam не принял логин. Проверь имя аккаунта и регион")
        cfg = await self.price(wallet, qty, settings)
        request = "steam-" + secrets.token_urlsafe(24)
        now = monotonic()
        self.quotes = {k: v for k, v in self.quotes.items() if v[0] > now}
        self.quotes[uid] = (now + 300, request, login, cfg)
        return dict(login=login, wallet=wallet, amount=qty, price=cfg["price"], request=request)

    async def buy(self, shop, uid, p):
        request = text(p.get("request"), 80)
        if shop.one("SELECT 1 FROM orders WHERE uid=? AND request=?", uid, request):
            return
        quote = self.quotes.get(uid)
        require(quote and quote[1] == request and monotonic() < quote[0], STALE)
        _, _, login, cfg = quote
        settings = shop.steam_settings()
        require(settings["enabled"], UNAVAILABLE)
        require(shop.one("SELECT balance FROM users WHERE id=?", uid)[0] >= cfg["price"],
                "Пополните баланс магазина")
        current = await self.price(cfg["wallet"], cfg["qty"], settings)
        require(current == cfg, STALE)
        balances = await self.fox.api("/access/me/balances/")
        require(any(b["currency"] == "rub" and decimal(b["available"], "0") >= decimal(cfg["total"])
                    for b in balances), UNAVAILABLE)
        require(self.quotes.get(uid) == quote and monotonic() < quote[0]
                and shop.steam_settings() == settings, STALE)
        shop.buy_steam(uid, request, login, cfg)

    async def handle(self, shop, uid, action, p):
        try:
            async with asyncio.timeout(12):
                if action == "steamQuote":
                    return await self.quote(shop, uid, p)
                await self.buy(shop, uid, p)
        except RemoteError as exc:
            if exc.status == 429:
                raise Invalid("Слишком много запросов. Повтори через несколько секунд") from None
            raise Invalid(UNAVAILABLE) from None
        except TimeoutError:
            raise Invalid(UNAVAILABLE) from None
