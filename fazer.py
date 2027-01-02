"""FazerCards v2. Only the server reads the reseller key."""
import asyncio
import json
import os
import re
from decimal import Decimal
from pathlib import Path

import aiohttp

from fox import Offer, decimal, finish, lot_cost, product, update
from shopdb import Invalid, now, number, require, text

BASE = "https://api.fzr.cards/api/v2"
KEY_FILE = Path(__file__).resolve().parent.parent / "fazercards-key.txt"
# Resource, category identifier, offer identifier, order kind.
LINES = {
    "giftcards": ("cards", "category_id", "card_id", "gift_card"),
    "gamekeys": ("keys", "game_id", "key_id", "game_key"),
    "topups": ("offers", "category_id", "offer_id", "topup"),
}


def key():
    try:
        token = os.getenv("FAZERCARDS_API_KEY", "").strip() or KEY_FILE.read_text("utf-8-sig").strip()
        if token.isascii() and token.isprintable() and " " not in token:
            return token
    except (OSError, UnicodeError):
        pass
    return ""


def split_sku(value):
    parts = text(value, 128).split("|")
    require(len(parts) == 4 and parts[0] == "fz" and parts[1] in LINES and all(parts))
    return parts[1:]


class Rejected(Invalid):
    """Definitive first-attempt refusal, never used for ambiguous responses."""


def recipient_fields(fields):
    # Reuse the same restricted set of fields as FoxReload.
    raw = dict(id="topup", name="", price=1, currency="usd", deliveryType="direct_topup",
               requiredNoteFields=[], noteFieldTypes={}, noteFieldOptions={})
    for field in fields:
        name = text(field["key"], 64)
        require(name not in raw["requiredNoteFields"])
        require(not re.search(r"password|secret|token|otp|2fa|парол|cvv|recovery|cookie", str(field.get("label")), re.I))
        typ = field.get("type", "text")
        require(typ in ("text", "string", "select", "email", "integer", "number"))
        raw["requiredNoteFields"].append(name)
        raw["noteFieldTypes"][name] = "string" if typ == "text" else typ
        raw["noteFieldOptions"][name] = [
            {"label": str(o.get("label", o["value"])), "value": str(o["value"])}
            for o in field.get("options") or []
        ]
    return product(raw)["fields"]


def codes_from(order, qty):
    payload = order.get("payload") or {}
    codes = order.get("cards") or order.get("keys") or payload.get("cards") or payload.get("keys")
    require(isinstance(codes, list) and len(codes) == qty, "Сверь выдачу FazerCards")
    result = []
    for row in codes:
        if isinstance(row, dict):
            code = row.get("code") or row.get("key") or row.get("card_code")
            if row.get("pin"):
                code = text(code, 10000) + "\nPIN: " + str(row["pin"])
        else:
            code = row
        result.append(text(code, 10000))
    require(len(set(result)) == qty, "Повтор кода FazerCards")
    return result


