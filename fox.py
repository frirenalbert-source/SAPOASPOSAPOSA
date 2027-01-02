"""FoxReload wholesale API and durable fulfillment for a single shop worker."""
import asyncio
import json
import math
import os
import re
import secrets
import socket
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, ROUND_CEILING
from pathlib import Path
from typing import Protocol

import aiohttp

from shopdb import Invalid, number, require, text, now

BASE="https://public-api.foxreload.com/api"
KEY_FILE=Path(__file__).resolve().parent.parent/"foxreload-key.txt"
KINDS={"code":"Код","direct_topup":"Прямое пополнение","esim":"eSIM"}
REJECTED={"OFFER_PRICE_NOT_MATCHED","OFFER_NOT_ENOUGH_QUANTITY","INVALID_ORDER_ITEM_IDENTITY",
          "INVALID_ORDER_ITEM_QUANTITY","ORDER_ITEM_QUANTITY_NOT_MULTIPLE",
          "ORDER_ITEM_QUANTITY_TOO_HIGH","ORDER_ITEM_QUANTITY_TOO_LOW","ORDER_ITEM_NOTE_FIELD_INVALID",
          "ORDER_ITEM_NOTE_FIELD_MISSING","ORDER_ITEM_NOTE_FIELD_UNKNOWN","ORDER_ITEM_NOTE_FIELD_REJECTED"}


def key():
    try:
        value=os.getenv("FOXRELOAD_API_KEY","").strip() or KEY_FILE.read_text("utf-8-sig").strip()
        if value.isascii() and value.isprintable() and " " not in value:
            return value
    except (OSError,UnicodeError):
        pass
    return ""


def decimal(value,minimum="0.000001",maximum="999999999999"):
    try:
        value=str(value).strip().replace(",",".")
        require(re.fullmatch(r"[0-9]{1,12}(?:[.][0-9]{1,10})?",value),"Некорректное число")
        n=Decimal(value)
        require(Decimal(minimum)<=n<=Decimal(maximum),"Проверь цену, курс и наценку")
        return n
    except InvalidOperation:
        raise Invalid("Некорректная цена") from None


