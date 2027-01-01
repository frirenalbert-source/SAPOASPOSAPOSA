"""Read-only supplier feeds. Only managed rows are replaced by a sync."""
import asyncio
import json
import re
from decimal import Decimal, ROUND_CEILING

from fox import decimal, lot_cost, product, retail_price
from shopdb import Invalid, now, number, require, text


BRANDS = {
    "roblox": ("Roblox", "Robux"),
    "steam": ("Steam",),
    "ps": ("PlayStation", "PSN"),
    "xbox": ("Xbox",),
    "apple": ("Apple", "iTunes", "App Store"),
}
PATTERNS = {kind: re.compile(r"(?<![a-z])(?:" + "|".join(names) + r")(?![a-z])", re.I)
            for kind, names in BRANDS.items()}


def matches(kind, title):
    return PATTERNS[kind].search(title) and not re.search(
        r"аккаунт|account|аренда|offline|оффлайн|случайн|random|логин|login|password", title, re.I)


def listing(provider, kind, item, markup, fx):
    sku = text(item["supplier"], 128)
    qty = number(item["minimum"])
    require(qty <= item["stock"] and (item["maximum"] is None or qty <= item["maximum"]))
    delivery = item["deliveryType"]
    require(delivery == "code" or (delivery == "direct_topup" and kind == "roblox"))
    require(item["currency"] == ("usd" if provider == "FazerCards" else "rub"))
    cost = lot_cost(item["unit"], qty)
    best = dict(provider=provider, sku=sku)
    settings = {}
    if provider == "FazerCards":
        best["fazerTotal"] = str(cost)
        settings.update(fazerSku=sku, usdRub=str(fx), fazerFee="0")
        cost = (cost * fx).quantize(Decimal("0.0001"), rounding=ROUND_CEILING)
    best["total"] = str(cost)
    price = retail_price(cost, "1.20", markup)
    cfg = dict(supplier=sku, qty=qty, price=price, unit=format(cost/qty, ".4f"),
               mode="direct", currency="rub", rate="1.20", markup=markup,
               fields=item["fields"], deliveryType=delivery, offers=[best], **settings, **best)
    name = " ".join(item["name"].split())
    if qty > 1:
        name = f"{qty} × {name}"
    require(0 < len(name) <= 129)
    split = name.rfind(" ", 25, 51) if len(name) > 50 else len(name)
    if split < 0 or len(name) - split > 81:
        split = 50
    title = name[:split].strip()
    desc = text(name[split:].strip() or item["label"], 80)
    return (title, desc, 4 if delivery == "code" else 2, kind, price, sku, json.dumps(cfg))