class Fazer:
    def __init__(self, client):
        self.client = client

    async def api(self, path, *, params=None, body=None, idem=None):
        token = key()
        require(token, "Проверь fazercards-key.txt на сервере")
        headers = {"X-API-Key": token, "Accept": "application/json"}
        if body is not None:
            require(idem)
            headers["Idempotency-Key"] = idem
        try:
            async with self.client.request(
                "POST" if body is not None else "GET", BASE + path, params=params,
                headers=headers, json=body, allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=18 if body is not None else 9)
            ) as response:
                status = response.status
                data = json.loads(await response.read(), parse_float=str)
        except (aiohttp.ClientError, TimeoutError, ValueError):
            raise Invalid("Нет ответа FazerCards. Повтори проверку позже") from None
        require(isinstance(data, dict), "Неизвестный ответ FazerCards")
        if status not in (200, 201) or data.get("ok") is not True:
            message = {401: "FazerCards отклонил API-ключ", 403: "Проверь подписку и доступ FazerCards",
                       429: "Лимит запросов FazerCards"}.get(status, f"Ошибка FazerCards HTTP {status}")
            if status in (400, 401, 403, 404, 422) and data.get("ok") is False and not data.get("order"):
                raise Rejected(message)
            raise Invalid(message)
        return data

    async def check(self):
        profile = await self.api("/me")
        require(profile.get("subscriptionActive") is not False, "Подписка FazerCards неактивна")
        data = await self.api("/giftcards", params={"limit": "1"})
        require(isinstance(data.get("items"), list), "Нет каталога FazerCards")
        return {"ok": True, "categories": len(data["items"])}

    async def probe(self):
        try:
            await self.check()
            print("Twine FazerCards: access and catalog verified", flush=True)
        except Invalid as exc:
            print("Twine FazerCards:", str(exc), flush=True)
        except Exception as exc:
            print("Twine FazerCards: check failed", type(exc).__name__, flush=True)

    async def search(self, p):
        line = p.get("line")
        require(line in LINES)
        if p.get("category"):
            return {"products": await self.products(line, text(p["category"], 120))}
        query = text(p.get("query"), 100).casefold()
        cursor = text(p.get("cursor", ""), 2048, False)
        result = []
        # Bound each search and allow continuation for large catalogs.
        async with asyncio.timeout(12):
            for _ in range(5):
                params = {"limit": "500"}
                if cursor:
                    params["cursor"] = cursor
                data = await self.api("/" + line, params=params)
                for row in data["items"]:
                    cid = row[LINES[line][1]]
                    name = " · ".join(filter(None, (row["name"], row.get("region"), row.get("platform"))))
                    if query in name.casefold() or query == cid.casefold():
                        result.append(dict(id=cid, name=name, note=row.get("note", "")))
                cursor = data["meta"].get("next_cursor") if data["meta"].get("has_more") else ""
                if result or not cursor:
                    break
        return {"categories": result, "cursor": cursor or ""}

    async def products(self, line, category):
        resource, group, item, kind = LINES[line]
        data = await self.api(f"/{line}/{resource}", params={group: category})
        require(data[group] == category and data["kind"] == kind, "Категория FazerCards изменилась")
        topup = line == "topups"
        fields = recipient_fields(data["fields"]) if topup else []
        label = "Пополнение" if topup else "Ключ игры" if line == "gamekeys" else "Подарочная карта"
        title = " · ".join(filter(None, (data.get("name") or data.get("GameName"),
                                         data.get("region"), data.get("platform"))))
        result = []
        for row in data["keys" if line == "gamekeys" else "offers"]:
            if not row.get(item):
                continue
            try:
                sku = "|".join(("fz", line, category, row[item]))
                split_sku(sku)
                unit = decimal(row["price_usd"])
                require(unit == unit.quantize(Decimal("0.0001")))
                stock = 1 if topup else number(row["stock"], 0, 2**53)
                minimum = number(row.get("min_order_quantity", 1))
                maximum = 1 if topup else min(100, number(row.get("max_order_quantity", 100), 1, 2**53))
                require(min(stock, maximum) >= minimum)
                result.append(dict(supplier=sku, name=title + " · " + row["name"], label=label,
                                   currency="usd", unit=str(unit), stock=stock, minimum=minimum,
                                   maximum=maximum, deliveryType="direct_topup" if topup else "code",
                                   fields=fields))
            except (Invalid, KeyError, TypeError):
                continue
        return result

    async def offer(self, sku, currency, qty):
        line, category, _ = split_sku(sku)
        require(currency == "usd")
        matches = [r for r in await self.products(line, category) if r["supplier"] == sku]
        require(len(matches) == 1, "Товар недоступен в FazerCards")
        row = matches[0]
        require(row["minimum"] <= qty <= min(row["maximum"], row["stock"]),
                "Проверь остаток и количество FazerCards")
        return Offer(sku, currency, qty, str(lot_cost(row["unit"], qty)), row["deliveryType"], row["fields"])

    async def funded(self, total):
        wallet = await self.api("/balance")
        return wallet.get("currency") == "USD" and decimal(wallet["balance"], "0") >= decimal(total)

    async def advance(self, shop, job, config):
        n, sku, qty = job["number"], config["sku"], config["qty"]
        line, category, item = split_sku(sku)
        _, group, field, kind = LINES[line]
        remote = job["remote"]
        if remote:
            require(re.fullmatch(r"ord-[0-9]+", remote))
            data = await self.api("/orders/" + remote)
        else:
            request = {group: category, field: item}
            if kind == "topup":
                request["fields"] = {k: str(v) for k, v in json.loads(job["note"]).items()}
            else:
                request["quantity"] = qty
            first = job["phase"] == "queued"
            if first:
                # The endpoint charges on POST and has no price ceiling parameter.
                try:
                    live = await self.offer(sku, "usd", qty)
                    valid = (decimal(live.total) == decimal(config["fazerTotal"]) and
                             live.fields == config["fields"] and live.delivery_type == config["deliveryType"]
                             and await self.funded(live.total))
                except Invalid:
                    # No POST has been attempted, so releasing the reservation is safe.
                    valid = False
                if not valid:
                    finish(shop, n, "cancelled", "Условия закупки изменились. Средства возвращены.")
                    return
            else:
                require(job["phase"] == "creating" and job["attempts"] < 5,
                        "Сверь заказ в FazerCards по ключу операции")
            update(shop, n, phase="creating", attempts=0 if first else job["attempts"])
            try:
                data = await self.api("/" + line + "/order", body=request, idem=job["idem"])
            except Rejected:
                if not first:
                    raise
                finish(shop, n, "cancelled", "FazerCards отклонил заказ. Средства возвращены.")
                return
        order = data["order"]
        oid = order["id"]
        require(re.fullmatch(r"ord-[0-9]+", oid) and (not remote or oid == remote))
        if not remote:
            update(shop, n, phase="poll", remote=oid, due=now()+4000, attempts=0, issue="")
        require(order.get("kind") == kind, "Сверь тип заказа FazerCards")
        payload = order.get("payload") or {}
        for source in (order, payload):
            for k, expected in ((group, category), (field, item), ("quantity", qty)):
                require(k not in source or str(source[k]) == str(expected), "Сверь состав заказа FazerCards")
        status = order["status"]
        if status in ("failed", "cancelled", "refunded", "refund"):
            require(not any(src.get(k) for src in (order, payload) for k in ("cards", "keys")),
                    "Возможна частичная выдача FazerCards")
            finish(shop, n, "cancelled", "Заказ отменён. Средства возвращены на баланс.")
        elif status == "completed":
            if kind == "topup":
                delivery = "Пополнение выполнено"
            else:
                codes = codes_from(order, qty)
                stock = shop.one("SELECT uid FROM orders WHERE number=?", n)[0] is None
                delivery = codes if stock else "\n".join(codes)
            finish(shop, n, "done", delivery)
        else:
            require(status in ("pending", "processing", "queued"), "Проверь статус FazerCards")
            update(shop, n, due=now()+(5000 if now()-job["created"] < 60000 else 30000),
                   attempts=0, issue="")
