"""Short-lived browser sign-in for the single Twine Shop process."""
import re
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from aiohttp import web

from shopdb import require


SESSION = "__Host-twine"
FLOW = "__Host-twine-flow"
LIFETIME = 12 * 3600
WINDOW = 300


@dataclass
class Challenge:
    expires: float
    binding: str
    user: object = None
    code: str = ""
    tries: int = 5


def same_origin(request, runtime):
    base = urlsplit(runtime.get("url") or "")
    return (base.scheme == "https" and base.netloc and
            request.headers.get("Origin") == f"https://{base.netloc}" and
            request.content_type == "application/json")


def cookie(response, name, value, age):
    response.set_cookie(name, value, secure=True, httponly=True, samesite="Strict",
                        max_age=age, path="/")


class BrowserLogin:
    def __init__(self):
        self.pending = {}
        self.sessions = {}

    def begin(self, response, bot_name):
        now = time.monotonic()
        self.pending = {k:v for k,v in self.pending.items() if v.expires > now}
        require(len(self.pending) < 4096, "Слишком много запросов. Попробуй позже")
        key, binding = secrets.token_urlsafe(18), secrets.token_urlsafe(32)
        self.pending[key] = Challenge(now + WINDOW, binding)
        cookie(response, FLOW, key + "." + binding, WINDOW)
        return f"https://t.me/{bot_name}?start=web_{key}"

    def issue(self, key, user):
        # Called only by /start in a private bot conversation. A link alone
        # cannot authenticate either the browser or the Telegram user.
        challenge = self.pending.get(key)
        if not challenge or challenge.expires <= time.monotonic() or challenge.user:
            return None
        challenge.user = user
        challenge.code = f"{secrets.randbelow(100_000_000):08d}"
        return challenge.code

    def complete(self, request, response, code):
        key, _, binding = request.cookies.get(FLOW, "").partition(".")
        challenge = self.pending.get(key)
        now = time.monotonic()
        require(challenge and challenge.expires > now and binding == challenge.binding,
                "Запрос устарел. Получи новый код")
        require(challenge.user, "Сначала нажми «Запустить» в Telegram")
        challenge.tries -= 1
        if not challenge.tries:
            del self.pending[key]
        require(isinstance(code, str) and re.fullmatch("[0-9]{8}", code)
                and secrets.compare_digest(challenge.code, code),
                "Проверь код" if challenge.tries else "Получи новый код")
        self.pending.pop(key, None)
        self.sessions = {k:v for k,v in self.sessions.items() if v[0] > now}
        self.sessions.pop(request.cookies.get(SESSION), None)
        token = secrets.token_urlsafe(32)
        self.sessions[token] = (now + LIFETIME, challenge.user)
        cookie(response, FLOW, "", 0)
        cookie(response, SESSION, token, LIFETIME)
        return challenge.user

    def current(self, request):
        token = request.cookies.get(SESSION)
        session = self.sessions.get(token)
        if session and session[0] > time.monotonic():
            return session[1]
        self.sessions.pop(token, None)
        return None

    def logout(self, request, response):
        self.sessions.pop(request.cookies.get(SESSION), None)
        cookie(response, SESSION, "", 0)
        cookie(response, FLOW, "", 0)
