import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Store,
  ChartColumn,
  CloudDownload,
  LayoutGrid,
  Heart,
  ShoppingBag,
  UserRound,
  Plus,
  ArrowUpRight,
  ArrowRight,
  Search,
  SlidersHorizontal,
  Send,
  Gamepad2,
  Crown,
  Gift,
  Palette,
  X,
  Check,
  ChevronRight,
  ShieldCheck,
  Headphones,
  Ticket,
  Wallet,
  Copy,
  ArrowLeft,
  PackageOpen,
  Pencil,
  Sun,
  Moon,
  Sparkles,
  RefreshCw,
  Maximize2,
  LogOut,
} from "lucide-react";
import { FazerPicker, FoxPicker, Pricing, Recipient, Stock } from "./Fox";
import { Profit, Imports } from "./Reports";
import gift from "./gift.png";
import { Art, Star, styles } from "./art";
import { categories, request, rubles, website } from "./store";
import { Login, BrowserInvoice } from "./Browser";
import { SteamCard, SteamForm, SteamSettings } from "./Steam";

const nav = [
  ["Каталог", LayoutGrid],
  ["Избранное", Heart],
  ["Покупки", ShoppingBag],
  ["Профиль", UserRound],
];
const cats = [LayoutGrid, Send, Gamepad2, Crown, Gift];
const sorts = [
  "По умолчанию",
  "Сначала дешевле",
  "Сначала дороже",
  "По названию",
];
const themes = [
  ["night", "Полночь", Moon],
  ["light", "Дневная", Sun],
  ["iris", "Ирис", Sparkles],
];
const fmt = (n) => n.toLocaleString("ru-RU");
const stamp = (t) =>
  new Date(t).toLocaleString("ru", { dateStyle: "short", timeStyle: "short" });
const titles = {
  login: "Вход через Telegram",
  invoice: "Оплата в Telegram",
  wallet: "Пополнить баланс",
  steam: "Пополнение Steam",
  steamSettings: "Steam по логину",
  style: "Оформление",
  profit: "Статистика прибыли",
  imports: "Автоимпорт",
  sort: "Сортировка",
  buy: "Оформление",
  done: "Заказ принят",
  promo: "Промокод",
  support: "Поддержка",
  admin: "Управление",
  fox: "FoxReload",
  fazer: "FazerCards",
  linkFazer: "Привязать FazerCards",
  linkFox: "Привязать FoxReload",
  edit: "Карточка товара",
  codes: "Промокоды",
  log: "Пополнения",
  ticket: "Обращения",
  adminOrders: "Заказы",
};
function Row({ icon: Icon, label, detail, onClick, children }) {
  return (
    <button className="row" onClick={onClick}>
      {Icon && <Icon size={21} />}
      <span>
        {label}
        {detail && <small>{detail}</small>}
      </span>
      {children}
      <ChevronRight size={18} />
    </button>
  );
}
function Money({ value }) {
  return (
    <span className="money">
      {rubles(value)}
    </span>
  );
}
function telegramLayout() {
  const t = window.Telegram?.WebApp;
  return {
    fullscreen: Boolean(t?.isFullscreen),
    insets: {
      "--device-top": (t?.safeAreaInset?.top || 0) + "px",
      "--controls-top": (t?.contentSafeAreaInset?.top || 0) + "px",
    },
  };
}

