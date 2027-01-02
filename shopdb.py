import re
import json
import secrets
import sqlite3
import time
from decimal import Decimal, ROUND_HALF_UP


class Invalid(Exception):
    pass


def require(ok, message="Проверь данные"):
    if not ok:
        raise Invalid(message)


def number(n, low=1, high=1000000):
    require(type(n) is int and low <= n <= high)
    return n


def text(s, limit, required=True):
    require(isinstance(s, str) and len(s)<=limit and (not required or s.strip()))
    return s.strip()


def now():
    return int(time.time()*1000)


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript("""
    PRAGMA journal_mode=WAL;
    PRAGMA foreign_keys=ON;
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, balance INTEGER DEFAULT 0 CHECK(balance>=0), ref INTEGER REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, title TEXT, desc TEXT, cat INTEGER, kind TEXT, price INTEGER, active INTEGER, version INTEGER DEFAULT 1, supplier TEXT);
    CREATE TABLE IF NOT EXISTS favorites(uid INTEGER, id INTEGER REFERENCES products(id),PRIMARY KEY(uid,id));
    CREATE TABLE IF NOT EXISTS orders(number INTEGER PRIMARY KEY, uid INTEGER, item INTEGER, title TEXT, desc TEXT, kind TEXT, price INTEGER, recipient TEXT, time INTEGER, status TEXT, delivery TEXT DEFAULT '', request TEXT, supplier TEXT, UNIQUE(uid,request));
    CREATE TABLE IF NOT EXISTS ledger(id INTEGER PRIMARY KEY, uid INTEGER, amount INTEGER, label TEXT, time INTEGER);
    CREATE TABLE IF NOT EXISTS invoices(payload TEXT PRIMARY KEY,uid INTEGER,amount INTEGER,time INTEGER,charge TEXT UNIQUE,checkout TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS codes(code TEXT PRIMARY KEY, amount INTEGER, remaining INTEGER, active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS used(code TEXT, uid INTEGER, PRIMARY KEY(code,uid));
    CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY, uid INTEGER, msg TEXT, time INTEGER, reply TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS import_settings(id INTEGER PRIMARY KEY CHECK(id=1), config TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS manual_costs(number INTEGER PRIMARY KEY REFERENCES orders(number), kopecks INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS steam_settings(
        id INTEGER PRIMARY KEY CHECK(id=1), markup TEXT NOT NULL, enabled INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS orders_uid ON orders(uid,number);
    CREATE INDEX IF NOT EXISTS ledger_uid ON ledger(uid,id);
    CREATE TABLE IF NOT EXISTS fox_jobs(number INTEGER PRIMARY KEY REFERENCES orders(number),
        config TEXT NOT NULL, note TEXT NOT NULL, idem TEXT NOT NULL UNIQUE, remote TEXT UNIQUE,
        phase TEXT DEFAULT 'queued', created INTEGER, due INTEGER DEFAULT 0,
        attempts INTEGER DEFAULT 0, issue TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS inventory(
        id INTEGER PRIMARY KEY, item INTEGER NOT NULL REFERENCES products(id),
        source INTEGER NOT NULL REFERENCES orders(number), code TEXT NOT NULL UNIQUE,
        sold INTEGER REFERENCES orders(number));
    CREATE INDEX IF NOT EXISTS available_codes ON inventory(item,id) WHERE sold IS NULL;
    CREATE INDEX IF NOT EXISTS inventory_sales ON inventory(sold);
    CREATE UNIQUE INDEX IF NOT EXISTS stock_request ON orders(request) WHERE uid IS NULL;
    CREATE UNIQUE INDEX IF NOT EXISTS stock_pending ON orders(item) WHERE uid IS NULL AND status='pending';
    """)
    columns = {r[1] for r in db.execute("PRAGMA table_info(products)")}
    for column in ("fox", "imported"):
        if column not in columns:
            db.execute(f"ALTER TABLE products ADD COLUMN {column} TEXT")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS managed_sku ON products(supplier) WHERE imported IS NOT NULL")
    if "feed" not in columns:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("ALTER TABLE products ADD COLUMN feed TEXT")
            db.execute("ALTER TABLE products ADD COLUMN merged_into INTEGER REFERENCES products(id)")
            db.execute("UPDATE products SET feed=fox WHERE imported IS NOT NULL AND active=1")
    return db


