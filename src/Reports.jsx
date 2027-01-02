import React, { useEffect, useState } from "react";
import { request } from "./store";
import { styles } from "./art";

const money = n => (n / 100).toLocaleString("ru-RU") + " ₽";
const periods = [[1, "Сегодня"], [7, "7 дней"], [30, "30 дней"], [0, "Всё время"]];

function Cost({ order, refresh }) {
  const [value, set] = useState(order.cost == null ? "" : String(order.cost / 100));
  const [error, fail] = useState("");
  async function save(e) {
    e.preventDefault();
    try {
      await request("saveCost", { number: order.number, cost: value });
      refresh();
    } catch (e) { fail(e.message); }
  }
  return <form className="cost-form" onSubmit={save}>
    <label>№{order.number} · {order.title} · {money(order.amount)}
      <input placeholder="Закупка в ₽" inputMode="decimal" required value={value}
        onChange={e => set(e.target.value)} />
    </label>
    <button className="secondary">Сохранить</button>
    {error && <small role="alert">{error}</small>}
  </form>;
}

export function Profit() {
  const [days, period] = useState(7);
  const [seq, reload] = useState(0);
  const [data, set] = useState(null);
  const [error, fail] = useState("");
  useEffect(() => {
    let active = true;
    set(null);
    fail("");
    request("profit", { days }).then(r => active && set(r)).catch(e => active && fail(e.message));
    return () => { active = false; };
  }, [days, seq]);
  return <>
    <div className="quick periods">
      {periods.map(([n, name]) => <button key={n} aria-pressed={days === n}
        onClick={() => period(n)}>{name}</button>)}
    </div>
    {!data ? <small>{error || "Загрузка…"}</small> : <>
      <section className="metric">
        <small>Валовая прибыль</small>
        <strong>{money(data.profit)}</strong>
        <div>Выдано {data.done} · В работе {data.pending}</div>
      </section>
      <div className="figures">
        <div>Выручка <b>{money(data.sales)}</b></div>
        <div>Себестоимость <b>{money(data.cost)}</b></div>
        <div>Возвраты · {data.refunds} <b>{money(data.refunded)}</b></div>
        {data.unpriced > 0 && <div>Без себестоимости <b>{money(data.unpriced)}</b></div>}
      </div>
      {Object.keys(data.providers).length > 0 && <>
        <h4>Прибыль по источникам</h4>
        <div className="figures">
          {Object.entries(data.providers).map(([name, row]) =>
            <div key={name}>{name} · {row.done} <b>{money(row.profit)}</b></div>)}
        </div>
      </>}
      <small>По дате заказа, МСК. Выручка по балансу магазина до вычета промобонусов и комиссий вывода. Заказы без себестоимости исключены из прибыли.</small>
      {data.missing.length > 0 && <>
        <h4>Себестоимость вручную</h4>
        {data.missing.map(o => <Cost key={o.number} order={o} refresh={() => reload(seq + 1)} />)}
      </>}
    </>}
  </>;
}

export function Imports({ state, run }) {
  const [brands, select] = useState(state.brands);
  const [markup, set] = useState(state.markup);
  return <>
    <div className="figures">
      {["FoxReload", "FazerCards"].map(name => {
        const info = state.sources[name];
        return <section key={name}>
          <div>{name}<b>{info ? info.count + " предложений" : "…"}</b></div>
          {info && <small>{new Date(info.time).toLocaleString("ru-RU")}
            {info.rate && " · 1 $ = " + info.rate + " ₽"}</small>}
          {info?.error && <p role="alert">Неполное обновление · {info.error}</p>}
        </section>;
      })}
    </div>
    <div className="figures">
      <div>Объединено пар <b>{state.pairs}</b></div>
      <small>При покупке проверяем остатки, баланс и стоимость в рублях. Выбираем самое дешёвое доступное предложение.</small>
    </div>
    <h4>Направления</h4>
    <div className="brand-picker">
      {["roblox", "steam", "ps", "xbox", "apple"].map(k =>
        <button key={k} aria-pressed={brands.includes(k)}
          onClick={() => select(brands.includes(k) ? brands.filter(v => v !== k) : [...brands, k])}>
          {styles[k][3]}
        </button>)}
    </div>
    <label>Наценка, %
      <input inputMode="decimal" value={markup} onChange={e => set(e.target.value)} />
    </label>
    <small>Обновление каждые 30 минут. Новые товары сразу поступают в продажу. Если снять выбор, импортированные позиции этого направления скроются. Ручные карточки и Steam по логину управляются отдельно.</small>
    <button className="primary" disabled={state.running} onClick={() => run("imports", { brands, markup })}>
      {state.running ? "Обновление…" : "Сохранить и обновить"}
    </button>
  </>;
}