function App() {
  const [s, set] = useState(null);
  const [invoice, setInvoice] = useState(null);
  const destination = useRef(null);
  const [error, setError] = useState("Подключение…"),
    busy = useRef(false),
    revision = useRef(0);
  const [limit, cap] = useState("1"),
    [reply, setReply] = useState({}),
    [delivery, deliver] = useState({});
  useEffect(() => {
    let alive = true;
    async function sync() {
      if (busy.current) return;
      const seq = ++revision.current;
      try {
        const state = await request("state");
        if (alive && seq === revision.current) set(state);
      } catch (e) {
        if (alive) setError(e.message);
      }
    }
    sync();
    const timer = setInterval(sync, 20000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);
  const [theme, paint] = useState(() => {
    try {
      return localStorage.getItem("theme") || "night";
    } catch {
      return "night";
    }
  });
  const [{ fullscreen, insets }, setLayout] = useState(telegramLayout);
  const [page, go] = useState(0),
    [cat, filter] = useState(0),
    [query, search] = useState(""),
    [sort, order] = useState(0);
  const [stack, stackSet] = useState([]),
    modal = stack.at(-1),
    dialog = useRef();
  const [note, setNote] = useState({});
  const [item, pick] = useState({}),
    [amount, sum] = useState("50"),
    [code, type] = useState(""),
    [recipient, to] = useState("");
  const [notice, say] = useState(""),
    timer = useRef(),
    [msg, write] = useState("");
  const open = (m) => stackSet((a) => [...a, m]),
    back = () => stackSet((a) => a.slice(0, -1)),
    close = () => stackSet([]);
  function toast(t) {
    clearTimeout(timer.current);
    say(t);
    timer.current = setTimeout(() => say(""), 2800);
  }
  function signIn(next) {
    destination.current = next;
    open("login");
  }
  function signedIn(next) {
    revision.current++;
    set(next);
    back();
    destination.current?.();
    destination.current = null;
  }
  function visit(i) {
    go(i);
    filter(0);
    search("");
    close();
    window.scrollTo(0, 0);
  }
  function wallet(n = 50) {
    sum(String(Math.max(n, 50)));
    open("wallet");
  }

  async function run(action, data, after) {
    if (busy.current) return;
    busy.current = true;
    revision.current++;
    try {
      let next = await request(action, data);
      if (action === "logout") {
        location.reload();
        return;
      }
      if (website && next.invoice) {
        setInvoice({ ...next, amount: data.amount, until: Date.now() + 900000 });
        open("invoice");
        return;
      }
      if (next.invoice) {
        const status = await new Promise((resolve) =>
          window.Telegram.WebApp.openInvoice(next.invoice, resolve),
        );
        if (status !== "paid") {
          toast(
            status === "pending"
              ? "Ожидаем подтверждения Telegram"
              : "Платёж не завершён",
          );
          return;
        }
        const payload = next.payload;
        for (let i = 0; i < 12; i++) {
          next = await request("state", { payload });
          if (next.received) break;
          await new Promise((resolve) => setTimeout(resolve, 750));
        }
        if (!next.received) {
          toast("Ожидаем подтверждения. Баланс обновится автоматически");
          return;
        }
      }
      set(next);
      after?.(next);
    } catch (e) {
      toast(e.message);
    } finally {
      busy.current = false;
    }
  }
  useEffect(() => {
    if (modal) {
      // A dialog stays open while switching between modal screens. Calling
      // showModal() again throws InvalidStateError in that case.
      if (dialog.current && !dialog.current.open) dialog.current.showModal();
      if (dialog.current) dialog.current.scrollTop = 0;
      document.body.style.overflow = "hidden";
    } else {
      if (dialog.current?.open) dialog.current.close();
      document.body.style.overflow = "";
    }
    return () => {
      document.body.style.overflow = "";
    };
  }, [modal]);
  useEffect(() => {
    if (website) return;
    const t = window.Telegram?.WebApp;
    t?.ready();
    t?.expand();
    if (!t) return;
    // Telegram sends these events without a payload. Read the updated WebApp.
    const sync = () => setLayout(telegramLayout());
    const events = ["safeAreaChanged", "contentSafeAreaChanged", "fullscreenChanged"];
    const fallback = () => {
      t.expand?.();
      sync();
    };
    events.forEach((name) => t.onEvent?.(name, sync));
    t.onEvent?.("fullscreenFailed", fallback);
    try {
      if (t.isVersionAtLeast?.("8.0") !== false && !t.isFullscreen)
        t.requestFullscreen?.();
    } catch {
      fallback();
    }
    sync();
    return () => {
      events.forEach((name) => t.offEvent?.(name, sync));
      t.offEvent?.("fullscreenFailed", fallback);
    };
  }, []);
  useEffect(() => {
    if (website) return;
    const t = window.Telegram?.WebApp;
    const b = t?.BackButton;
    if (!b) return;
    const handler = () => (modal ? back() : visit(0));
    if (page || modal) b.show();
    else b.hide();
    b.onClick(handler);
    return () => b.offClick(handler);
  }, [page, modal]);
  useEffect(() => {
    if (website) return;
    const t = window.Telegram?.WebApp;
    const colors = { night: "#0c0e14", light: "#f4f6fb", iris: "#140c20" };
    try {
      t?.setHeaderColor?.(colors[theme] || colors.night);
    } catch {}
  }, [theme]);
  const [shown, show] = useState(24);
  const [adminSearch, findProduct] = useState("");
  const [adminLimit, showAdmin] = useState(30);
  useEffect(() => show(24), [cat, query, sort, page]);
  useEffect(() => showAdmin(30), [adminSearch]);
  if (!s)
    return (
      <div className="app loading" style={insets} data-fullscreen={fullscreen}>
        <div className="wrap empty">
          <h2>Twine Shop</h2>
          <p>{error}</p>
          <button className="primary" onClick={() => location.reload()}>
            Обновить
          </button>
        </div>
      </div>
    );
  const managed = modal === "admin" ? s.products.filter(p =>
    [p.title, p.desc, p.supplier, p.imported].join(" ").toLowerCase().includes(adminSearch.trim().toLowerCase())) : [];
  const products = s.products.filter(
    (p) =>
      p.active &&
      (page !== 1 || s.favorites.includes(p.id)) &&
      (!cat || p.cat === cat || p.kind === cat) &&
      (p.title + " " + p.desc)
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  if (sort)
    products.sort((a, b) =>
      sort === 3
        ? a.title.localeCompare(b.title, "ru")
        : (a.price - b.price) * (sort === 1 ? 1 : -1),
    );
  const balance = (
    <button
      className="balance"
      aria-label="Пополнить баланс"
      onClick={() => wallet()}
    >
      <Money value={s.balance} />
      <Plus size={19} />
    </button>
  );
  const avatar = (
    <button
      className="avatar"
      aria-label="Личный кабинет"
      onClick={() => visit(3)}
    >
      {s.name?.[0]}
    </button>
  );
  const themeButton = (
    <button
      className="icon"
      aria-label="Оформление"
      onClick={() => open("style")}
    >
      <Palette size={21} />
    </button>
  );
  const brand = (
    <>
      <svg width="40" height="36" viewBox="0 0 42 36" aria-hidden="true">
        <path fill="currentColor" d="M5 4H24L21 12H16L10 32H1L8 12H2Z" />
        <path fill="#558bff" d="M26 4H42L39 12H34L27 32H18L25 12H23Z" />
      </svg>
      Twine Shop
    </>
  );
  const copy = async (value) => {
    try {
      await navigator.clipboard.writeText(value);
      toast("Скопировано");
    } catch {
      toast("Выделите текст и скопируйте вручную");
    }
  };
  const enterFullscreen = () => {
    const t = window.Telegram?.WebApp;
    const requestBrowserFullscreen = () => {
      try {
        const result = document.documentElement.requestFullscreen?.();
        result?.catch?.(() => {});
      } catch {}
    };
    try {
      t?.expand();
      if (typeof t?.requestFullscreen === "function") {
        t.requestFullscreen();
      }
      // Telegram Desktop clients may expose the WebApp method but reject it.
      // The browser API is a useful second attempt when this function runs
      // directly from the user's click.
      requestBrowserFullscreen();
    } catch {}
  };
  const generateCode = () => {
    const bytes = new Uint8Array(6);
    crypto.getRandomValues(bytes);
    const value = Array.from(bytes, (n) => n.toString(36).padStart(2, "0"))
      .join("")
      .slice(0, 10)
      .toUpperCase();
    type(value);
  };
  const empty = (title, text) => (
    <div className="empty">
      <PackageOpen />
      <h3>{title}</h3>
      <p>{text}</p>
      <button className="primary" onClick={() => visit(0)}>
        Все товары
      </button>
    </div>
  );
  const records = (modal === "adminOrders" ? s.allOrders || [] : s.orders).map(
    (o) => (
      <div className="record" key={o.number}>
        <Art kind={o.kind} />
        <div>
          <b>{o.title}</b>
          <small>
            {o.desc} · №{o.number}
          </small>
          <small>
            {" "}
            {stamp(o.time)} ·{" "}
            {
              {
                done: "Выдан",
                pending: "В обработке",
                cancelled: "Возврат на баланс",
              }[o.status]
            }
          </small>
          {o.recipient && <small>{o.recipient}</small>}
          {o.delivery && (
            <div className="delivery-result">
              <p>{o.delivery}</p>
              <button
                className="copy-delivery"
                aria-label="Скопировать результат заказа"
                onClick={() => copy(o.delivery)}
              >
                <Copy size={16} />
                Скопировать
              </button>
            </div>
          )}
          {modal === "adminOrders" && (
            <>
              <small>
                ID {o.uid} ·{" "}
                {o.phase ? o.supplier : o.fromStock ? "Со склада" : "Вручную"}
              </small>
              {o.phase && (
                <div className="ops">
                  <small>{o.provider} · {o.remote || o.idem}</small>
                  {o.status === "pending" && (
                    <>
                      <small>
                        {
                          {
                            queued: "В очереди",
                            creating: "Создание заказа",
                            paying: "Проверка оплаты",
                            poll: "Проверка выдачи",
                          }[o.phase]
                        }
                      </small>
                      {o.issue && <p>{o.issue}</p>}
                      <button
                        onClick={() =>
                          run("foxRetry", { number: o.number }, () =>
                            toast("Проверка запланирована"),
                          )
                        }
                      >
                        Проверить статус
                      </button>
                    </>
                  )}
                </div>
              )}
              {o.status === "pending" && !o.phase && (
                <div className="ops">
                  <textarea
                    placeholder="Результат выдачи или причина отмены"
                    value={delivery[o.number] || ""}
                    onChange={(e) =>
                      deliver({ ...delivery, [o.number]: e.target.value })
                    }
                  />
                  <button
                    className="primary"
                    disabled={!delivery[o.number]?.trim()}
                    onClick={() => {
                      if (
                        confirm(
                          "Выдать заказ №" + o.number + " с этим сообщением?",
                        )
                      )
                        run("resolve", {
                          number: o.number,
                          status: "done",
                          delivery: delivery[o.number],
                        });
                    }}
                  >
                    Выдать
                  </button>
                  <button
                    onClick={() => {
                      if (
                        confirm(
                          "Вернуть " + rubles(o.price) + " на баланс магазина?",
                        )
                      )
                        run("resolve", {
                          number: o.number,
                          status: "cancelled",
                          delivery: delivery[o.number] || "",
                        });
                    }}
                  >
                    Отменить и вернуть
                  </button>
                </div>
              )}
            </>
          )}
        </div>
        <Money value={o.price} />
      </div>
    ),
  );
  const isFazer = modal === "fazer" || modal === "linkFazer";
  const Picker = isFazer ? FazerPicker : FoxPicker;
  const edit = (k) => (e) => pick({ ...item, [k]: e.target.value });
  const promoInput = (
    <label>
      Код
      <input
        value={code}
        onChange={(e) => type(e.target.value.toUpperCase().trim())}
        placeholder="TWINEE"
        maxLength="20"
      />
    </label>
  );
  const toastEl = notice && (
    <div role="status" className="toast">
      {notice}
    </div>
  );
  return (
    <div className={website ? "app website" : "app"} data-theme={theme} data-fullscreen={fullscreen} style={insets}>
      <div className="mobile-title">{brand}</div>
      <header>
        <div className="wrap bar">
          <button className="logo" onClick={() => visit(0)}>{brand}</button>
          <div className="actions">
            {themeButton}
            {s.guest ? (
              <button className="primary web-signin" onClick={() => signIn()}>
                <Send size={17} /> Войти
              </button>
            ) : <>{balance}{avatar}</>}
          </div>
        </div>
      </header>
      <nav aria-label="Основные разделы">
        {nav.map(([title, I], i) => (
          <button
            key={title}
            aria-current={page === i ? "page" : undefined}
            onClick={() => s.guest && i ? signIn(() => visit(i)) : visit(i)}
          >
            <I size={19} aria-hidden="true" />
            <span className="nav-label">{title}</span>
            {i === 1 && s.favorites.length > 0 && (
              <span className="nav-count">
                {s.favorites.length > 99 ? "99+" : s.favorites.length}
              </span>
            )}
          </button>
        ))}
      </nav>
      <main className="wrap">
        {page === 0 && (
          <div className={s.steamEnabled ? "home-promos" : undefined}>
          <section className="hero">
            <img src={gift} alt="" />
            <div>
              {s.guest ? <>
                <h1>Цифровые товары</h1>
                <p>Один баланс на сайте и в Telegram</p>
                <button onClick={() => signIn()}>Войти через Telegram <ArrowUpRight size={18} /></button>
              </> : <>
                <h1>Баланс магазина</h1>
                <p>За <b>50 ⭐</b> получишь 60 ₽</p>
                <button onClick={() => wallet()}>Пополнить <ArrowUpRight size={18} /></button>
              </>}
            </div>
          </section>
          {s.steamEnabled && <SteamCard onClick={() => open("steam")} />}
          </div>
        )}
        {website && page === 0 && !s.products.length ? (
          <section className="web-guide">
            <h2>Как купить</h2>
            <div className="panel">
              <div><Send /><strong>Войди через Telegram</strong><p>Получи одноразовый код у бота Twine Shop.</p></div>
              <div><Wallet /><strong>Пополни баланс</strong><p>Оплати счёт звёздами. За 50 ⭐ на баланс поступит 60 ₽.</p></div>
              <div><ShoppingBag /><strong>Подтверди заказ</strong><p>Проверь сумму и получателя. Статус появится в «Покупках».</p></div>
            </div>
          </section>
        ) : <>
        <div className="heading">
          <h2>{nav[page][0]}</h2>
          {page < 2 && (
            <div className="tools">
              <div className="search">
                <Search size={19} />
                <input
                  aria-label="Поиск"
                  type="search"
                  autoComplete="off"
                  placeholder="Поиск товаров"
                  value={query}
                  onChange={(e) => search(e.target.value)}
                />
                {query && (
                  <button aria-label="Очистить" onClick={() => search("")}>
                    <X size={17} />
                  </button>
                )}
              </div>
              <button
                aria-label="Сортировка"
                className={"icon " + (sort ? "selected" : "")}
                onClick={() => open("sort")}
              >
                <SlidersHorizontal size={19} />
              </button>
            </div>
          )}
        </div>
        {page < 2 && (
          <>
            <div className="cats">
              {["roblox", "steam", "ps", "xbox", "apple"].filter(k =>
                s.products.some(p => p.kind === k && p.active)).map(k =>
                <button key={k} aria-pressed={cat === k} onClick={() => filter(cat === k ? 0 : k)}>
                  {styles[k][3]}
                </button>
              )}
              {categories.map((c, i) => {
                const I = cats[i];
                return (
                  <button
                    key={c}
                    style={i === 0 ? {order: -1} : undefined}
                    aria-pressed={i === cat}
                    onClick={() => filter(i)}
                  >
                    <I size={17} />
                    {c}
                  </button>
                );
              })}
            </div>
            <div className="grid">
              {products.slice(0, shown).map((p) => {
                const fav = s.favorites.includes(p.id);
                return (
                  <article key={p.id}>
                    <button
                      className="product"
                      onClick={() => {
                        pick({ ...p, request: crypto.randomUUID() });
                        setNote({});
                        to("");
                        open("buy");
                      }}
                    >
                      <Art kind={p.kind} />
                      <div className="info">
                        <h3>{p.title}</h3>
                        <small>{p.desc}</small>
                        {p.fox && (
                          <span className="product-badge">
                            <Sparkles size={14} /> Автовыдача
                          </span>
                        )}
                        <div className="price">
                          <Money value={p.price} />
                          <span>
                            <ArrowRight size={19} />
                          </span>
                        </div>
                      </div>
                    </button>
                    <button
                      className="like"
                      aria-label={
                        (fav ? "Убрать из избранного " : "В избранное ") +
                        p.title
                      }
                      aria-pressed={fav}
                      onClick={() => s.guest ? signIn(() => run("favorite", p)) : run("favorite", p)}
                    >
                      <Heart size={19} fill={fav ? "currentColor" : "none"} />
                    </button>
                  </article>
                );
              })}
            </div>
            {products.length > shown && <button className="more-products" onClick={() => show(shown + 24)}>
              Показать ещё · {products.length - shown}
            </button>}
            {!products.length && !(page === 0 && s.steamEnabled && !query && !cat) &&
              (page === 1 && !s.favorites.length
                ? empty(
                    "В избранном пока пусто",
                    "Нажми на сердечко на карточке товара.",
                  )
                : empty(
                    "Ничего не найдено",
                    "Попробуй другой запрос или категорию.",
                  ))}
          </>
        )}
        </>}
        {page === 2 &&
          (records.length ? (
            <div className="panel">{records}</div>
          ) : (
            empty("Здесь будут твои покупки", "Выбери первый товар в каталоге.")
          ))}
        {page === 3 && (
          <div className="profile">
            <section className="panel">
              <div className="person">
                {avatar}
                <div>
                  <h3>{s.name}</h3>
                  <small>Telegram ID {s.id}</small>
                </div>
              </div>
              <div className="summary">
                Баланс магазина
                <Money value={s.balance} />
                <button className="primary" onClick={() => wallet()}>
                  <Plus size={19} />
                  Пополнить
                </button>
              </div>
              <Row
                label="История пополнений"
                icon={Wallet}
                onClick={() => open("log")}
              />
            </section>
            <section className="panel">
              {[
                [ShoppingBag, "Мои покупки", () => visit(2)],
                [
                  Ticket,
                  "Промокод",
                  () => {
                    type("");
                    open("promo");
                  },
                ],
                [Palette, "Оформление", () => open("style")],
                [Headphones, "Поддержка", () => open("support")],
                ...(website ? [[LogOut, "Выйти на этом устройстве", () => run("logout")]] : []),
                ...(s.admin
                  ? [[ShieldCheck, "Админ-панель", () => open("admin")]]
                  : []),
              ].map(([icon, label, onClick]) => (
                <Row key={label} {...{ icon, label, onClick }} />
              ))}
            </section>
          </div>
        )}
        <footer>
          Twine Shop
          {website && s.botName && <a href={"https://t.me/" + s.botName} target="_blank" rel="noopener noreferrer">
            Telegram <ArrowUpRight size={14} />
          </a>}
          <button onClick={() => s.guest ? signIn(() => open("support")) : open("support")}>
            <Headphones size={17} />
            Поддержка
          </button>
        </footer>
      </main>
      <dialog
        ref={dialog}
        aria-modal="true"
        aria-labelledby="dialog-title"
        onCancel={(e) => {
          e.preventDefault();
          back();
        }}
        onClick={(e) => {
          if (e.target === dialog.current) close();
        }}
      >
        <div className="content">
          <div className="title">
            {stack.length > 1 && (
              <button aria-label="Назад" onClick={back}>
                <ArrowLeft />
              </button>
            )}
            <h3 id="dialog-title">{titles[modal]}</h3>
            <button aria-label="Закрыть" onClick={close}>
              <X size={22} />
            </button>
          </div>
          {modal === "login" && <Login onSuccess={signedIn} />}
          {modal === "invoice" && invoice && <BrowserInvoice invoice={invoice} onPaid={next => {
            revision.current++;
            set(next);
            stackSet(a => a.slice(0, -2));
            toast("Зачислено " + rubles(invoice.amount));
          }} />}
          {modal === "style" &&
            <>
              {themes.map(([id, label, icon]) => (
                <Row
                  key={id}
                  {...{ label, icon }}
                  onClick={() => {
                    paint(id);
                    try {
                      localStorage.setItem("theme", id);
                    } catch {}
                    back();
                  }}
                >
                  {id === theme && <Check />}
                </Row>
              ))}
              <Row
                label={fullscreen ? "Полный экран включён" : "На весь экран"}
                detail={
                  fullscreen
                    ? "Режим включён в Telegram"
                    : "Для Linux и старых клиентов Telegram"
                }
                icon={Maximize2}
                onClick={() => {
                  enterFullscreen();
                  back();
                }}
              />
              </>}
          {modal === "sort" &&
            sorts.map((label, i) => (
              <Row
                key={label}
                label={label}
                onClick={() => {
                  order(i);
                  back();
                }}
              >
                {i === sort && <Check />}
              </Row>
            ))}
          {stack.includes("steam") && (
            <div className="steam-screen" hidden={modal !== "steam"}>
              <SteamForm state={s} wallet={wallet} run={run} loginRequired={() => signIn()}
                done={() => { pick({ fox: true }); stackSet(["done"]); }} />
            </div>
          )}
          {modal === "wallet" && (
            <>
              <p>
                Оплата только через Telegram Stars. За 50 ⭐ на баланс магазина поступит 60 ₽.
              </p>
              <div className="quick">
                {[50, 100, 500, 1000].map((n) => (
                  <button
                    key={n}
                    aria-pressed={+amount === n}
                    onClick={() => sum(String(n))}
                  >
                    {n} ⭐
                  </button>
                ))}
              </div>
              <label>
                Количество звёзд · от 50 до 10 000
                <input
                  type="number"
                  step="1"
                  min="50"
                  max="10000"
                  inputMode="numeric"
                  value={amount}
                  onChange={(e) => sum(e.target.value)}
                />
              </label>
              <div className="line">На баланс <Money value={+amount || 0} /></div>
              <button
                className="primary"
                disabled={
                  +amount < 50 || !Number.isInteger(+amount) || +amount > 10000
                }
                onClick={() =>
                  run("topup", { amount: +amount }, () => {
                    back();
                    toast("Зачислено " + rubles(+amount));
                  })
                }
              >
                {website ? "Создать счёт на" : "Оплатить"} <Star /> {fmt(+amount || 0)}
              </button>
            </>
          )}
          {modal === "buy" && (
            <>
              <Art kind={item.kind} />
              <h3>{item.title}</h3>
              <p>{item.desc}</p>
              {s.guest ? <>
                <div className="line">Стоимость <Money value={item.price} /></div>
                <button className="primary" onClick={() => signIn()}>Войти для покупки</button>
              </> : <>
              {item.fox ? (
                <Recipient
                  fields={item.fox.fields}
                  note={note}
                  setNote={setNote}
                />
              ) : (
                item.cat !== 4 && (
                  <label>
                    Получатель
                    <input
                      maxLength="64"
                      placeholder={item.cat === 1 ? "@username" : "Ник или ID"}
                      value={recipient}
                      onChange={(e) => to(e.target.value)}
                    />
                  </label>
                )
              )}
              <div className="line">
                Стоимость
                <Money value={item.price} />
              </div>
              <div className="line">
                На балансе
                <Money value={s.balance} />
              </div>
              <small>
                {item.fox
                  ? "Автовыдача после оплаты. Проверь данные перед покупкой."
                  : "Заказ обработает продавец."}{" "}
                Результат появится в разделе «Покупки».
              </small>
              {s.balance < item.price ? (
                <button
                  className="primary"
                  onClick={() => wallet(item.price - s.balance)}
                >
                  Пополнить баланс <ArrowRight size={18} />
                </button>
              ) : (
                <button
                  className="primary"
                  disabled={
                    item.fox
                      ? item.fox.fields.some((f) => !note[f.name]?.trim())
                      : item.cat !== 4 && !recipient.trim()
                  }
                  onClick={() =>
                    run(
                      "buy",
                      {
                        id: item.id,
                        price: item.price,
                        version: item.version,
                        request: item.request,
                        recipient,
                        note,
                      },
                      () => stackSet(["done"]),
                    )
                  }
                >
                  Купить за <Money value={item.price} />
                </button>
              )}
              </>}
            </>
          )}
          {modal === "done" && (
            <>
              <Check className="success" />
              <h3>Заказ №{s.orders[0].number} оформлен</h3>
              <p>
                {s.orders[0].status === "done"
                  ? "Заказ уже выдан. Открой «Мои покупки», чтобы забрать товар."
                  : item.fox
                    ? "Результат автовыдачи появится в истории покупок."
                    : "Заказ передан продавцу."}
              </p>
              <button className="primary" onClick={() => visit(2)}>
                Мои покупки
              </button>
            </>
          )}
          {modal === "promo" && (
            <>
              {promoInput}
              <p>Введи код, полученный от магазина.</p>
              <button
                className="primary"
                onClick={() =>
                  run("redeem", { code }, () => {
                    back();
                    toast("Промокод применён");
                  })
                }
              >
                Активировать
              </button>
            </>
          )}
          {modal === "log" &&
            (s.payments.length ? (
              s.payments.map((t, i) => (
                <div key={i} className="line">
                  <div>
                    {t.label}
                    <small>{stamp(t.time)}</small>
                  </div>
                  <Money value={t.amount} />
                </div>
              ))
            ) : (
              <p>Пополнений пока нет</p>
            ))}
          {modal === "support" && (
            <>
              <p>
                Задай вопрос продавцу. Не указывай пароли и платёжные данные.
              </p>
              {s.tickets.map((t) => (
                <div key={t.id}>
                  <b>{t.msg}</b>
                  <p>{t.reply || "Ожидает ответа"}</p>
                </div>
              ))}
              <textarea
                value={msg}
                onChange={(e) => write(e.target.value)}
                placeholder="Опиши вопрос"
                maxLength="800"
              />
              <button
                className="primary"
                disabled={!msg.trim()}
                onClick={() =>
                  run("ticket", { msg }, () => {
                    write("");
                    back();
                    toast("Обращение принято");
                  })
                }
              >
                Создать обращение
              </button>
            </>
          )}
          {modal === "steamSettings" && s.admin &&
            <SteamSettings settings={s.steamSettings} run={run} back={back} />}
          {modal === "profit" && s.admin && <Profit />}
          {modal === "imports" && s.admin && s.imports && <Imports state={s.imports} run={run} />}
          {modal === "admin" && s.admin && (
            <>
              <small>
                Пользователи · {s.stats?.users} &nbsp; Продажи ·{" "}
                {rubles(s.stats?.sales || 0)}
              </small>
              <Row
                label={
                  "Заказы · " +
                  s.allOrders.filter((o) => o.status === "pending").length +
                  " в работе"
                }
                icon={ShoppingBag}
                onClick={() => open("adminOrders")}
              />
              <Row label="Статистика прибыли" icon={ChartColumn} detail="Выручка, закупки и возвраты" onClick={() => open("profit")} />
              {s.imports && <Row label="Автоимпорт" icon={CloudDownload}
                detail={s.imports.running ? "Обновление каталога…" : "FoxReload и FazerCards · +" + s.imports.markup + "%"}
                onClick={() => open("imports")} />}
              {s.steamSettings && <Row label="Steam по логину" icon={Gamepad2}
                detail={`FoxReload · ${s.steamSettings.markup}% · ${s.steamEnabled ? "Включено" : "Выключено"}`}
                onClick={() => open("steamSettings")} />}
              <Row
                label="FoxReload"
                detail="Поиск товаров, наценка и автовыдача"
                icon={Store}
                onClick={() => open("fox")}
              />{" "}
              <Row
                label="FazerCards"
                detail="Подарочные карты, пополнения и ключи игр"
                icon={Store}
                onClick={() => open("fazer")}
              />
              <Row
                label="Промокоды"
                icon={Ticket}
                onClick={() => {
                  type("");
                  sum("50");
                  open("codes");
                }}
              />
              <Row
                label={
                  "Обращения · " +
                  s.inbox.filter((o) => !o.reply).length +
                  " новых"
                }
                icon={Headphones}
                onClick={() => open("ticket")}
              />
              <button
                className="primary"
                onClick={() => {
                  pick({
                    title: "",
                    desc: "",
                    price: 50,
                    cat: 1,
                    kind: "telegram",
                    active: true,
                  });
                  open("edit");
                }}
              >
                <Plus />
                Добавить товар
              </button>
              <label>Товары · {managed.length}<input placeholder="Найти товар или артикул" value={adminSearch} onChange={e => findProduct(e.target.value)} /></label>
              {managed.slice(0, adminLimit).map((p) => (
                <Row
                  key={p.id}
                  icon={Pencil}
                  label={p.title}
                  detail={
                    p.desc +
                    (p.fox ? " · " + (p.fox.provider || "FoxReload") + " +" + p.fox.markup + "%" : "") +
                    (p.fox?.mode === "stock"
                      ? " · Склад " + p.available + " шт."
                      : "") +
                    (p.active ? "" : " · Скрыт")
                  }
                  onClick={() => {
                    pick(p);
                    open("edit");
                  }}
                >
                  <Money value={p.price} />
                </Row>
              ))}
              {managed.length > adminLimit && <button className="secondary" onClick={() => showAdmin(adminLimit+30)}>Показать ещё · {managed.length-adminLimit}</button>}
            </>
          )}
          {modal === "ticket" &&
            s.admin &&
            (s.inbox?.length ? (
              s.inbox.map((t) => (
                <section key={t.id} className="ops">
                  <small>
                    ID {t.uid} · {stamp(t.time)}
                  </small>
                  <b>{t.msg}</b>
                  {t.reply ? (
                    <p>{t.reply}</p>
                  ) : (
                    <>
                      <textarea
                        placeholder="Ответ покупателю"
                        maxLength="1000"
                        value={reply[t.id] || ""}
                        onChange={(e) =>
                          setReply({ ...reply, [t.id]: e.target.value })
                        }
                      />
                      <button
                        className="primary"
                        onClick={() =>
                          run("reply", { id: t.id, reply: reply[t.id] })
                        }
                      >
                        Ответить
                      </button>
                    </>
                  )}
                </section>
              ))
            ) : (
              <p>Нет обращений</p>
            ))}
          {modal === "adminOrders" &&
            (records.length ? records : <p>Заказов пока нет</p>)}
          {modal === "codes" && s.admin && (
            <>
              <div className="code-tools">
                {promoInput}
                <button
                  className="icon"
                  aria-label="Сгенерировать промокод"
                  title="Сгенерировать промокод"
                  onClick={generateCode}
                >
                  <RefreshCw size={19} />
                </button>
              </div>
              <small className="form-hint">
                Код из 10 символов. Поделись им с покупателями после создания.
              </small>
              <label>
                Число активаций
                <input
                  type="number"
                  min="1"
                  value={limit}
                  onChange={(e) => cap(e.target.value)}
                />
              </label>
              <label>
                Бонус в звёздах · {rubles(+amount || 0)}
                <input
                  type="number"
                  value={amount}
                  onChange={(e) => sum(e.target.value)}
                />
              </label>
              <button
                className="primary"
                disabled={!code || +amount < 1 || +limit < 1}
                onClick={() =>
                  run("code", { code, amount: +amount, limit: +limit }, () => {
                    type("");
                    toast("Код добавлен");
                  })
                }
              >
                Создать код
              </button>
              {s.codes.map((c) => (
                <div className="line" key={c.code}>
                  <div>
                    {c.code}
                    <small>Осталось {c.remaining}</small>
                  </div>
                  <Money value={c.amount} />
                  {c.active && c.remaining ? (
                    <button onClick={() => run("disable", { code: c.code })}>
                      Отключить
                    </button>
                  ) : (
                    <small>Закрыт</small>
                  )}
                </div>
              ))}
            </>
          )}
          {(isFazer || modal === "fox" || modal === "linkFox") && s.admin && (
            <Picker
              configured={isFazer ? s.fazerConfigured : s.foxConfigured}
              usdOnly={modal === "linkFox"}
              select={(r) => {
                if (modal === "linkFazer" || modal === "linkFox") {
                  const f = item.fox;
                  if (r.deliveryType !== f.deliveryType || JSON.stringify(r.fields) !== JSON.stringify(f.fields)) {
                    toast("Способ выдачи или поля получателя различаются");
                    return;
                  }
                  if (!window.confirm("Связать «" + item.title + "» с «" + r.name + "»? Сверь номинал и регион.")) return;
                  const key = isFazer ? "fazerSku" : "foxSku";
                  pick({ ...item, price: 0, fox: { ...f, [key]: r.supplier, total: null } });
                  back();
                  return;
                }
                const kind =
                  [
                    "steam",
                    "roblox",
                    "spotify",
                    "discord",
                    "netflix",
                    "apple",
                    "telegram",
                  ].find((k) => r.name.toLowerCase().includes(k)) || "telegram";
                pick({
                  title: r.name.slice(0, 50),
                  desc: r.label,
                  cat: r.deliveryType === "direct_topup" ? 2 : 4,
                  kind,
                  active: false,
                  price: 0,
                  supplier: r.supplier,
                  fox: { ...r, rate: "", markup: "", qty: r.minimum },
                });
                stackSet((a) => [...a.slice(0, -1), "edit"]);
              }}
            />
          )}
          {modal === "edit" && s.admin && (
            <>
              <Art kind={item.kind} />
              {item.imported && <small>После сохранения эта карточка перейдёт на ручное управление.</small>}
              <label>
                Название
                <input
                  value={item.title}
                  maxLength="50"
                  onChange={edit("title")}
                />
              </label>
              <label>
                Номинал или срок
                <input
                  value={item.desc}
                  maxLength="80"
                  onChange={edit("desc")}
                />
              </label>
              <label>
                Категория
                <select value={item.cat} onChange={edit("cat")}>
                  {categories.slice(1).map((c, i) => (
                    <option key={i} value={i + 1}>
                      {c}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Обложка
                <select value={item.kind} onChange={edit("kind")}>
                  {Object.entries(styles).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v[3]}
                    </option>
                  ))}
                </select>
              </label>
              {item.fox ? (
                <Pricing item={item} pick={pick} toast={toast} link={open} />
              ) : (
                <label>
                  Цена в звёздах · {rubles(+item.price || 0)}
                  <input
                    type="number"
                    value={item.price}
                    onChange={edit("price")}
                  />
                </label>
              )}
              <label className="line">
                В каталоге
                <input
                  type="checkbox"
                  checked={item.active}
                  onChange={(e) => pick({ ...item, active: e.target.checked })}
                />
              </label>
              <button
                className="primary"
                disabled={!!item.fox && !item.fox.total}
                onClick={() =>
                  run(
                    "save",
                    { ...item, cat: +item.cat, price: +item.price },
                    () => {
                      back();
                      toast("Сохранено");
                    },
                  )
                }
              >
                Сохранить
              </button>
              {item.id &&
                item.fox &&
                s.products
                  .filter(
                    (p) =>
                      p.id === item.id &&
                      p.version === item.version &&
                      p.fox?.mode === item.fox.mode &&
                      (p.fox?.mode === "stock" || p.available || p.restock),
                  )
                  .map((p) => (
                    <Stock key={p.id} product={p} run={run} toast={toast} />
                  ))}
            </>
          )}
          {modal && toastEl}
        </div>
      </dialog>
      {!modal && toastEl}
    </div>
  );
}
createRoot(document.getElementById("root")).render(<App />);
