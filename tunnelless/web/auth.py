"""GUI login. No new dependencies:
  - users in config/users.json (outside git): password with PBKDF2-HMAC-SHA256 and its own salt;
  - session = signed Starlette cookie (SessionMiddleware, the same one NiceGUI uses) with the
    user, the login time and a fingerprint of the hash: if the password changes or the user is
    deleted, their sessions stop being valid;
  - a middleware protects EVERYTHING (pages, JSON API, STL, images, NiceGUI websocket) except
    /login and /prefs; the API answers 401 and the pages redirect to /login;
  - the login page is plain HTML with a POST <form> (no JavaScript);
  - brute force: lock per user (8 consecutive failures, 5 min) and per IP (20 failures in 15 min).
    Behind Caddy the real IP arrives in X-Forwarded-For, which uvicorn only accepts from 127.0.0.1;
  - HttpOnly, SameSite=Lax and Secure (if https_only) cookie; websocket only from the same origin
    (prevents cross-site websocket hijacking).
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import logging
import os
import re
import secrets
import time
from pathlib import Path
from urllib.parse import quote

from starlette.requests import HTTPConnection, Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse

ITERATIONS = 600_000            # OWASP 2023 recommendation for PBKDF2-HMAC-SHA256
USER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$")
SESSION_DAYS = 14
MIN_PASSWORD = 10
MAX_FAILS, LOCK_S = 8, 300              # per user: 8 consecutive failures -> locked 5 min
IP_MAX_FAILS, IP_WINDOW_S = 20, 900     # per IP: 20 failures in 15 min -> locked until the window passes
PUBLIC = ("/login", "/prefs")   # /prefs only sets the language/theme cookie (login page selector)
PUBLIC_PREFIX = ("/assets/",)   # logo (used by the login page)
log = logging.getLogger("tunnelless.auth")


# ---------------------------------------------------------------------------- users
def hash_password(password: str, iterations: int = ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, it, salt, dk = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        got = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(got.hex(), dk)
    except (ValueError, TypeError):
        return False


def _fingerprint(stored: str) -> str:
    return hashlib.sha256(stored.encode()).hexdigest()[:16]


class Users:
    """config/users.json = {"users": {"name": {"hash": "...", "created": "..."}}}"""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._cache: tuple[float, dict] | None = None

    def _load(self) -> dict:
        try:
            mt = self.path.stat().st_mtime
        except FileNotFoundError:
            return {}
        if self._cache and self._cache[0] == mt:
            return self._cache[1]
        users = json.loads(self.path.read_text(encoding="utf-8")).get("users", {})
        self._cache = (mt, users)
        return users

    def names(self) -> list[str]:
        return sorted(self._load())

    def get(self, name: str) -> dict | None:
        return self._load().get(name)

    def _save(self, users: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"users": users}, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
        self._cache = None

    def set(self, name: str, password: str) -> None:
        if not USER_RE.match(name):
            raise ValueError("user: letters, digits, _ . - (max. 32)")
        if len(password) < MIN_PASSWORD:
            raise ValueError(f"the password must have at least {MIN_PASSWORD} characters")
        users = dict(self._load())
        users[name] = {"hash": hash_password(password), "created": time.strftime("%Y-%m-%d %H:%M:%S")}
        self._save(users)

    def delete(self, name: str) -> bool:
        users = dict(self._load())
        if users.pop(name, None) is None:
            return False
        self._save(users)
        return True

    def check(self, name: str, password: str) -> str | None:
        """Returns the hash fingerprint if the password is correct."""
        u = self.get(name)
        if not u:
            hash_password(password, 1000)  # some cost for a missing user too (mitigates enumeration)
            return None
        return _fingerprint(u["hash"]) if verify_password(password, u["hash"]) else None

    def valid(self, name: str | None, fp: str | None) -> bool:
        u = self.get(name or "")
        return bool(u and fp and hmac.compare_digest(_fingerprint(u["hash"]), fp))


def load_secret(path: str | Path) -> str:
    """Key to sign the session cookie; generated the first time (outside git)."""
    p = Path(path)
    if p.exists():
        s = p.read_text(encoding="utf-8").strip()
        if s:
            return s
    p.parent.mkdir(parents=True, exist_ok=True)
    s = secrets.token_urlsafe(48)
    p.write_text(s, encoding="utf-8")
    return s


# ---------------------------------------------------------------------------- web
def current_user(request: HTTPConnection, users: Users) -> str | None:
    s = request.session
    name = s.get("user")
    if not name or time.time() - float(s.get("t", 0)) > SESSION_DAYS * 86400:
        return None
    return name if users.valid(name, s.get("fp")) else None


def _same_origin(conn: HTTPConnection) -> bool:
    origin, host = conn.headers.get("origin"), conn.headers.get("host")
    return not origin or (host is not None and origin.split("://", 1)[-1] == host)


def _safe_next(nxt: str | None) -> str:
    return nxt if nxt and nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt else "/runs"


class AuthMiddleware:
    """Pure ASGI so it also covers the NiceGUI websocket (BaseHTTPMiddleware only sees HTTP)."""

    def __init__(self, app, users: Users):
        self.app = app
        self.users = users

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        request = HTTPConnection(scope)
        path = scope["path"]
        ok = path in PUBLIC or path.startswith(PUBLIC_PREFIX) or current_user(request, self.users)
        if ok and scope["type"] == "websocket" and not _same_origin(request):
            ok = False
        if ok:
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            await receive()  # websocket.connect
            return await send({"type": "websocket.close", "code": 1008})
        if path.startswith(("/api/", "/_nicegui")):
            resp = JSONResponse({"error": "no session"}, status_code=401)
        else:
            q = scope.get("query_string", b"").decode()
            resp = RedirectResponse("/login?next=" + quote(path + (f"?{q}" if q else ""), safe=""), status_code=303)
        await resp(scope, receive, send)


LOGIN_HTML = """<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Tunnelless</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;min-height:100vh;display:grid;place-items:center;background:{bg};
color:{text};font:14px/1.45 system-ui,"Segoe UI",Roboto,Arial,sans-serif}}
form{{width:300px;background:{panel};border:1px solid {line};border-radius:2px;padding:22px}}
h1{{font-size:16px;margin:0 0 16px}}label{{display:block;color:{mute};font-size:13px;margin:10px 0 4px}}
input{{width:100%;padding:8px;background:{bg};border:1px solid {line};border-radius:2px;color:{text};font:inherit}}
input:focus{{outline:none;border-color:#9b1f35}}
button{{margin-top:16px;width:100%;padding:9px;background:#7a1426;border:0;border-radius:2px;color:#fff;font:600 14px inherit;cursor:pointer}}
button:hover{{background:#9b1f35}}.e{{color:#ff3b30;font-size:13px;margin-top:10px}}
.l{{margin-top:14px;font-size:12px;color:{mute};display:flex;gap:8px}}.l a{{color:{mute};text-decoration:none}}
.l a.c{{color:{text};font-weight:600}}
</style></head><body><form method="post" action="/login">
{logo}<h1>Tunnelless</h1><input type="hidden" name="next" value="{next}">
<label for="u">{l_user}</label><input id="u" name="username" autocomplete="username" value="{user}" required autofocus>
<label for="p">{l_pass}</label><input id="p" name="password" type="password" autocomplete="current-password" required>
<button type="submit">{l_enter}</button>{error}<div class="l">{langs}</div></form></body></html>"""


def _login_page(request: Request, nxt: str, user: str = "", error: str = "", status: int = 200) -> HTMLResponse:
    from .app import logo_file
    from .i18n import LANGS, THEMES, prefs, tr

    lang, theme = prefs(request.cookies)
    e = f'<div class="e">{html.escape(error)}</div>' if error else ""
    logo = logo_file(theme)
    img = f'<img src="/assets/{logo.name}" alt="" style="height:40px;display:block;margin:0 0 12px">' if logo else ""
    back = quote("/login?next=" + quote(nxt, safe=""), safe="")
    langs = "".join(f'<a href="/prefs?lang={k}&next={back}"{" class=c" if k == lang else ""}>{k.upper()}</a>'
                    for k in LANGS)
    return HTMLResponse(LOGIN_HTML.format(next=html.escape(nxt), user=html.escape(user), error=e, logo=img,
                                          lang=lang, langs=langs, l_user=tr("User", lang),
                                          l_pass=tr("Password", lang), l_enter=tr("Log in", lang),
                                          **THEMES[theme]),
                        status_code=status, headers={"Cache-Control": "no-store"})


def install(api, users: Users, secret: str, https_only: bool = False) -> None:
    """Adds login, logout, the authentication middleware and the session cookie to the FastAPI app.
    NiceGUI reuses this SessionMiddleware (and its secret) for its app.storage."""
    from fastapi import Form
    from starlette.middleware.sessions import SessionMiddleware

    from .i18n import tr, prefs

    fails: dict[str, tuple[int, float]] = {}       # user -> (consecutive failures, last)
    ip_fails: dict[str, tuple[int, float]] = {}    # ip -> (failures, window start)

    @api.get("/login")
    def login_form(request: Request, next: str = "/runs"):
        if current_user(request, users):
            return RedirectResponse(_safe_next(next), status_code=303)
        return _login_page(request, _safe_next(next))

    @api.post("/login")
    def login(request: Request, username: str = Form("", max_length=64), password: str = Form("", max_length=256),
              next: str = Form("/runs", max_length=512)):
        nxt, now = _safe_next(next), time.time()
        lang = prefs(request.cookies)[0]
        ip = request.client.host if request.client else "?"
        ni, ti = ip_fails.get(ip, (0, now))
        if now - ti > IP_WINDOW_S:
            ni, ti = 0, now
        if ni >= IP_MAX_FAILS:
            log.warning("login locked for IP %s", ip)
            return _login_page(request, nxt, username, tr("Too many attempts. Wait {n} min.", lang).format(
                n=int(IP_WINDOW_S - (now - ti)) // 60 + 1), 429)
        n, t = fails.get(username, (0, 0.0))
        if n >= MAX_FAILS and now - t < LOCK_S:
            return _login_page(request, nxt, username, tr("Too many attempts. Wait {n} min.", lang).format(
                n=int(LOCK_S - (now - t)) // 60 + 1), 429)
        fp = users.check(username, password)
        if not fp:
            fails[username] = (n + 1 if now - t < LOCK_S else 1, now)
            ip_fails[ip] = (ni + 1, ti)
            if len(ip_fails) > 10000:  # do not grow without bound
                for k in [k for k, (_, t0) in ip_fails.items() if now - t0 > IP_WINDOW_S]:
                    del ip_fails[k]
            log.warning("failed login: user=%r ip=%s", username, ip)
            return _login_page(request, nxt, username, tr("Wrong user or password.", lang), 401)
        fails.pop(username, None)
        log.info("login: %s from %s", username, ip)
        request.session.clear()
        request.session.update({"user": username, "fp": fp, "t": now})
        return RedirectResponse(nxt, status_code=303)

    @api.get("/logout")
    def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/login", status_code=303)

    # Order: the last one added is the outermost. SessionMiddleware must wrap AuthMiddleware.
    api.add_middleware(AuthMiddleware, users=users)
    api.add_middleware(SessionMiddleware, secret_key=secret, max_age=SESSION_DAYS * 86400,
                       same_site="lax", https_only=https_only, session_cookie="tunnelless_session")
    api.state.users = users
