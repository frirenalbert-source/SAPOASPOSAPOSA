// The ledger keeps integer Stars. All customer-facing shop amounts use 120 kopecks per Star.
export const rubles = (stars) => ((stars * 120) / 100).toLocaleString("ru-RU") + " ₽";

export const categories = [
  "Все товары",
  "Telegram",
  "Игры",
  "Подписки",
  "Подарочные карты",
];

const init = window.Telegram?.WebApp?.initData;
export const website = !init;
let account;
let storefront;

export async function request(action, data = {}) {
  const cached = action === "state" && storefront;
  if (cached) data = { ...data, catalogVersion: cached.version };
  const attempts = action === "state" ? 2 : 1;
  let r;
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 15000);
    try {
      r = await fetch(website ? "/web" : "/api", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(init ? { "X-Telegram-Init-Data": init } : {}),
        },
        body: JSON.stringify({ action, data, account }),
        signal: controller.signal,
      });
      if (r.ok || attempt === attempts - 1 || ![502, 503, 504].includes(r.status)) break;
    } catch (error) {
      if (attempt === attempts - 1) {
        if (error?.name === "AbortError") {
          throw new Error("Сервер отвечает слишком долго. Попробуй ещё раз");
        }
        throw new Error("Не удалось связаться с магазином. Проверь соединение");
      }
    } finally {
      window.clearTimeout(timeout);
    }
    await new Promise((resolve) => window.setTimeout(resolve, 350));
  }
  if (!r.headers.get("content-type")?.includes("json"))
    throw Error("Нет связи с магазином");
  const result = await r.json();
  if (!r.ok) throw Error(result.error || "Ошибка сервера");
  if (result.catalogVersion && !result.admin) {
    if (result.products === null && cached?.version === result.catalogVersion) {
      result.products = cached.products;
    }
    storefront = { version: result.catalogVersion, products: result.products };
  }
  if (website && action === "state") {
    if (account && account !== result.id) {
      location.reload();
      throw Error("Аккаунт изменился. Обновляем страницу");
    }
    account = result.id;
  }
  return result;
}
