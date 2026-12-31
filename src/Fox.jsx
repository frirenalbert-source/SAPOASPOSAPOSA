import React, { useState } from "react";
import { Search, RefreshCw, CheckCircle2 } from "lucide-react";
import { request, rubles } from "./store";

export function FoxPicker({ configured, select, usdOnly = false }) {
  const [query, change] = useState(""),
    [currency, choose] = useState(usdOnly ? "usd" : "rub");
  const [results, show] = useState([]),
    [status, tell] = useState(""),
    [busy, setBusy] = useState(false);
  async function load(search) {
    setBusy(true);
    show([]);
    tell(search ? "Ищем товары…" : "Проверяем доступ…");
    try {
      if (search) {
        const data = await request("foxSearch", {
          query: query.trim(),
          currency,
        });
        show(data.products);
        tell(
          data.products.length
            ? "Выбери товар и настрой цену"
            : "Нет подходящих товаров. Попробуй другое название или ID.",
        );
      } else {
        await request("foxCheck");
        tell("Ключ работает. FoxReload подтвердил доступ.");
      }
    } catch (e) {
      tell(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="fox-panel">
        <b>{configured ? "Ключ на сервере" : "Ожидаем ключ"}</b>
        <small>
          {configured
            ? "Проверь доступ к каталогу и балансу перед публикацией."
            : "Загрузи foxreload-key.txt в /home/container на сервере."}
        </small>
        <button disabled={busy} onClick={() => load(false)}>
          <RefreshCw size={16} />
          Проверить подключение
        </button>
      </div>
      <label>
        Валюта закупки
        <select
          disabled={busy || usdOnly}
          value={currency}
          onChange={(e) => {
            choose(e.target.value);
            show([]);
            tell("");
          }}
        >
          <option value="rub">RUB · рубли</option>
          <option value="usd">USD · доллары</option>
        </select>
      </label>
      <label>
        Название или ID товара
        <input
          value={query}
          placeholder="Steam, Roblox, product_…"
          onChange={(e) => change(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !busy && query.trim().length > 1)
              load(true);
          }}
        />
      </label>
      <button
        className="primary"
        disabled={busy || query.trim().length < 2}
        onClick={() => load(true)}
      >
        <Search size={18} />
        Найти товары
      </button>
      <small role="status">{status}</small>
      {results.map((r) => (
        <button
          className="fox-result"
          key={r.supplier}
          onClick={() => select(r)}
        >
          <b>{r.name}</b>
          <small>
            {r.label} · В наличии {r.stock} · Мин. {r.minimum}
          </small>
          <strong>
            {r.unit} {r.currency.toUpperCase()}
          </strong>
        </button>
      ))}
    </>
  );
}

export function FazerPicker({ configured, select }) {
  const [line, setLine] = useState("giftcards");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState({});
  const [rows, setRows] = useState(null);
  const [status, tell] = useState("");
  const [busy, wait] = useState(false);

  function reset() {
    setPage({});
    setRows(null);
    tell("");
  }

  async function load(params) {
    wait(true);
    tell("Запрашиваем FazerCards…");
    try {
      if (!params) {
        await request("foxFazerCheck");
        tell("Доступ к каталогу подтверждён");
        return;
      }
      const result = await request("foxFazerSearch", { line, query: query.trim(), ...params });
      if (params.category) {
        setRows(result.products);
        tell(result.products.length ? "Выбери товар" : "Нет доступных предложений");
      } else {
        setPage(result);
        setRows(null);
        tell(result.categories.length ? "Выбери категорию" : "Совпадений на этой странице нет");
      }
    } catch (e) {
      tell(e.message);
    } finally {
      wait(false);
    }
  }

  return (
    <>
      <div className="fox-panel">
        <b>{configured ? "Ключ на сервере" : "Ожидаем fazercards-key.txt"}</b>
        <button disabled={busy} onClick={() => load()}>
          <RefreshCw size={16} /> Проверить подключение
        </button>
      </div>
      <label>
        Раздел каталога
        <select value={line} disabled={busy} onChange={(e) => { setLine(e.target.value); reset(); }}>
          <option value="giftcards">Подарочные карты</option>
          <option value="topups">Игровые пополнения</option>
          <option value="gamekeys">Ключи игр</option>
        </select>
      </label>
      <label>
        Игра, бренд или ID категории
        <input value={query} disabled={busy} placeholder="Roblox, Steam, PUBG…"
          onChange={(e) => { setQuery(e.target.value); reset(); }}
          onKeyDown={(e) => { if (e.key === "Enter" && query.trim() && !busy) load({}); }} />
      </label>
      <button className="primary" disabled={busy || !query.trim()} onClick={() => load({})}>
        <Search size={18} /> Найти товары
      </button>
      <small role="status">{status}</small>
      {rows ? (
        <>
          <button disabled={busy} onClick={() => { setRows(null); tell("Выбери категорию"); }}>
            К списку категорий
          </button>
          {rows.map((r) => (
            <button key={r.supplier} className="fox-result" disabled={busy} onClick={() => select(r)}>
              <b>{r.name}</b>
              <small>{r.label} · {r.deliveryType === "code" ? "В наличии " + r.stock : "По ID"}</small>
              <strong>{r.unit} USD</strong>
            </button>
          ))}
        </>
      ) : (
        <>
          {page.categories?.map((row) => (
            <button key={row.id} className="fox-result" disabled={busy}
              onClick={() => load({ category: row.id })}>
              <b>{row.name}</b>
              {row.note && <small>{row.note}</small>}
            </button>
          ))}
          {page.cursor && <button disabled={busy} onClick={() => load({ cursor: page.cursor })}>
            Искать дальше
          </button>}
        </>
      )}
    </>
  );
}

function Offers({ quote }) {
  const offers = quote.offers || [{ provider: "FoxReload", total: quote.total }];
  return (
    <div className="offers">
      <small>{offers.length > 1 ? "Предложения за весь заказ" : "Закупка"}</small>
      {offers.map(({ provider, total, fazerTotal }, index) => (
        <div key={provider} className="line">
          <span>{provider}{!index && offers.length > 1 && " · Выбрано"}</span>
          <div>
            <b>{total} {quote.currency.toUpperCase()}</b>
            {fazerTotal && (quote.currency !== "usd" || fazerTotal !== total) &&
              <small>Спишется {fazerTotal} USD</small>}
          </div>
        </div>
      ))}
    </div>
  );
}

export function Pricing({ item, pick, toast, link }) {
  const [busy, wait] = useState(false);
  const f = item.fox;
  const primaryFazer = f.supplier.startsWith("fz|");
  const other = primaryFazer ? "FoxReload" : "FazerCards";
  const linked = primaryFazer ? f.foxSku : f.fazerSku;
  function update(k, v) {
    pick({ ...item, fox: { ...f, [k]: v, total: null }, price: 0 });
  }
  async function refresh() {
    wait(true);
    try {
      const next = await request("foxQuote", { ...f, qty: Number(f.qty) });
      pick({ ...item, fox: next, price: next.price });
    } catch (e) {
      toast(e.message);
    } finally {
      wait(false);
    }
  }
  const currency = f.currency.toUpperCase();
  return (
    <div className="fox-panel">
      <b>Автоматическая закупка</b>
      <small>{primaryFazer ? "FazerCards" : "FoxReload"} · {f.supplier}</small>
      {f.deliveryType !== "esim" && (
        <>
          {linked && <small>{other} · {linked}</small>}
          <button disabled={busy} onClick={() => link(primaryFazer ? "linkFox" : "linkFazer")}>
            {linked ? "Заменить товар" : "Сравнить цены"} · {other}
          </button>
          {linked && <button disabled={busy}
            onClick={() => update(primaryFazer ? "foxSku" : "fazerSku", "")}>
            Отключить {other}
          </button>}
          <small>Сверь регион, номинал, издание и способ выдачи перед привязкой.</small>
        </>
      )}
      {(primaryFazer || f.fazerSku) && (
        <>
          {currency === "RUB" && <label>
            Курс закупки · ₽ за 1 USD
            <input disabled={busy} inputMode="decimal" placeholder="Укажи свой курс"
              value={f.usdRub ?? ""} onChange={(e) => update("usdRub", e.target.value)} />
          </label>}
          <label>
            Комиссия пополнения FazerCards, %
            <input disabled={busy} inputMode="decimal" value={f.fazerFee ?? "0"}
              onChange={(e) => update("fazerFee", e.target.value)} />
          </label>
        </>
      )}
      <small>
        Средняя цена за единицу · {f.unit} {currency}
      </small>
      <label>
        Количество за одну покупку
        <input
          disabled={busy}
          type="number"
          min="1"
          value={f.qty}
          onChange={(e) => update("qty", e.target.value)}
        />
      </label>
      <label>
        Сколько {currency} приносит 1 ⭐
        <input
          disabled={busy}
          inputMode="decimal"
          placeholder="Твой курс после комиссий"
          value={f.rate}
          onChange={(e) => update("rate", e.target.value)}
        />
      </label>
      <label>
        Наценка, %
        <input
          disabled={busy}
          inputMode="decimal"
          placeholder="Например, 15"
          value={f.markup}
          onChange={(e) => update("markup", e.target.value)}
        />
      </label>
      <button
        className="primary"
        disabled={busy || !f.rate || !f.qty || f.markup === ""}
        onClick={refresh}
      >
        {busy ? "Считаем…" : "Рассчитать цену"}
      </button>
      {f.total && (
        <>
          <Offers quote={f} />
          {linked && f.offers?.length === 1 && <small role="status">
            Второе предложение недоступно. Проверь остаток, количество и поля получателя.
          </small>}
          <b className="money">Продажа · {rubles(item.price)}</b>
        </>
      )}
      {f.deliveryType === "code" && !f.fields.length && (
        <label>
          Когда закупать
          <select
            disabled={busy}
            value={f.mode || "direct"}
            onChange={(e) =>
              pick({ ...item, fox: { ...f, mode: e.target.value } })
            }
          >
            <option value="direct">При покупке</option>
            <option value="stock">Сначала со склада</option>
          </select>
        </label>
      )}
      <small>
        {f.mode === "stock"
          ? "Готовые коды выдаются сразу. Если их не хватит, магазин выберет самое дешёвое доступное предложение. Для пополнения склада сохрани и открой карточку снова."
          : "После оплаты покупателем магазин выберет самое дешёвое доступное предложение. Сохранение карточки бесплатно."}
      </small>
    </div>
  );
}

export function Stock({ product, run, toast }) {
  const [packs, change] = useState("1"),
    [quote, setQuote] = useState(null),
    [busy, wait] = useState(false);
  const last = product.restock,
    pending = last?.status === "pending";
  async function calculate() {
    wait(true);
    try {
      setQuote(
        await request("foxStockQuote", {
          id: product.id,
          version: product.version,
          packs: Number(packs),
        }),
      );
    } catch (e) {
      toast(e.message);
    } finally {
      wait(false);
    }
  }
  async function confirm() {
    wait(true);
    try {
      await run("foxStockBuy", quote, () => {
        setQuote(null);
        toast("Закупка в очереди");
      });
    } finally {
      wait(false);
    }
  }
  return (
    <section className="fox-panel">
      <b>Склад · {product.available} шт.</b>
      <small>
        Хватит на {Math.floor(product.available / product.fox.qty)} покупок по{" "}
        {product.fox.qty} шт.
      </small>
      {last && (
        <>
          <small>
            Закупка №{last.number} · {last.provider} · {last.qty} шт. · {last.total}{" "}
            {last.currency.toUpperCase()} ·{" "}
            {
              {
                done: "Получено",
                cancelled: "Отменено",
                pending: "В обработке",
              }[last.status]
            }
          </small>
          {last.remote && <small>{last.remote}</small>}
          {last.issue && <small role="alert">{last.issue}</small>}
        </>
      )}
      {pending ? (
        <button
          onClick={() =>
            run("foxRetry", { number: last.number }, () =>
              toast("Проверка запланирована"),
            )
          }
        >
          Проверить статус
        </button>
      ) : (
        product.fox.mode === "stock" && (
          <>
            <label>
              На сколько покупок пополнить
              <input
                type="number"
                min="1"
                max="50"
                value={packs}
                disabled={busy}
                onChange={(e) => {
                  change(e.target.value);
                  setQuote(null);
                }}
              />
            </label>
            {!quote ? (
              <button
                disabled={
                  busy || !Number.isInteger(+packs) || +packs < 1 || +packs > 50
                }
                onClick={calculate}
              >
                {busy ? "Проверяем цену…" : "Рассчитать закупку"}
              </button>
            ) : (
              <>
                <Offers quote={quote} />
                <small>
                  {product.title} · {quote.qty} шт. Коды поступят на склад.
                  Деньги спишутся с баланса {quote.provider} после подтверждения.
                </small>
                <button className="primary" disabled={busy} onClick={confirm}>
                  {busy
                    ? "Отправляем…"
                    : "Закупить за " +
                      quote.total +
                      " " +
                      quote.currency.toUpperCase()}
                </button>
                <button disabled={busy} onClick={() => setQuote(null)}>
                  Отмена
                </button>
              </>
            )}
          </>
        )
      )}
    </section>
  );
}

export function Recipient({ fields, note, setNote }) {
  return fields.map((f) => {
    const props = {
      value: note[f.name] || "",
      onChange: (e) => setNote({ ...note, [f.name]: e.target.value }),
    };
    return (
      <label key={f.name}>
        {{
          player_id: "ID игрока",
          server_id: "ID сервера",
          username: "Имя пользователя",
          email: "Электронная почта",
          uid: "UID игрока",
        }[f.name] || f.name}
        {f.options.length ? (
          <select {...props}>
            <option value="">Выбери значение</option>
            {f.options.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        ) : (
          <input
            {...props}
            type={f.type === "email" ? "email" : "text"}
            maxLength={128}
            inputMode={
              ["integer", "number"].includes(f.type) ? "decimal" : "text"
            }
          />
        )}
      </label>
    );
  });
}
