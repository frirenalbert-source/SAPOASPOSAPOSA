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

# Only recognize complete, unambiguous card names. Never infer region from currency.
REGIONS = {
    "Россия":"RU", "США":"US", "Великобритания":"GB", "UK":"GB", "Европа":"EU",
    "СНГ":"CIS", "Global":"GLOBAL", "ОАЭ":"AE", "Саудовская Аравия":"SA",
    "Австралия":"AU", "Австрия":"AT", "Аргентина":"AR", "Бельгия":"BE",
    "Бразилия":"BR", "Вьетнам":"VN", "Германия":"DE", "Гонконг":"HK",
    "Дания":"DK", "Израиль":"IL", "Индия":"IN", "Индонезия":"ID", "Ирландия":"IE",
    "Испания":"ES", "Италия":"IT", "Казахстан":"KZ", "Канада":"CA", "Катар":"QA",
    "Китай":"CN", "Коста-Рика":"CR", "Кувейт":"KW", "Ливан":"LB", "Люксембург":"LU",
    "Малайзия":"MY", "Мексика":"MX", "Нидерланды":"NL", "Норвегия":"NO", "Оман":"OM",
    "Польша":"PL", "Португалия":"PT", "Румыния":"RO", "Сингапур":"SG", "Таиланд":"TH",
    "Тайвань":"TW", "Турция":"TR", "Украина":"UA", "Уругвай":"UY", "Филиппины":"PH",
    "Франция":"FR", "Швейцария":"CH", "Швеция":"SE", "Южная Корея":"KR", "Япония":"JP",
    "ЮАР":"ZA", "Чили":"CL", "Колумбия":"CO", "Перу":"PE", "Новая Зеландия":"NZ",
    "Венгрия":"HU", "Финляндия":"FI", "Чехия":"CZ", "Бахрейн":"BH",
}
CARD_NAMES = {
    "roblox": {"roblox", "roblox gift card", "roblox robux"},
    "steam": {"steam", "steam wallet"},
    "ps": {"playstation", "playstation store", "psn"},
    "xbox": {"xbox gift card", "xbox gift cards"},
    "apple": {"apple gift card", "app store & itunes", "itunes"},
}
VALUE = r"(\d+(?:[.,]\d+)?) ([A-Z]{3}|Robux)"
FOX_CARD = re.compile(r"(.+?) " + VALUE + r" \(([^()]+)\)", re.I)
FAZER_CARD = re.compile(r"(.+?) \(([^()]+)\) · " + VALUE, re.I)


def card_key(row, cfg):
    if (cfg.get("deliveryType") != "code" or cfg.get("fields") or cfg.get("mode") != "direct"
            or cfg.get("currency") != "rub" or cfg.get("qty") != 1):
        return None
    title = row["title"]
    if row["desc"] not in ("Код", "Подарочная карта", ""):
        title += " " + row["desc"]
    if match := FOX_CARD.fullmatch(title):
        name, amount, unit, region = match.groups()
    elif match := FAZER_CARD.fullmatch(title):
        name, region, amount, unit = match.groups()
    else:
        return None
    kind, name = row["kind"], name.casefold()
    if name not in CARD_NAMES.get(kind, set()):
        return None
    region = REGIONS.get(region, region.upper())
    if not re.fullmatch(r"[A-Z]{2}|GLOBAL|CIS|MENA", region):
        return None
    # Store credit and a general Apple Gift Card have different redemption rights.
    if kind == "apple" and name != "apple gift card":
        kind = "itunes"
    return kind, region, unit.upper(), Decimal(amount.replace(",", "."))


def manual_card(row, cfg):
    # Older FoxReload cards predate provider, offers and mode. Retain the original
    # settlement currency and stock policy when adding a second supplier.
    sku = cfg.get("supplier")
    if (not row["active"] or not sku or sku.startswith("fz|") or cfg.get("fazerSku")
            or cfg.get("provider", "FoxReload") != "FoxReload" or len(cfg.get("offers", [])) > 1
            or cfg.get("mode", "direct") not in ("stock", "direct")
            or cfg.get("currency") not in ("rub", "usd")):
        return None
    return card_key(row, dict(cfg, mode="direct", currency="rub"))


