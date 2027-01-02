import React, { useEffect, useState } from "react";
import { ArrowUpRight, Send } from "lucide-react";
import { request, rubles } from "./store";

export function Login({ onSuccess }) {
  const [link, setLink] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function begin() {
    setError("");
    setPending(true);
    setCode("");
    setLink("");
    try {
      setLink((await request("begin")).link);
    } catch (e) {
      setError(e.message);
    } finally {
      setPending(false);
    }
  }
  useEffect(() => { begin(); }, []);

  async function submit(e) {
    e.preventDefault();
    if (pending || code.length !== 8) return;
    setPending(true);
    setError("");
    try {
      await request("login", { code });
      const state = await request("state");
      if (state.guest) throw Error("Разреши cookies для этого сайта и повтори вход");
      onSuccess(state);
    } catch (e) {
      setError(e.message);
    } finally {
      setPending(false);
    }
  }
  return (
    <form className="web-login" onSubmit={submit}>
      <p>Открой бота Twine Shop и нажми «Запустить». Введи здесь код из сообщения.</p>
      {link && <a className="secondary" href={link} target="_blank" rel="noopener noreferrer">
        <Send size={18} /> Получить код в Telegram <ArrowUpRight size={17} />
      </a>}
      <label>Одноразовый код
        <input value={code} autoComplete="one-time-code" inputMode="numeric"
          onChange={e => setCode(e.target.value.replace(/\D/g, "").slice(0, 8))}
          placeholder="00000000" />
      </label>
      <small>Код действует 5 минут. Никому его не передавай.</small>
      {error && <p role="alert">{error}</p>}
      <button className="primary" type="submit" disabled={pending || code.length !== 8}>
        {pending ? "Подожди…" : "Войти"}
      </button>
      <button type="button" disabled={pending} onClick={begin}>Обновить ссылку</button>
    </form>
  );
}

export function BrowserInvoice({ invoice, onPaid }) {
  const [hint, setHint] = useState("После оплаты вернись сюда. Баланс обновится автоматически.");
  useEffect(() => {
    let active = true;
    let checking = false;
    async function check() {
      if (checking || document.hidden) return;
      if (Date.now() > invoice.until) {
        setHint("Срок счёта истёк. Запроси новый счёт в разделе пополнения.");
        return;
      }
      checking = true;
      try {
        const state = await request("state", { payload: invoice.payload });
        if (active && state.received) onPaid(state);
      } catch {
        if (active) setHint("Ожидаем подтверждения оплаты. Проверим ещё раз.");
      } finally {
        checking = false;
      }
    }
    const timer = setInterval(check, 4000);
    window.addEventListener("focus", check);
    return () => {
      active = false;
      clearInterval(timer);
      window.removeEventListener("focus", check);
    };
  }, [invoice]);
  return (
    <>
      <div className="line">На баланс <b>{rubles(invoice.amount)}</b></div>
      <a className="primary web-invoice" target="_blank" rel="noopener noreferrer" href={invoice.invoice}>
        Оплатить {invoice.amount} ⭐ в Telegram <ArrowUpRight size={18} />
      </a>
      <small role="status">{hint}</small>
    </>
  );
}
