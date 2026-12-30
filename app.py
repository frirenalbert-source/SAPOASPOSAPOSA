"""Demo host for Twine Shop. No payments, supplier requests or shared state."""
import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent / "dist"


@asynccontextmanager
async def lifespan(app):
    token = os.environ.get("BOT_TOKEN")
    url = os.environ.get("WEBAPP_URL")
    if not token and not url:
        yield
        return
    if not token or not url or urlparse(url).scheme != "https" or not urlparse(url).hostname:
        raise RuntimeError("Укажи BOT_TOKEN и HTTPS-адрес WEBAPP_URL")
    from aiogram import Bot, Dispatcher
    from aiogram.filters import CommandStart
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

    bot = Bot(token)
    dp = Dispatcher()
    owner = os.getenv("DEMO_USER_ID")
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Открыть Twine Shop", web_app=WebAppInfo(url=url))
    ]])

    @dp.message(CommandStart())
    async def start(message):
        if message.chat.type != "private":
            return
        if owner and str(message.from_user.id) != owner:
            return
        await message.answer(
            "Twine Shop · Демо-витрина. Тестовые звёзды и товары. "
            "Покупки сохраняются только в этом браузере.",
            reply_markup=keyboard,
        )

    task = asyncio.create_task(dp.start_polling(bot, handle_signals=False,
                                                close_bot_session=False))
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await bot.session.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/assets", StaticFiles(directory=ROOT / "assets"))


@app.get("/", response_class=HTMLResponse)
async def shop():
    page = (ROOT / "index.html").read_text(encoding="utf-8")
    if os.getenv("BOT_TOKEN"):
        page = page.replace("<head>", '<head><script src="https://telegram.org/js/telegram-web-app.js"></script>')
    return page


if __name__ == "__main__":
    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"),
                port=int(os.getenv("SERVER_PORT", "8000")))