def lot_cost(unit, qty):
    cost = (decimal(unit) * number(qty)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    require(cost > 0, "Нет закупочной цены")
    return cost


def retail_price(cost, rate, markup):
    value = cost * (100 + decimal(markup, "0", "10000")) / (100 * decimal(rate))
    return number(int(value.to_integral_value(rounding=ROUND_CEILING)))


def quote(unit, qty, rate, markup):
    cost = lot_cost(unit, qty)
    return str(cost), retail_price(cost, rate, markup)


def ident(value):
    require(isinstance(value,str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}",value),"Некорректный ID")
    return value


def product(raw):
    kind=raw.get("deliveryType")
    fields=[]
    for name in raw.get("requiredNoteFields") or []:
        require(not re.search(r"password|secret|token|otp|2fa|парол|cvv|recovery|cookie",name,re.I),"Такой тип данных не поддерживается")
        typ=raw.get("noteFieldTypes",{}).get(name,"string")
        options=raw.get("noteFieldOptions",{}).get(name,[])
        require(typ in ("string","integer","number","email","select") and (options or typ!="select"))
        require(0<len(name)<=64 and name not in ("__proto__","constructor","prototype"))
        fields.append(dict(name=name,type=typ,options=[dict(label=o["label"],value=o["value"]) for o in options]))
    require(kind in KINDS and len(fields)<=10,"Способ выдачи не поддерживается")
    require(kind!="direct_topup" or fields,"Поставщик не указал поля получателя")
    return dict(supplier=ident(raw["id"]),name=raw["name"],unit=str(decimal(raw.get("price"))),
        currency=raw["currency"],stock=raw.get("quantity",0),minimum=raw.get("orderMinQuantity",1),
        maximum=raw.get("orderMaxQuantity"),deliveryType=kind,fields=fields,label=KINDS[kind])


def note_for(fields,values):
    require(isinstance(values,dict))
    result={}
    for f in fields:
        name=f["name"]
        v=text(values.get(name,""),128)
        if f["options"]:
            require(v in [o["value"] for o in f["options"]],"Проверь выбор получателя")
        if f["type"]=="integer":
            require(re.fullmatch(r"-?\d{1,18}",v),"Ожидается целое число")
            v=int(v)
        elif f["type"]=="number":
            v=float(v.replace(",","."))
            require(math.isfinite(v))
        elif f["type"]=="email":
            require(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",v),"Проверь адрес почты")
        result[name]=v
    return result


class RemoteError(Invalid):
    def __init__(self,status,code=None,reason=None):
        self.status=status
        self.code=code
        super().__init__(reason or {0:"Сбой соединения с FoxReload",401:"FoxReload отклонил API-ключ",403:"Проверь права ключа и разрешённые IP",
            404:"Товар или заказ не найден",422:"FoxReload не принял параметры",429:"Лимит запросов FoxReload"}.get(status,f"FoxReload вернул HTTP {status}"))


@dataclass(frozen=True)
class Offer:
    """A read-only quote for an available lot, including all supplier fees."""
    sku: str
    currency: str
    qty: int
    total: str
    delivery_type: str
    fields: list


class Supplier(Protocol):
    async def offer(self, sku: str, currency: str, qty: int) -> Offer:
        """Check availability and limits. Raise Invalid if unavailable."""
        ...

    async def advance(self, shop, job, config: dict) -> None:
        """Reconcile the pinned order using job['idem'] and config['sku']."""
        ...


class Fox:
    def __init__(self,client):
        self.client=client
        self.providers = {}
        self.register("FoxReload", self, {})

    def register(self, name: str, adapter: Supplier, skus: dict[str, str]):
        # Trusted, explicit catalog ID -> equivalent SKU. Never match by title.
        require(name and name not in self.providers)
        self.providers[name] = (adapter, dict(skus))

    async def advance(self, shop, job, config):
        await advance_fox(shop, self, job, config)

    async def api(self,path,currency="rub",params=None,body=None,post=False):
        # Retry only reads. Creation and payment use durable reconciliation instead.
        for attempt in range(3):
            try:
                return await self.send(path,currency,params,body,post)
            except RemoteError as exc:
                if exc.status not in (0,408,500,502,503,504,520,521,522,523,524,525,526):
                    raise
                print("Twine FoxReload:",str(exc),"attempt",attempt+1,flush=True)
                if post or attempt==2:
                    raise
                await asyncio.sleep(0.5*(attempt+1))

    async def send(self,path,currency,params,body,post):
        token=key()
        require(token,"Добавь foxreload-key.txt в корень сервера")
        require(currency in ("rub","usd"),"Выбери RUB или USD")
        headers={"X-API-Key":token,"X-Currency":currency,"X-Language":"ru","Accept":"application/json"}
        try:
            async with self.client.request("POST" if post else "GET",BASE+path,params=params,
                    json=body,headers=headers,allow_redirects=False,timeout=aiohttp.ClientTimeout(total=18 if post else 8)) as r:
                try:
                    data=json.loads(await r.read(),parse_float=str)
                except (ValueError,UnicodeError):
                    if r.status in (200,201):
                        raise RemoteError(0,reason="FoxReload вернул ответ без JSON") from None
                    raise RemoteError(r.status) from None
                if r.status not in (200,201):
                    raise RemoteError(r.status,data.get("code") if isinstance(data,dict) else None)
                return data
        except asyncio.TimeoutError:
            raise RemoteError(0,reason="Истекло время ожидания FoxReload") from None
        except aiohttp.ClientSSLError:
            raise RemoteError(0,reason="Ошибка TLS при подключении к FoxReload") from None
        except aiohttp.ClientConnectorError as exc:
            reason="Не удалось найти адрес FoxReload в DNS" if isinstance(exc.os_error,socket.gaierror) else "Не удалось подключиться к FoxReload"
            raise RemoteError(0,reason=reason) from None
        except aiohttp.ClientError:
            raise RemoteError(0) from None

    async def search(self,p):
        q=text(p.get("query"),128)
        currency=p.get("currency","rub")
        require(len(q)>=2,"Нужно минимум 2 символа")
        if q.startswith("product_"):
            raw=[await self.api("/products/"+ident(q),currency)]
        else:
            raw=await self.api("/products/search",currency,{"query":q,"limit":35,"withStockOnly":"true"})
        found=[]
        for row in raw:
            try:
                item=product(row)
                if item["currency"]==currency:
                    found.append(item)
            except Invalid:
                continue
        return {"products":found}

    async def offer(self, sku, currency, qty):
        current = product(await self.api("/products/"+sku, currency))
        require(current["stock"] >= qty >= current["minimum"] and
                (current["maximum"] is None or qty <= current["maximum"]),
                "Недостаточно товара или неверное количество")
        total = lot_cost(current["unit"], qty)
        return Offer(current["supplier"], current["currency"], qty, str(total),
                     current["deliveryType"], current["fields"])

    async def pricing(self, p, *, payable=False):
        from fazer import split_sku
        pid, currency, qty = text(p["supplier"], 128), p["currency"], number(p["qty"])
        primary_fazer = pid.startswith("fz|")
        fox_sku = p.get("foxSku") if primary_fazer else pid
        fazer_sku = pid if primary_fazer else p.get("fazerSku")
        if fox_sku:
            ident(fox_sku)
        settings = {}
        if fazer_sku:
            split_sku(fazer_sku)
            require("FazerCards" in self.providers, "FazerCards не подключён")
            fx = decimal(p.get("usdRub")) if currency == "rub" else Decimal(1)
            fee = decimal(p.get("fazerFee", "0"), "0", "100")
            settings = dict(fazerSku=fazer_sku, usdRub=str(fx), fazerFee=str(fee))
            if primary_fazer and fox_sku:
                settings["foxSku"] = fox_sku
        kind, fields, mode = p["deliveryType"], p["fields"], p.get("mode", "direct")
        require(currency in ("rub", "usd") and kind in KINDS)
        require(kind != "esim" or qty == 1, "Для eSIM выбери одну позицию")
        require(mode == "direct" or (mode == "stock" and kind == "code" and not fields),
                "Склад доступен только для кодов без данных получателя")

        async def check(name, adapter, sku):
            native = "usd" if name == "FazerCards" else currency
            async with asyncio.timeout(12):
                offer = await adapter.offer(sku, native, qty)
                if name == "FazerCards" and payable:
                    require(await adapter.funded(offer.total), "Недостаточно средств у поставщика")
                if name == "FoxReload" and payable and fazer_sku:
                    balances = await self.api("/access/me/balances/", currency)
                    require(any(b["currency"] == currency and decimal(b["available"], "0") >= decimal(offer.total)
                                for b in balances), "Недостаточно средств у поставщика")
            require(offer.sku == sku and offer.currency == native and number(offer.qty) == qty,
                    "Несовпадение товара, валюты или количества")
            require(offer.delivery_type == kind and offer.fields == fields,
                    "Условия выдачи изменились. Выбери товар заново")
            cost = decimal(offer.total)
            require(cost == cost.quantize(Decimal("0.0001")), "Проверь точность цены")
            result = dict(provider=name, sku=sku)
            if name == "FazerCards":
                result["fazerTotal"] = format(cost, ".4f")
                cost = (cost * fx * (100 + fee) / 100).quantize(Decimal("0.0001"), rounding=ROUND_CEILING)
            return dict(result, total=format(cost, ".4f"))

        checks = {}
        for name, (adapter, mapping) in self.providers.items():
            sku = fox_sku if adapter is self else mapping.get(pid)
            if name == "FazerCards":
                sku = fazer_sku
            if sku:
                checks[name] = check(name, adapter, sku)
        results = await asyncio.gather(*checks.values(), return_exceptions=True)
        offers = []
        for name, result in zip(checks, results):
            if isinstance(result, dict):
                offers.append(result)
            elif not isinstance(result, Invalid):
                # Log only the exception type. API errors may contain secrets.
                print("Twine quote failed", name, type(result).__name__, flush=True)
        if not offers:
            if len(results) == 1 and isinstance(results[0], Invalid):
                raise results[0]
            raise Invalid("Нет доступных предложений. Повтори расчёт позже")
        # gather preserves registration order, so FoxReload wins ties.
        offers.sort(key=lambda r: Decimal(r["total"]))
        best = offers[0]
        cost = Decimal(best["total"])
        price = retail_price(cost, p["rate"], p["markup"])
        unit = cost / qty
        return dict(supplier=pid, currency=currency, qty=qty, rate=str(decimal(p["rate"])),
                    markup=str(decimal(p["markup"], "0", "10000")), price=price,
                    unit=format(unit, ".4f"), deliveryType=kind, fields=fields, mode=mode,
                    offers=offers, **settings, **best)

    async def replenish(self,shop,p,confirm):
        item=number(p["id"])
        version=number(p["version"])
        row=shop.one("SELECT fox FROM products WHERE id=? AND version=?",item,version)
        require(row and row["fox"],"Обнови карточку товара")
        cfg=json.loads(row["fox"])
        require(cfg.get("mode")=="stock","Сначала сохрани режим склада")
        packs=number(p["packs"],1,50)
        if confirm:
            request=text(p["request"],80)
            if shop.one("SELECT 1 FROM orders WHERE uid IS NULL AND request=?",request):
                return
        quote=await self.pricing(dict(cfg,qty=cfg["qty"]*packs), payable=confirm)
        if not confirm:
            return dict(id=item,version=version,packs=packs,qty=quote["qty"],currency=quote["currency"],
                        total=quote["total"],provider=quote["provider"],sku=quote["sku"],
                        offers=quote["offers"],fazerTotal=quote.get("fazerTotal"),request=secrets.token_urlsafe(24))
        require(all(p.get(k)==quote.get(k) for k in ("total","currency","qty","provider","sku","fazerTotal")),
                "Предложение изменилось. Рассчитай закупку заново")
        shop.restock(item,version,request,quote)

    async def prepare(self,shop,uid,action,p):
        if action.startswith("fox") or action == "save":
            require(shop.is_admin(uid), "Доступ закрыт")
        if action in ("foxFazerCheck", "foxFazerSearch"):
            cards, _ = self.providers["FazerCards"]
            try:
                async with asyncio.timeout(13):
                    return await cards.check() if action == "foxFazerCheck" else await cards.search(p)
            except TimeoutError:
                raise Invalid("FazerCards не ответил вовремя") from None
        if action in ("foxStockQuote","foxStockBuy"):
            return await self.replenish(shop,p,action=="foxStockBuy")
        if action=="foxCheck":
            await self.api("/access/me")
            return {"ok":True}
        if action=="foxSearch":
            return await self.search(p)
        if action=="foxQuote":
            return await self.pricing(p)
        if action=="foxRetry":
            with shop.db:
                shop.db.execute("""UPDATE fox_jobs SET due=0
                    WHERE number=? AND phase!='closed'""",(number(p["number"]),))
            return
        if action=="save" and p.get("fox"):
            config=await self.pricing(p["fox"])
            require(config["price"]==p["price"] and config["total"]==p["fox"]["total"],"Цена изменилась. Пересчитай стоимость")
            p.update(fox=config,supplier=config["supplier"])
        if action=="buy":
            p.pop("_quoted",None)
            if shop.one("SELECT 1 FROM orders WHERE uid=? AND request=?",uid,text(p.get("request"),80)):
                return
            row=shop.one("SELECT * FROM products WHERE id=? AND active",number(p.get("id")))
            require(row and row["version"]==p.get("version") and row["price"]==p.get("price"),"Обнови каталог")
            if row["fox"]:
                require(shop.one("SELECT balance FROM users WHERE id=?",uid)[0]>=row["price"],"Недостаточно средств на балансе")
                config=json.loads(row["fox"])
                p["note"]=note_for(config["fields"],p.get("note",{}))
                if config.get("mode")=="stock" and shop.available(row["id"])>=config["qty"]:
                    return
                current=await self.pricing(config, payable=True)
                p["_quoted"]=current
                if current["total"]!=config["total"]:
                    with shop.db:
                        shop.db.execute("UPDATE products SET price=?,fox=?,version=version+1 WHERE id=? AND version=?",
                          (current["price"],json.dumps(current),row["id"],row["version"]))
                    raise Invalid("Цена изменилась. Открой товар заново")
        return None


def update(shop,n,**values):
    with shop.db:
        shop.db.execute("UPDATE fox_jobs SET "+",".join(k+"=?" for k in values)+" WHERE number=?",(*values.values(),n))


def finish(shop,n,status,message):
    shop.action(shop.owner,"resolve",dict(number=n,status=status,delivery=message),automatic=True)


def validate_order(order,job,config):
    oid=ident(order["id"])
    require(not job["remote"] or oid==job["remote"])
    require(order.get("idempotencyKey")==job["idem"] and order.get("isMock") is False)
    require(order.get("currency")==config["currency"] and order.get("paymentProvider") is None)
    require(decimal(order["price"])==decimal(config["total"]))
    items=order["items"]
    require(items and all(i["product"]["id"]==config.get("sku",config["supplier"]) for i in items))
    require(sum(i["quantity"] for i in items)==config["qty"])
    if config.get("wallet"):
        require(all(i.get("note") == json.loads(job["note"]) for i in items),
                "Сверь логин Steam у поставщика")
    return oid


async def advance(shop,fox,job):
    cfg = json.loads(job["config"])
    name = cfg.get("provider", "FoxReload")
    require(name in fox.providers, "Выбранный поставщик отключён. Проверь заказ")
    adapter, _ = fox.providers[name]
    await adapter.advance(shop, job, cfg)


async def advance_fox(shop, fox, job, cfg):
    n=job["number"]
    cur=cfg["currency"]
    oid=job["remote"]
    phase=job["phase"]
    if not oid:
        if phase=="creating":
            found=await fox.api("/orders/",cur,{"idempotencyKey":job["idem"],"limit":2})
            matches=[r for r in found["items"] if r.get("idempotencyKey")==job["idem"]]
            require(len(matches)<=1)
            if matches:
                oid=ident(matches[0]["id"])
            elif job["attempts"]>=5:
                raise Invalid("Проверь создание заказа у поставщика")
        if not oid:
            request=dict(itemId=cfg.get("sku",cfg["supplier"]),quantity=cfg["qty"],totalPrice=cfg["total"])
            note=json.loads(job["note"])
            if note:
                request["note"]=note
            update(shop,n,phase="creating")
            try:
                order=await fox.api("/orders/",cur,body={"items":[request],"idempotencyKey":job["idem"]},post=True)
            except RemoteError as e:
                if phase=="queued" and ((e.status==400 and e.code in REJECTED) or e.status==422):
                    finish(shop,n,"cancelled","Поставщик отклонил параметры заказа. Средства возвращены на баланс.")
                    return
                raise
            oid=ident(order["id"])
        update(shop,n,remote=oid,phase="poll",due=now()+1800,attempts=0,issue="")
        return
    order=await fox.api("/orders/"+ident(oid),cur)
    validate_order(order,job,cfg)
    status=order["status"]
    path="/orders/"+oid
    if status=="active" and phase!="paying":
        update(shop,n,phase="paying",due=now()+5000)
        try:
            await fox.api(path+"/pay",cur,post=True)
        except RemoteError as e:
            if e.code=="BALANCE_NOT_ENOUGH":
                update(shop,n,phase="poll",issue="Недостаточный баланс FoxReload",due=now()+60000)
                return
            raise
        update(shop,n,attempts=0,issue="",due=now()+3500)
        return
    if status in ("cancelled","failed","refunded"):
        require(not any(i.get("externalData") or i.get("fulfillmentStatus")=="completed" for i in order["items"]),
                "Частичная выдача, нужна сверка")
        finish(shop,n,"cancelled","Заказ не выполнен. Средства возвращены на баланс магазина.")
        return
    if status=="completed":
        parts=[]
        require(not order.get("refundedAmount") or Decimal(str(order["refundedAmount"]))==0,"Проверь возврат поставщика")
        for item in order["items"]:
            require(item.get("fulfillmentStatus")=="completed" and not item.get("error"),"Проверь частичную выдачу")
            data=item["externalData"]
            require(isinstance(data,list) and all(isinstance(v,str) and v.strip() for v in data))
            require(data or cfg["deliveryType"]=="direct_topup","Нет кода выдачи")
            parts.extend(data)
            if cfg["deliveryType"]=="esim" and item.get("externalId"):
                parts.append("ICCID "+item["externalId"])
        stock=shop.one("SELECT uid FROM orders WHERE number=?",n)[0] is None
        finish(shop,n,"done",parts if stock else ("\n".join(parts) or "Пополнение выполнено"))
        return
    require(status in ("paid","processing","active"),"Требуется проверка у поставщика")
    issue="Сверь оплату в FoxReload" if status=="active" and phase=="paying" else ""
    update(shop,n,due=now()+(5000 if now()-job["created"]<60000 else 30000),issue=issue,attempts=0)


async def worker(shop,fox,runtime):
    while True:
        job=shop.one("SELECT * FROM fox_jobs WHERE phase!='closed' AND due<=? ORDER BY due,number LIMIT 1",now())
        if not job:
            await asyncio.sleep(1)
            continue
        n=job["number"]
        try:
            await advance(shop,fox,job)
            row=shop.one("SELECT status,uid FROM orders WHERE number=?",n)
            if row["uid"] is not None and row["status"]!="pending" and runtime.get("bot"):
                user=row["uid"]
                try:
                    await runtime["bot"].send_message(user,f"Заказ №{n} обновлён. Результат в разделе «Покупки» Twine Shop.")
                except Exception:
                    pass
        except Exception as e:
            attempts=job["attempts"]+1
            reason=str(e) if isinstance(e,Invalid) else "Проверь ответ поставщика"
            update(shop,n,due=now()+min(300,4*2**min(attempts,7))*1000,issue=reason,attempts=attempts)
        await asyncio.sleep(2.1)