class Shop:
    def __init__(self, path, owner, admins=()):
        self.db = connect(path)
        self.owner = owner
        self.admins = frozenset(admins) | {owner}

    def is_admin(self, uid):
        return type(uid) is int and uid > 0 and uid in self.admins

    def rows(self, query, *args):
        return [dict(row) for row in self.db.execute(query,args)]

    def one(self, query, *args):
        return self.db.execute(query,args).fetchone()

    def register(self, uid, name):
        with self.db:
            self.db.execute("""INSERT INTO users(id,name) VALUES(?,?)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name""",(uid,name))

    def credit(self, uid, amount, label):
        require(self.db.execute("UPDATE users SET balance=balance+? WHERE id=? AND balance+?>=0",
                                (amount,uid,amount)).rowcount,"Недостаточно средств на балансе")
        self.db.execute("INSERT INTO ledger(uid,amount,label,time) VALUES(?,?,?,?)",(uid,amount,label,now()))

    def checkout(self, uid, payload, currency, amount, checkout_id):
        if currency!='XTR':
            return False
        with self.db:
            return bool(self.db.execute("""UPDATE invoices SET checkout=? WHERE uid=? AND payload=? AND amount=?
                AND time>? AND charge IS NULL AND (checkout IS NULL OR checkout=?)""",
                (checkout_id,uid,payload,amount,now()-900000,checkout_id)).rowcount)

    def paid(self, uid, payload, currency, amount, charge):
        with self.db:
            if self.one("SELECT 1 FROM invoices WHERE charge=?",charge):
                return False
            require(currency=='XTR' and charge and self.db.execute("""UPDATE invoices SET charge=?
                WHERE uid=? AND payload=? AND amount=? AND charge IS NULL AND checkout IS NOT NULL""",
                (charge,uid,payload,amount)).rowcount,"Несоответствие счёта")
            self.credit(uid,amount,"Telegram Stars")
            return True

    def available(self,item):
        return self.one("SELECT count(*) FROM inventory WHERE item=? AND sold IS NULL",item)[0]

    def stock_job(self,item):
        return self.one("""SELECT number,status,phase,remote,issue,config FROM orders
            JOIN fox_jobs USING(number) WHERE item=? AND uid IS NULL ORDER BY number DESC LIMIT 1""",item)

    def restock(self,item,version,request,config):
        # A stock purchase uses the same durable supplier queue, without a buyer or Stars.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.one("SELECT 1 FROM orders WHERE uid IS NULL AND request=?",request):
                return
            product=self.one("SELECT * FROM products WHERE id=? AND version=?",item,version)
            require(product,"Карточка изменилась. Обнови каталог")
            last=self.stock_job(item)
            require(not last or last["status"]!="pending","Закупка уже выполняется")
            n=self.db.execute("""INSERT INTO orders(uid,item,title,price,time,status,request,supplier)
                VALUES(NULL,?,?,0,?,'pending',?,?)""",
                (item,product["title"],now(),request,config["sku"])).lastrowid
            self.db.execute("INSERT INTO fox_jobs(number,config,note,idem,created) VALUES(?,?,'{}',?,?)",
                (n,json.dumps(config),"stock-"+secrets.token_hex(16),now()))

    def profit(self, uid, days):
        require(self.is_admin(uid), "Доступ закрыт")
        require(type(days) is int and days in (1, 7, 30, 0))
        # Moscow calendar dates. Allocate stock costs only when the codes sell.
        day, offset = 86400000, 10800000
        start = ((now()+offset)//day-days+1)*day-offset if days else 0
        rows = self.rows("""SELECT o.number,o.title,o.price,o.status,j.config,m.kopecks
            FROM orders o LEFT JOIN fox_jobs j USING(number) LEFT JOIN manual_costs m USING(number)
            WHERE o.uid IS NOT NULL AND o.time>=? ORDER BY o.number DESC""", start)
        stock = {}
        for r in self.db.execute("""SELECT i.sold,j.config,count(*) AS used FROM inventory i
                JOIN orders o ON o.number=i.sold JOIN fox_jobs j ON j.number=i.source
                WHERE o.time>=? GROUP BY i.sold,i.source""", (start,)):
            stock.setdefault(r["sold"], []).append((json.loads(r["config"]),r["used"]))
        report = dict(sales=0, cost=0, done=0, pending=0, refunds=0, refunded=0,
                      unpriced=0, missing=[], providers={})
        for row in rows:
            amount = row["price"] * 120
            if row["status"] == "cancelled":
                report["refunds"] += 1
                report["refunded"] += amount
                continue
            if row["status"] != "done":
                report["pending"] += 1
                continue
            report["done"] += 1
            report["sales"] += amount
            n = row["number"]
            parts = [(json.loads(row["config"]),None)] if row["config"] else stock.get(n, [])
            sources = {c.get("provider","FoxReload") for c,_ in parts}
            label = " + ".join(sorted(sources)) or "Вручную"
            cost = row["kopecks"]
            if parts and all(c.get("currency") == "rub" and c.get("total") for c,_ in parts):
                total = sum(Decimal(c["total"]) * (Decimal(used)/c["qty"] if used else 1)
                            for c,used in parts)
                cost = int((total*100).to_integral_value(rounding=ROUND_HALF_UP))
            else:
                report["missing"].append(dict(number=n,title=row["title"],amount=amount,cost=cost))
            if cost is None:
                report["unpriced"] += amount
                continue
            report["cost"] += cost
            group = report["providers"].setdefault(label, dict(done=0, profit=0))
            group["done"] += 1
            group["profit"] += amount - cost
        report["profit"] = report["sales"] - report["unpriced"] - report["cost"]
        return report

    def save_cost(self, uid, p):
        require(self.is_admin(uid), "Доступ закрыт")
        n = number(p.get("number"))
        cost = text(p.get("cost"), 14).replace(",", ".")
        require(re.fullmatch(r"[0-9]{1,10}(?:[.][0-9]{1,2})?", cost), "Проверь сумму в рублях")
        require(self.one("SELECT 1 FROM orders WHERE uid IS NOT NULL AND number=? AND status='done'", n))
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO manual_costs VALUES(?,?)",(n,int(Decimal(cost)*100)))

    def steam_settings(self):
        row = self.one("SELECT markup,enabled FROM steam_settings WHERE id=1")
        return dict(row) if row else dict(markup="2", enabled=1)

    def buy_steam(self, uid, request, login, config):
        # Only called with a server-side quote. Steam has no editable product row.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.one("SELECT 1 FROM orders WHERE uid=? AND request=?", uid, request):
                return
            desc = f'{config["qty"]} {config["wallet"]}'
            n = self.db.execute("""INSERT INTO orders(uid,title,desc,kind,price,recipient,time,status,request,supplier)
                VALUES(?,'Пополнение Steam',?,'steam',?,?,?,'pending',?,?)""",
                (uid, desc, config["price"], login, now(), request, config["sku"])).lastrowid
            self.credit(uid, -config["price"], f"Заказ №{n}")
            self.db.execute("INSERT INTO fox_jobs(number,config,note,idem,created) VALUES(?,?,?,?,?)",
                (n, json.dumps(config), json.dumps({"login": login}), "twine-"+secrets.token_hex(16), now()))

    def catalog(self, *, admin=False):
        products=self.rows("""SELECT id,title,desc,cat,kind,price,active,version,supplier,fox,imported
            FROM products WHERE merged_into IS NULL ORDER BY active DESC,
            row_number() OVER (PARTITION BY active,kind ORDER BY id),id""" if admin else
            """SELECT id,title,desc,cat,kind,price,active,version,fox FROM products WHERE active=1
            ORDER BY row_number() OVER (PARTITION BY kind ORDER BY id),id""")
        for product in products:
            if product["fox"]:
                info=json.loads(product["fox"])
                product["fox"]=info if admin else {"fields":info["fields"],"deliveryType":info["deliveryType"]}
                if admin:
                    if product["imported"]:
                        continue
                    product["available"]=self.available(product["id"])
                    job=self.stock_job(product["id"])
                    if job:
                        status=dict(job)
                        cfg=json.loads(status.pop("config"))
                        product["restock"]=dict(status,provider=cfg.get("provider","FoxReload"),qty=cfg["qty"],total=cfg["total"],currency=cfg["currency"])
        return products

    def state(self, uid, *, customer_only=False, reuse_catalog=False):
        admin=not customer_only and self.is_admin(uid)
        user=dict(self.one("SELECT id,name,balance FROM users WHERE id=?",uid))
        state=dict(**user,admin=admin,products=None if reuse_catalog else self.catalog(admin=admin),
            favorites=[r[0] for r in self.db.execute("SELECT id FROM favorites WHERE uid=?",(uid,))],
            orders=self.rows("SELECT number,title,desc,kind,price,time,status,recipient,delivery FROM orders WHERE uid=? ORDER BY number DESC",uid),
            payments=self.rows("SELECT amount,label,time FROM ledger WHERE uid=? AND amount>0 ORDER BY id DESC",uid),
            tickets=self.rows("SELECT * FROM tickets WHERE uid=? ORDER BY id DESC",uid))
        if admin:
            state.update(allOrders=self.rows("""SELECT orders.*,fox_jobs.phase,fox_jobs.remote,fox_jobs.issue,fox_jobs.idem,
                coalesce(json_extract(fox_jobs.config,'$.provider'),'FoxReload') AS provider,
                EXISTS(SELECT 1 FROM inventory WHERE sold=orders.number) AS fromStock
                FROM orders LEFT JOIN fox_jobs USING(number) WHERE uid IS NOT NULL ORDER BY status='pending' DESC,number DESC"""),
                inbox=self.rows("SELECT * FROM tickets ORDER BY reply='' DESC,id DESC"),
                codes=self.rows("SELECT * FROM codes ORDER BY rowid DESC"),
                stats=dict(users=self.one("SELECT count(*) FROM users")[0],
                sales=self.one("SELECT coalesce(sum(price),0) FROM orders WHERE uid IS NOT NULL AND status='done'")[0]))
        return state

    def action(self, uid, action, p, *, automatic=False):
        sql=self.db.execute
        if action in ('save','code','disable','resolve','reply'):
            require(self.is_admin(uid),"Доступ закрыт")
        with self.db:
            sql("BEGIN IMMEDIATE")
            if action=='favorite':
                i=number(p.get('id'))
                require(self.one("SELECT 1 FROM products WHERE id=? AND active",i))
                if not sql("DELETE FROM favorites WHERE uid=? AND id=?",(uid,i)).rowcount:
                    sql("INSERT INTO favorites VALUES(?,?)",(uid,i))
            elif action=='save':
                require(p.get('kind') in ('telegram','premium','steam','stars','roblox','spotify','apple','ps','xbox','discord','netflix'))
                require(p.get('active') in (0,1))
                args=(text(p.get('title'),50),text(p.get('desc'),80),number(p.get('cat'),1,4),
                    p['kind'],number(p.get('price')),int(p['active']),text(p.get('supplier',''),128,False),
                    json.dumps(p["fox"]) if p.get("fox") else None)
                if p.get('id'):
                    last=self.stock_job(p["id"])
                    if self.available(p["id"]) or (last and last["status"]=="pending"):
                        old=json.loads(self.one("SELECT fox FROM products WHERE id=?",p["id"])[0])
                        cfg=p.get("fox") or {}
                        require(all(old[k]==cfg.get(k) for k in ("supplier","qty","deliveryType","fields")),
                            "Нельзя менять состав товара, пока есть запас или закупка")
                    require(sql("""UPDATE products SET title=?,desc=?,cat=?,kind=?,price=?,active=?,supplier=?,fox=?,imported=NULL,
                        feed=NULL,version=version+1 WHERE id=? AND version=? AND merged_into IS NULL""",(*args,number(p['id']),number(p.get('version')))).rowcount,
                        "Товар изменился. Обнови каталог")
                else:
                    sql("INSERT INTO products(title,desc,cat,kind,price,active,supplier,fox) VALUES(?,?,?,?,?,?,?,?)",args)
            elif action=='topup':
                amount=number(p.get('amount'),50,10000)
                payload=secrets.token_urlsafe(24)
                sql("INSERT INTO invoices(payload,uid,amount,time) VALUES(?,?,?,?)",(payload,uid,amount,now()))
                return payload
            elif action=='buy':
                key=text(p.get('request'),80)
                if self.one("SELECT 1 FROM orders WHERE uid=? AND request=?",uid,key):
                    return
                item=self.one("SELECT * FROM products WHERE id=? AND active=1",number(p.get('id')))
                require(item and item['version']==p.get('version') and item['price']==p.get('price'),"Товар изменился. Обнови каталог")
                recipient=(json.dumps(p["note"],ensure_ascii=False) if p["note"] else "") if item['fox'] else text(p.get('recipient',''),64,item['cat']!=4)
                n=sql("""INSERT INTO orders(uid,item,title,desc,kind,price,recipient,time,status,request,supplier)
                     VALUES(?,?,?,?,?,?,?,?,'pending',?,?)""",
                     (uid,item['id'],item['title'],item['desc'],item['kind'],item['price'],recipient,now(),key,item['supplier'])).lastrowid
                self.credit(uid,-item['price'],f"Заказ №{n}")
                if item["fox"]:
                    cfg=json.loads(item["fox"])
                    if cfg.get("mode")=="stock":
                        codes=self.rows("SELECT id,code FROM inventory WHERE item=? AND sold IS NULL ORDER BY id LIMIT ?",item["id"],cfg["qty"])
                        if len(codes)==cfg["qty"]:
                            sql("UPDATE orders SET status='done',delivery=? WHERE number=?",("\n".join(c["code"] for c in codes),n))
                            self.db.executemany("UPDATE inventory SET sold=? WHERE id=?",[(n,c["id"]) for c in codes])
                            return
                        require(p.get("_quoted"),"Склад изменился. Повтори покупку")
                    # prepare() discards client input and supplies the live winning quote.
                    selected=p["_quoted"]
                    sql("UPDATE orders SET supplier=? WHERE number=?",(selected["sku"],n))
                    sql("INSERT INTO fox_jobs(number,config,note,idem,created) VALUES(?,?,?,?,?)",
                        (n,json.dumps(selected),json.dumps(p["note"]),"twine-"+secrets.token_hex(16),now()))
            elif action=='resolve':
                n=number(p.get('number'))
                order=self.one("SELECT * FROM orders WHERE number=? AND status='pending'",n)
                require(order,"Заказ уже обработан")
                status=p.get('status')
                require(status in ('done','cancelled'))
                if self.one("SELECT 1 FROM fox_jobs WHERE number=?",n):
                    require(automatic,"Заказ обрабатывается поставщиком")
                    sql("UPDATE fox_jobs SET phase='closed',issue='' WHERE number=?",(n,))
                if order["uid"] is None:
                    require(automatic)
                    if status=="done":
                        cfg=json.loads(self.one("SELECT config FROM fox_jobs WHERE number=?",n)[0])
                        codes=p["delivery"]
                        require(isinstance(codes,list) and len(codes)==cfg["qty"],"Сверь количество кодов у поставщика")
                        for code in codes:
                            require(sql("INSERT OR IGNORE INTO inventory(item,source,code) VALUES(?,?,?)",
                                (order["item"],n,text(code,200000))).rowcount,"Повтор кода. Сверь выдачу у поставщика")
                    sql("UPDATE orders SET status=? WHERE number=?",(status,n))
                    return
                delivery=text(p.get('delivery',''),200000 if automatic else 1500,status=='done')
                sql("UPDATE orders SET status=?,delivery=? WHERE number=?",(status,delivery,n))
                if status=='cancelled':
                    self.credit(order['uid'],order['price'],f"Возврат за заказ №{n}")
            elif action in ('code','redeem','disable'):
                code=text(p.get('code'),20).upper()
                require(re.fullmatch('[A-Z0-9]{3,20}',code),"Проверь код")
                if action=='code':
                    require(sql("INSERT OR IGNORE INTO codes(code,amount,remaining) VALUES(?,?,?)",
                        (code,number(p.get('amount')),number(p.get('limit')))).rowcount,"Код уже существует")
                elif action=='disable':
                    sql("UPDATE codes SET active=0 WHERE code=?",(code,))
                else:
                    require(sql("UPDATE codes SET remaining=remaining-1 WHERE code=? AND remaining>0 AND active=1",(code,)).rowcount,
                        "Промокод недействителен")
                    require(sql("INSERT OR IGNORE INTO used VALUES(?,?)",(code,uid)).rowcount,"Код уже использован")
                    self.credit(uid,self.one("SELECT amount FROM codes WHERE code=?",code)[0],"Промокод "+code)
            elif action=='ticket':
                sql("INSERT INTO tickets(uid,msg,time) VALUES(?,?,?)",(uid,text(p.get('msg'),800),now()))
            elif action=='reply':
                require(sql("UPDATE tickets SET reply=? WHERE id=? AND reply=''",(text(p.get('reply'),1000),number(p.get('id')))).rowcount)
            else:
                raise Invalid("Неизвестная операция")
