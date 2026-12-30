export const categories = [
  "Все товары",
  "Telegram",
  "Игры",
  "Подписки",
  "Подарочные карты",
];
const products = [
  ["Telegram Premium", "3 месяца", 950, 1, "premium"],
  ["Roblox", "400 Robux", 350, 2, "roblox"],
  ["Steam", "Карта на 5 $", 400, 4, "steam"],
  ["Telegram Stars", "100 звёзд", 110, 1, "stars"],
  ["Discord Nitro", "1 месяц", 650, 3, "discord"],
  ["Spotify Premium", "1 месяц", 420, 3, "spotify"],
  ["PlayStation Store", "Карта на 10 $", 790, 4, "ps"],
  ["Netflix", "1 месяц", 620, 3, "netflix"],
  ["Apple Gift Card", "Карта на 10 $", 810, 4, "apple"],
  ["Telegram Premium", "6 месяцев", 1750, 1, "premium"],
].map(([title, desc, price, cat, kind], i) => ({
  id: i + 1,
  title,
  desc,
  price,
  cat,
  kind,
  active: true,
}));
const key = "twinee.v1";
export function initial() {
  try {
    const saved = JSON.parse(localStorage.getItem(key));
    if (saved) return saved;
  } catch {}
  return {
    products,
    balance: 0,
    favorites: [],
    orders: [],
    payments: [],
    used: [],
    codes: { TWINEE: 50 },
    admin: true,
    name: "Демо",
    id: 101,
  };
}
export function demo(state, action, p) {
  const s = structuredClone(state);
  const check = (v, msg) => {
    if (!v) throw Error(msg);
  };
  const valid = (n) => Number.isSafeInteger(n) && n > 0 && n <= 1000000;
  switch (action) {
    case "ticket":
      s.tickets = [p.msg, ...(s.tickets || [])];
      break;
    case "favorite":
      s.favorites = s.favorites.includes(p.id)
        ? s.favorites.filter((x) => x !== p.id)
        : [...s.favorites, p.id];
      break;
    case "topup":
      check(
        valid(p.amount) && p.amount >= 50,
        "Введите от 50 до 1 000 000 звёзд",
      );
      s.balance += p.amount;
      s.payments.unshift({
        time: Date.now(),
        amount: p.amount,
        label: "Пополнение",
      });
      break;
    case "buy": {
      const item = s.products.find((x) => x.id === p.id && x.active);
      check(item && item.price === p.price, "Обновите данные товара");
      check(s.balance >= item.price, "Недостаточно звёзд");
      s.balance -= item.price;
      s.orders.unshift({
        ...item,
        number: 1001 + s.orders.length,
        time: Date.now(),
        recipient: p.recipient,
      });
      break;
    }
    case "redeem":
      check(Object.hasOwn(s.codes, p.code), "Промокод не найден");
      check(!s.used.includes(p.code), "Код уже использован");
      s.balance += s.codes[p.code];
      s.used.push(p.code);
      s.payments.unshift({
        time: Date.now(),
        label: "Промокод " + p.code,
        amount: s.codes[p.code],
      });
      break;
    case "code":
      check(
        /^[A-Z0-9]{3,20}$/.test(p.code) && valid(p.amount),
        "Нужны 3–20 латинских букв или цифр и сумма",
      );
      check(!Object.hasOwn(s.codes, p.code), "Код уже есть");
      s.codes[p.code] = p.amount;
      break;
    case "save":
      check(
        p.title.trim() && p.desc.trim() && valid(p.price),
        "Проверьте название, описание и цену",
      );
      if (p.id) s.products = s.products.map((x) => (x.id === p.id ? p : x));
      else s.products.push({ ...p, id: Date.now() });
      break;
    default:
      throw Error("Неизвестная операция");
  }
  localStorage.setItem(key, JSON.stringify(s));
  return s;
}