class Importer:
    def __init__(self, shop, fox, cards):
        self.shop, self.fox, self.cards = shop, fox, cards
        self.wake = asyncio.Event()
        row = shop.one("SELECT config FROM import_settings WHERE id=1")
        self.settings = json.loads(row[0]) if row else dict(brands=list(BRANDS), markup="10")
        self.running = False
        self.status = {}

    def state(self):
        return dict(**self.settings, running=self.running or self.wake.is_set(), sources=self.status)

    def configure(self, uid, data):
        require(self.shop.is_admin(uid), "Доступ закрыт")
        brands = data.get("brands")
        require(isinstance(brands, list) and all(k in BRANDS for k in brands))
        markup = decimal(text(data["markup"], 8).replace(",", "."), "0", "1000")
        settings = dict(brands=[k for k in BRANDS if k in brands], markup=str(markup))
        with self.shop.db:
            self.shop.db.execute("INSERT OR REPLACE INTO import_settings VALUES(1,?)", (json.dumps(settings),))
            for kind in BRANDS.keys() - set(brands):
                self.shop.db.execute("""UPDATE products SET active=0,version=version+1
                    WHERE kind=? AND imported IS NOT NULL AND active=1""", (kind,))
        self.settings = settings
        self.wake.set()

    async def fox_rows(self, kinds):
        categories = {}
        for kind in kinds:
            for word in BRANDS[kind]:
                rows = await self.fox.api("/products/search", "rub",
                    {"query": word, "limit": 50, "withStockOnly": "true"})
                require(isinstance(rows, list))
                for row in rows:
                    if matches(kind, row["name"]):
                        if len(rows) == 50 and row.get("categoryId"):
                            categories.setdefault(row["categoryId"], set()).add(kind)
                        try:
                            yield kind, product(row)
                        except Invalid:
                            continue
                await asyncio.sleep(.35)
        # Search is capped at 50. Walk matching categories to get the other denominations.
        for category, group in categories.items():
            offset = 0
            while True:
                page = await self.fox.api("/products/", "rub", {"categoryId": category,
                    "limit": 200, "offset": offset, "withStockOnly": "true"})
                for row in page["items"]:
                    for kind in group:
                        if matches(kind, row["name"]):
                            try:
                                yield kind, product(row)
                            except Invalid:
                                continue
                offset += len(page["items"])
                await asyncio.sleep(.35)
                if offset >= page["total"]:
                    break
                require(page["items"])

    async def card_rows(self, kinds):
        for line in ("giftcards", "topups"):
            group = kinds if line == "giftcards" else [k for k in kinds if k == "roblox"]
            if not group:
                continue
            params = {"limit": "500"}
            while True:
                data = await self.cards.api("/" + line, params=params)
                await asyncio.sleep(.55)
                for row in data["items"]:
                    kind = next((k for k in group if matches(k, row["name"])), None)
                    if kind:
                        for item in await self.cards.products(line, row["category_id"]):
                            if matches(kind, item["name"]):
                                yield kind, item
                        await asyncio.sleep(.55)
                if not data["meta"].get("has_more"):
                    break
                params["cursor"] = text(data["meta"]["next_cursor"], 2048)

    async def rate(self):
        try:
            data = await self.cards.api("/steam-topup/rates")
            require(data["base"] == "USD")
            return decimal(data["rates"]["RUB"], "10", "1000")
        except (Invalid, KeyError, TypeError):
            data = await self.fox.api("/topups/rates/rub", "rub")
            return decimal(next(r["rate"] for r in data["rates"]
                                if r["from"] == "usd" and r["to"] == "rub"), "10", "1000")

    def publish(self, provider, listings, complete):
        db = self.shop.db
        with db:
            db.execute("BEGIN IMMEDIATE")
            manual = set()
            for sku, cfg in db.execute("SELECT supplier,fox FROM products WHERE imported IS NULL"):
                manual.add(sku)
                if cfg:
                    info = json.loads(cfg)
                    manual.update(info.get(k) for k in ("supplier", "foxSku", "fazerSku"))
            existing = {r["supplier"]: r for r in db.execute("SELECT * FROM products WHERE imported=?", (provider,))}
            for sku, args in listings.items():
                if sku in manual:
                    continue
                old = existing.get(sku)
                if old is None:
                    db.execute("""INSERT INTO products(title,desc,cat,kind,price,supplier,fox,imported,active)
                        VALUES(?,?,?,?,?,?,?,?,1)""", (*args, provider))
                elif not old["active"] or args != tuple(old[k] for k in ("title","desc","cat","kind","price","supplier","fox")):
                    db.execute("""UPDATE products SET title=?,desc=?,cat=?,kind=?,price=?,supplier=?,fox=?,
                        active=1,version=version+1 WHERE id=?""", (*args, old["id"]))
            for sku, old in existing.items():
                if old["active"] and (sku in manual or (complete and sku not in listings)):
                    db.execute("UPDATE products SET active=0,version=version+1 WHERE id=?", (old["id"],))
        return self.shop.one("SELECT count(*) FROM products WHERE imported=? AND active=1", provider)[0]

    async def sync(self, provider, fetch):
        settings = self.settings
        rows, error, fx = {}, "", None
        try:
            async with asyncio.timeout(480):
                if settings["brands"]:
                    if provider == "FazerCards":
                        fx = await self.rate()
                    async for kind, item in fetch(settings["brands"]):
                        try:
                            rows[item["supplier"]] = listing(provider, kind, item, settings["markup"], fx)
                        except Invalid:
                            continue
        except Exception as exc:
            error = str(exc) if isinstance(exc, Invalid) else "Не удалось получить весь каталог"
            print("Twine import", provider, type(exc).__name__, flush=True)
        if settings is not self.settings:
            return
        count = self.publish(provider, rows, not error)
        self.status[provider] = dict(time=now(), count=count, error=error, rate=str(fx) if fx else None)
        print("Twine import", provider, count, "partial" if error else "complete", flush=True)

    async def worker(self):
        while True:
            self.wake.clear()
            self.running = True
            try:
                await asyncio.gather(self.sync("FoxReload", self.fox_rows), self.sync("FazerCards", self.card_rows))
            finally:
                self.running = False
            try:
                await asyncio.wait_for(self.wake.wait(), 1800)
            except TimeoutError:
                pass
