export const categories = [
  "Все товары",
  "Telegram",
  "Игры",
  "Подписки",
  "Подарочные карты",
];

export async function request(action, data = {}) {
  const init = window.Telegram?.WebApp?.initData;
  if (!init) throw new Error("Открой магазин кнопкой в Telegram через /start");
  const r = await fetch("/api", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Telegram-Init-Data": init,
    },
    body: JSON.stringify({ action, data }),
  });
  if (!r.headers.get("content-type")?.includes("json"))
    throw Error("Нет связи с магазином");
  const result = await r.json();
  if (!r.ok) throw Error(result.error || "Ошибка сервера");
  return result;
}
