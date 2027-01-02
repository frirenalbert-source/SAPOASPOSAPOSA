import "@fontsource-variable/manrope";
import "./style.css";

// A standalone visit should not wait for Telegram's SDK. Remember the launch
// mode across reloads in the same Mini App tab, where the hash may be cleared.
let mini = location.hash.includes("tgWebAppData=") || Boolean(window.TelegramWebviewProxy);
try {
  if (mini) sessionStorage.setItem("twine-mini", "1");
  else if (performance.getEntriesByType("navigation")[0]?.type === "reload")
    mini = sessionStorage.getItem("twine-mini") === "1";
  else sessionStorage.removeItem("twine-mini");
} catch {}

function start() {
  import("./main.jsx");
}

if (mini && !window.Telegram?.WebApp) {
  const sdk = document.createElement("script");
  sdk.src = "https://telegram.org/js/telegram-web-app.js";
  sdk.onload = start;
  sdk.onerror = start;
  document.head.append(sdk);
} else start();
