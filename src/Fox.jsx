import React, { useState } from "react";
import { Search, RefreshCw, CheckCircle2 } from "lucide-react";
import { request } from "./store";

export function FoxPicker({ configured, select }) {
  const [query, change] = useState(""),
    [currency, choose] = useState("rub");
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
          disabled={busy}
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

export function Pricing({ item, pick, toast }) {
  const [busy, wait] = useState(false);
  const f = item.fox;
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
      <b>Автовыдача FoxReload</b>
      <small>{f.supplier}</small>
      <small>
        Цена за единицу · {f.unit} {currency}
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
          <small>
            Закупка · {f.total} {currency}
          </small>
          <b className="money">Продажа · {item.price} ⭐</b>
        </>
      )}
      <small>
        После публикации каждая покупка автоматически оплачивается с баланса
        FoxReload. Если закупочная цена изменится, покупатель подтвердит новую
        цену.
      </small>
    </div>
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