def paired_config(fox, fazer):
    first = dict(provider="FoxReload", sku=fox["supplier"], total=fox["total"])
    second = fazer["offers"][0].copy()
    fx = fazer["usdRub"]
    if fox["currency"] == "usd":
        second["total"] = second["fazerTotal"]
        fx = "1"
    offers = sorted([first, second], key=lambda o: Decimal(o["total"]))
    best = offers[0]
    price = retail_price(Decimal(best["total"]), fox["rate"], fox["markup"])
    return dict(fox, offers=offers, price=price, unit=best["total"], mode=fox.get("mode", "direct"),
                fazerSku=fazer["supplier"], usdRub=fx, fazerFee=fazer["fazerFee"], **best)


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
        # Reconcile the previous saved catalogs immediately, before the first network sync.
        with self.shop.db:
            self.reconcile()

    def state(self):
        return dict(**self.settings, running=self.running or self.wake.is_set(), sources=self.status, pairs=self.pairs)

    def configure(self, uid, data):
        require(self.shop.is_admin(uid), "Доступ закрыт")
        brands = data.get("brands")
        require(isinstance(brands, list) and all(k in BRANDS for k in brands))
        markup = decimal(text(data["markup"], 8).replace(",", "."), "0", "1000")
        settings = dict(brands=[k for k in BRANDS if k in brands], markup=str(markup))
        with self.shop.db:
            self.shop.db.execute("INSERT OR REPLACE INTO import_settings VALUES(1,?)", (json.dumps(settings),))
            for kind in BRANDS.keys() - set(brands):
                self.shop.db.execute("""UPDATE products SET feed=NULL
                    WHERE kind=? AND imported IS NOT NULL""", (kind,))
            self.reconcile()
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

    def reconcile(self):
        # feed is the unmodified single-source quote. fox is the customer-facing route.
        db = self.shop.db
        rows = list(db.execute("SELECT * FROM products WHERE fox IS NOT NULL ORDER BY id"))
        manual, primary, configs, targets = set(), {}, {}, {}
        for row in rows:
            if row["imported"]:
                continue
            cfg = json.loads(row["feed"] or row["fox"])
            manual.update(cfg.get(k) for k in ("supplier", "foxSku", "fazerSku"))
            # A manually priced, single-source Fox card can keep its own markup and ID.
            if key := manual_card(row, cfg):
                primary[key] = row
                configs[row["id"]] = cfg
        for row in rows:
            if not row["imported"] or not row["feed"] or row["supplier"] in manual:
                continue
            cfg = json.loads(row["feed"])
            configs[row["id"]] = cfg
            if row["imported"] == "FoxReload" and (key := card_key(row, cfg)):
                primary.setdefault(key, row)
        for row in rows:
            n = row["id"]
            if row["imported"] != "FazerCards" or n not in configs:
                continue
            other = primary.pop(card_key(row, configs[n]), None)
            if other:
                root = other["id"]
                if not other["imported"] and not other["feed"]:
                    db.execute("UPDATE products SET feed=fox WHERE id=?", (root,))
                configs[root] = paired_config(configs[root], configs[n])
                targets[n] = root
        for row in rows:
            n = row["id"]
            if not row["imported"] and n not in configs:
                continue
            target = targets.get(n)
            active = int(n in configs and not target)
            cfg = configs.get(n)
            if target and target != row["merged_into"]:
                self.move_favorites(n, target)
            elif active and row["merged_into"] and row["merged_into"] not in configs:
                self.move_favorites(row["merged_into"], n)
            saved = json.dumps(cfg) if cfg else row["fox"]
            price = cfg["price"] if cfg else row["price"]
            if (active, target, saved, price) != (row["active"], row["merged_into"], row["fox"], row["price"]):
                db.execute("""UPDATE products SET active=?,merged_into=?,fox=?,price=?,version=version+1
                    WHERE id=?""", (active, target, saved, price, n))
        self.pairs = len(targets)

    def move_favorites(self, old, new):
        db = self.shop.db
        db.execute("INSERT OR IGNORE INTO favorites(uid,id) SELECT uid,? FROM favorites WHERE id=?", (new, old))
        db.execute("DELETE FROM favorites WHERE id=?", (old,))

    def publish(self, provider, listings, complete):
        db = self.shop.db
        with db:
            db.execute("BEGIN IMMEDIATE")
            existing = {r["supplier"]: r for r in db.execute("SELECT * FROM products WHERE imported=?", (provider,))}
            reserved = {r[0] for r in db.execute("SELECT supplier FROM products WHERE imported IS NULL")}
            for sku, args in listings.items():
                if sku in reserved:
                    continue
                old = existing.get(sku)
                if old is None:
                    db.execute("""INSERT INTO products(title,desc,cat,kind,price,supplier,fox,imported,active,feed)
                        VALUES(?,?,?,?,?,?,?,?,1,?)""", (*args, provider, args[-1]))
                elif args[:4] != tuple(old[k] for k in ("title","desc","cat","kind")) or old["feed"] != args[-1]:
                    db.execute("""UPDATE products SET title=?,desc=?,cat=?,kind=?,feed=?,version=version+?
                        WHERE id=?""", (*args[:4], args[-1], old["active"], old["id"]))
            if complete:
                for sku, old in existing.items():
                    if old["feed"] and sku not in listings:
                        db.execute("UPDATE products SET feed=NULL WHERE id=?", (old["id"],))
            self.reconcile()
        return self.shop.one("SELECT count(*) FROM products WHERE imported=? AND feed IS NOT NULL", provider)[0]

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
