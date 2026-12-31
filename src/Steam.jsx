import React, { useState } from "react";
import { ArrowRight, ShieldCheck } from "lucide-react";
import { siSteam } from "simple-icons";
import { request, rubles } from "./store";

const wallets = {
  RUB: ["₽", "Россия", [100, 500, 1000]],
  KZT: ["₸", "Казахстан", [500, 2500, 5000]],
  UAH: ["₴", "Украина", [50, 250, 500]],
  USD: ["$", "Доллары США", [5, 10, 20]],
};
const fmt = (n) => n.toLocaleString("ru-RU");

export function SteamCard({ onClick }) {
  return (
    <button className="steam-card" onClick={onClick}>
      <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d={siSteam.path} />
      </svg>
      <span>
        <strong>Пополнение Steam</strong>
        <span>По логину · RUB, KZT, UAH, USD</span>
      </span>
      <ArrowRight size={22} />
    </button>
  );
}

export function SteamForm({ state, wallet, run, done, loginRequired }) {
  const [currency, setCurrency] = useState("RUB");
  const [login, setLogin] = useState("");
  const [amount, setAmount] = useState("");
  const [quote, setQuote] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [symbol, region, presets] = wallets[currency];
  const [min, max] = state.steamLimits[currency];
  const valid = login.trim() && Number.isInteger(+amount) && +amount >= min && +amount <= max;

  async function check(e) {
    e.preventDefault();
    if (busy || !valid) return;
    if (state.guest) return loginRequired();
    setBusy(true);
    setError("");
    try {
      setQuote(await request("steamQuote", { login: login.trim(), wallet: currency, amount: +amount }));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  async function pay() {
    if (busy) return;
    setBusy(true);
    await run("steamBuy", { request: quote.request }, done);
    setBusy(false);
  }

  if (quote) {
    const missing = quote.price - state.balance;
    return (
      <>
        <div className="steam-receipt">
          <ShieldCheck size={26} />
          <strong>{quote.login}</strong>
          <span>На кошелёк Steam · {fmt(quote.amount)} {symbol} ({quote.wallet})</span>
        </div>
        <div className="line">К оплате <b>{rubles(quote.price)}</b></div>
        <div className="line">Баланс магазина <b>{rubles(state.balance)}</b></div>
        <small>Проверь логин и валюту кошелька. После зачисления изменить получателя нельзя.</small>
        {missing > 0 ? (
          <button className="primary" onClick={() => wallet(Math.min(10000, missing))}>
            Пополнить баланс за Stars <ArrowRight size={18} />
          </button>
        ) : (
          <button className="primary" disabled={busy} onClick={pay}>
            {busy ? "Оформляем…" : "Оплатить " + rubles(quote.price)}
          </button>
        )}
        <button disabled={busy} onClick={() => setQuote(null)}>Изменить данные</button>
      </>
    );
  }
  return (
    <form className="steam-form" onSubmit={check} onChange={() => setError("")}>
      <label>
        Логин Steam
        <input value={login} onChange={(e) => setLogin(e.target.value)} disabled={busy}
          placeholder="Имя аккаунта" maxLength={64} autoCapitalize="none" autoComplete="off"
          spellCheck={false} autoCorrect="off" />
      </label>
      <small className="form-hint">Укажи логин для входа в Steam. Пароль не нужен.</small>
      <div>
        <p>Валюта кошелька Steam</p>
        <div className="quick" role="group" aria-label="Валюта кошелька">
          {Object.keys(wallets).map((code) => (
            <button type="button" key={code} disabled={busy} aria-pressed={currency === code}
              onClick={() => { if (code !== currency) { setCurrency(code); setAmount(""); setError(""); } }}>
              {code}
            </button>
          ))}
        </div>
      </div>
      <label>
        Сумма пополнения, {symbol} · {region}
        <input type="text" inputMode="numeric" placeholder={`От ${fmt(min)} до ${fmt(max)} ${symbol}`}
          value={amount} maxLength={6} disabled={busy}
          onChange={(e) => { if (/^\d*$/.test(e.target.value)) setAmount(e.target.value); }} />
      </label>
      <div className="quick">
        {presets.map((n) => (
          <button type="button" key={n} disabled={busy} aria-pressed={+amount === n}
            onClick={() => { setAmount(String(n)); setError(""); }}>{fmt(n)} {symbol}</button>
        ))}
      </div>
      {amount && (+amount < min || +amount > max) &&
        <small>Допустимо от {fmt(min)} до {fmt(max)} {symbol}</small>}
      {error && <p role="alert">{error}</p>}
      <button className="primary" type="submit" disabled={!valid || busy}>
        {busy ? "Проверяем логин…" : state.guest ? "Войти для проверки" : "Проверить и узнать цену"}
      </button>
      <small>Сначала покажем цену в рублях. Списание только после подтверждения.</small>
    </form>
  );
}

export function SteamSettings({ settings, run, back }) {
  const [markup, setMarkup] = useState(settings.markup);
  const [enabled, setEnabled] = useState(Boolean(settings.enabled));
  return (
    <>
      <p>FoxReload · закупка в рублях. За 50 ⭐ на баланс магазина поступает 60 ₽.</p>
      <label>Наценка к закупке, %
        <input inputMode="decimal" value={markup} onChange={(e) => setMarkup(e.target.value)} />
      </label>
      <small>Цена округляется вверх с шагом 1,20 ₽. Учитывай бонус 5% за приглашение.</small>
      <label className="line">
        Показывать на главной
        <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
      </label>
      <button className="primary" disabled={!markup}
        onClick={() => run("steamSettings", { markup, enabled }, back)}>Сохранить</button>
    </>
  );
}
