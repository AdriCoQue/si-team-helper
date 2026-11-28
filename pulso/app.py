"""Servidor HTTP de Project Helper: API REST + frontend. Solo biblioteca estándar."""
from __future__ import annotations

import hmac
import json
import mimetypes
import os
import re
import sqlite3
import time
from datetime import date
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import auth, db, engine

STATIC = Path(__file__).parent / "static"
MAX_BODY = 1_000_000
LIMITER = auth.RateLimiter(limit=5, window=300)
CSRF_HEADER = ("X-Requested-With", "pulso")
CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


# ---------- validación ----------
def _num(body: dict, key: str, default: float, lo: float, hi: float) -> float:
    v = body.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise ApiError(400, f"'{key}' debe ser un número")
    try:
        v = float(v)
    except ValueError:
        raise ApiError(400, f"'{key}' debe ser un número")
    if v != v or not (lo <= v <= hi):
        raise ApiError(400, f"'{key}' debe estar entre {lo:g} y {hi:g}")
    return v


def _date(v, key: str) -> str:
    try:
        return date.fromisoformat(str(v)).isoformat()
    except ValueError:
        raise ApiError(400, f"'{key}' debe ser una fecha AAAA-MM-DD")


def _text(body: dict, key: str, default: str, maxlen: int, required=False) -> str:
    v = body.get(key, default)
    if not isinstance(v, str):
        raise ApiError(400, f"'{key}' debe ser texto")
    v = v.strip()
    if required and not v:
        raise ApiError(400, f"'{key}' es obligatorio")
    if len(v) > maxlen:
        raise ApiError(400, f"'{key}' excede {maxlen} caracteres")
    return v


def clean_task(body: dict, base: dict | None = None) -> dict:
    """Valida un payload de tarea; con `base` es una actualización parcial."""
    if not isinstance(body, dict):
        raise ApiError(400, "Se esperaba un objeto JSON")
    b = {**(base or {}), **body}
    added = b.get("added", False)
    if not isinstance(added, bool):
        raise ApiError(400, "'added' debe ser booleano")
    return dict(
        name=_text(b, "name", "Nueva tarea", 200, required=True),
        start=_date(b.get("start", date.today().isoformat()), "start"),
        planned_days=_num(b, "planned_days", 3, 0, 1000),
        progress=_num(b, "progress", 0, 0, 100),
        spent=_num(b, "spent", 0, 0, 10000),
        blocked_days=_num(b, "blocked_days", 0, 0, 10000),
        scope_added=_num(b, "scope_added", 0, 0, 10000),
        deps=_text(b, "deps", "", 100),
        added=added,
        note=_text(b, "note", "", 500),
    )


# ---------- handlers ----------
def h_health(ctx):
    return {"status": "ok"}


def h_list_projects(ctx):
    with db.session() as c:
        return db.list_projects(c)


def h_create_project(ctx):
    body = ctx["body"] or {}
    name = _text(body, "name", "", 120, required=True)
    cut = _date(body.get("cut", date.today().isoformat()), "cut")
    with db.session() as c:
        pid = db.create_project(c, name, cut)
        if body.get("demo") is True:
            db.seed_demo(c, pid)
        return db.get_project(c, pid), 201


def _project_or_404(c, pid):
    p = db.get_project(c, int(pid))
    if not p:
        raise ApiError(404, "Proyecto no encontrado")
    return p


def h_get_project(ctx):
    with db.session() as c:
        return _project_or_404(c, ctx["m"][0])


def h_update_project(ctx):
    body = ctx["body"] or {}
    with db.session() as c:
        p = _project_or_404(c, ctx["m"][0])
        name = _text(body, "name", p["name"], 120, required=True)
        cut = _date(body.get("cut", p["cut"]), "cut")
        db.update_project(c, p["id"], name, cut)
        return db.get_project(c, p["id"])


def h_delete_project(ctx):
    with db.session() as c:
        if not db.delete_project(c, int(ctx["m"][0])):
            raise ApiError(404, "Proyecto no encontrado")
    return None, 204


def h_seed(ctx):
    with db.session() as c:
        p = _project_or_404(c, ctx["m"][0])
        db.seed_demo(c, p["id"])
        return db.get_project(c, p["id"])


def h_analysis(ctx):
    with db.session() as c:
        p = _project_or_404(c, ctx["m"][0])
    return {"project": {"id": p["id"], "name": p["name"], "cut": p["cut"]},
            "analysis": engine.analyze(p)}


def h_export(ctx):
    with db.session() as c:
        return _project_or_404(c, ctx["m"][0])


def h_add_task(ctx):
    with db.session() as c:
        p = _project_or_404(c, ctx["m"][0])
        body = ctx["body"] or {}
        body.setdefault("start", p["cut"])
        num = db.add_task(c, p["id"], clean_task(body))
        return {"num": num}, 201


def h_update_task(ctx):
    with db.session() as c:
        cur = db.get_task(c, int(ctx["m"][0]))
        if not cur:
            raise ApiError(404, "Tarea no encontrada")
        db.update_task(c, cur["id"], clean_task(ctx["body"], base=cur))
        return db.get_task(c, cur["id"])


def h_delete_task(ctx):
    with db.session() as c:
        if not db.delete_task(c, int(ctx["m"][0])):
            raise ApiError(404, "Tarea no encontrada")
    return None, 204


# ---------- autenticación del líder ----------
def _client_key(ctx) -> str:
    if os.environ.get("PULSO_TRUST_PROXY") == "1":
        fwd = ctx["headers"].get("X-Forwarded-For", "")
        if fwd:
            return fwd.split(",")[-1].strip()  # el último valor lo agrega nuestro proxy
    return ctx["ip"]


def _session_cookie(ctx, token: str, max_age: int) -> dict:
    secure = (os.environ.get("PULSO_COOKIE_SECURE") == "1"
              or ctx["headers"].get("X-Forwarded-Proto") == "https")
    return {"Set-Cookie": f"{auth.COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}"
                          + ("; Secure" if secure else "")}


def _public_user(u: dict | None):
    return {"name": u["name"], "email": u["email"]} if u else None


def _start_session(c, ctx, user: dict):
    now = int(time.time())
    db.purge_sessions(c, now)
    token = auth.new_token()
    db.create_session(c, auth.hash_token(token), user["id"], now + auth.SESSION_TTL)
    return _session_cookie(ctx, token, auth.SESSION_TTL)


def h_auth_status(ctx):
    with db.session() as c:
        registered = db.user_count(c) > 0
    return {"registered": registered, "authenticated": ctx["user"] is not None,
            "user": _public_user(ctx["user"]),
            "setup_code_required": bool(os.environ.get("PULSO_SETUP_CODE")) and not registered}


def h_register(ctx):
    key = _client_key(ctx)
    wait = LIMITER.blocked(key)
    if wait:
        raise ApiError(429, f"Demasiados intentos. Espera {wait} s")
    body = ctx["body"] or {}
    if not isinstance(body, dict):
        raise ApiError(400, "Se esperaba un objeto JSON")
    name = _text(body, "name", "", 100, required=True)
    email = _text(body, "email", "", 200, required=True).lower()
    password = body.get("password")
    if not isinstance(password, str):
        raise ApiError(400, "'password' debe ser texto")
    if not auth.valid_email(email):
        raise ApiError(400, "Correo electrónico inválido")
    weak = auth.check_password_strength(password)
    if weak:
        raise ApiError(400, weak)
    expected = os.environ.get("PULSO_SETUP_CODE")
    if expected:
        given = body.get("setup_code")
        if not isinstance(given, str) or not hmac.compare_digest(given.encode(), expected.encode()):
            LIMITER.fail(key)
            raise ApiError(403, "Código de configuración incorrecto")
    with db.session() as c:
        if db.user_count(c) > 0:
            raise ApiError(409, "Ya existe un líder registrado. Inicia sesión")
        try:
            uid = db.create_leader(c, name, email, auth.hash_password(password))
        except sqlite3.IntegrityError:
            raise ApiError(409, "Ya existe un líder registrado. Inicia sesión")
        user = {"id": uid, "name": name, "email": email}
        headers = _start_session(c, ctx, user)
    LIMITER.reset(key)
    return _public_user(user), 201, headers


def h_login(ctx):
    key = _client_key(ctx)
    wait = LIMITER.blocked(key)
    if wait:
        raise ApiError(429, f"Demasiados intentos. Espera {wait} s")
    body = ctx["body"] if isinstance(ctx["body"], dict) else {}
    email, password = body.get("email"), body.get("password")
    if not isinstance(email, str) or not isinstance(password, str):
        raise ApiError(400, "Correo y contraseña son obligatorios")
    with db.session() as c:
        user = db.get_user_by_email(c, email.strip())
        if not auth.verify_password(password, user["pw_hash"] if user else None):
            LIMITER.fail(key)
            raise ApiError(401, "Correo o contraseña incorrectos")
        headers = _start_session(c, ctx, user)
    LIMITER.reset(key)
    return _public_user(user), 200, headers


def h_logout(ctx):
    token = ctx.get("token")
    if token:
        with db.session() as c:
            db.delete_session(c, auth.hash_token(token))
    return None, 204, _session_cookie(ctx, "", 0)


PUBLIC = {("GET", "/api/health"), ("GET", "/api/auth/status"), ("POST", "/api/auth/register"),
          ("POST", "/api/auth/login"), ("POST", "/api/auth/logout")}

ROUTES = [
    ("GET", r"/api/auth/status", h_auth_status),
    ("POST", r"/api/auth/register", h_register),
    ("POST", r"/api/auth/login", h_login),
    ("POST", r"/api/auth/logout", h_logout),
    ("GET", r"/api/health", h_health),
    ("GET", r"/api/projects", h_list_projects),
    ("POST", r"/api/projects", h_create_project),
    ("GET", r"/api/projects/(\d+)", h_get_project),
    ("PUT", r"/api/projects/(\d+)", h_update_project),
    ("DELETE", r"/api/projects/(\d+)", h_delete_project),
    ("POST", r"/api/projects/(\d+)/demo", h_seed),
    ("GET", r"/api/projects/(\d+)/analysis", h_analysis),
    ("GET", r"/api/projects/(\d+)/export", h_export),
    ("POST", r"/api/projects/(\d+)/tasks", h_add_task),
    ("PUT", r"/api/tasks/(\d+)", h_update_task),
    ("DELETE", r"/api/tasks/(\d+)", h_delete_task),
]
ROUTES = [(m, re.compile(p + r"$"), f) for m, p, f in ROUTES]


class Handler(BaseHTTPRequestHandler):
    server_version = "PulsoSI/1.0"

    def _send(self, status: int, payload=None, ctype="application/json; charset=utf-8",
              raw: bytes | None = None, headers: dict | None = None):
        data = raw if raw is not None else (b"" if payload is None else json.dumps(payload, ensure_ascii=False).encode())
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", CSP)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Cache-Control", "no-store" if ctype.startswith("application/json") else "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ApiError(413, "Cuerpo demasiado grande")
        if n == 0:
            return None
        try:
            return json.loads(self.rfile.read(n))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "JSON inválido")

    def _token(self) -> str | None:
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        try:
            morsel = SimpleCookie(raw).get(auth.COOKIE)
        except Exception:
            return None
        return morsel.value if morsel else None

    def _current_user(self, token: str | None):
        if not token:
            return None
        with db.session() as c:
            return db.session_user(c, auth.hash_token(token), int(time.time()))

    def _api(self, method: str, path: str):
        try:
            allowed = False
            for m, rx, fn in ROUTES:
                match = rx.match(path)
                if not match:
                    continue
                allowed = True
                if m != method:
                    continue
                # Defensa CSRF adicional a SameSite=Strict: las escrituras exigen un encabezado
                # personalizado, que un formulario o sitio externo no puede enviar.
                if method != "GET" and self.headers.get(CSRF_HEADER[0]) != CSRF_HEADER[1]:
                    raise ApiError(403, "Solicitud no permitida")
                token = self._token()
                user = self._current_user(token)
                if (method, path) not in PUBLIC and not user:
                    raise ApiError(401, "Inicia sesión para continuar")
                res = fn({"m": match.groups(), "user": user, "token": token, "headers": self.headers,
                          "ip": self.client_address[0],
                          "body": self._body() if method in ("POST", "PUT") else None})
                status, extra = 200, None
                if isinstance(res, tuple):
                    res, status, *rest = res
                    extra = rest[0] if rest else None
                return self._send(status, res, headers=extra)
            raise ApiError(405 if allowed else 404, "Método no permitido" if allowed else "Ruta no encontrada")
        except ApiError as e:
            self._send(e.status, {"error": e.message})
        except Exception as e:  # error inesperado: no filtrar detalles al cliente
            self.log_error("error interno: %r", e)
            self._send(500, {"error": "Error interno del servidor"})

    def _static(self, path: str):
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        f = (STATIC / rel).resolve()
        if STATIC.resolve() not in f.parents or not f.is_file():
            return self._send(404, {"error": "No encontrado"})
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self._send(200, ctype=ctype, raw=f.read_bytes())

    def _dispatch(self, method: str):
        path = self.path.split("?", 1)[0]
        if path.startswith("/api/"):
            return self._api(method, path.rstrip("/"))
        if method in ("GET", "HEAD"):
            return self._static(path)
        self._send(405, {"error": "Método no permitido"})

    def do_GET(self): self._dispatch("GET")
    def do_HEAD(self): self._dispatch("HEAD")
    def do_POST(self): self._dispatch("POST")
    def do_PUT(self): self._dispatch("PUT")
    def do_DELETE(self): self._dispatch("DELETE")
    def do_PATCH(self): self._dispatch("PATCH")
    def do_OPTIONS(self): self._dispatch("OPTIONS")


def make_server(host="127.0.0.1", port=8000) -> ThreadingHTTPServer:
    db.init()
    return ThreadingHTTPServer((host, port), Handler)


def set_password_cli() -> int:
    """`python -m pulso set-password`: restablece la contraseña del líder y cierra sus sesiones."""
    import getpass
    db.init()
    with db.session() as c:
        if db.user_count(c) == 0:
            print("Aún no hay un líder registrado: regístralo desde la interfaz web.")
            return 1
    pw = getpass.getpass("Nueva contraseña: ")
    if pw != getpass.getpass("Repite la contraseña: "):
        print("Las contraseñas no coinciden.")
        return 1
    weak = auth.check_password_strength(pw)
    if weak:
        print(weak)
        return 1
    with db.session() as c:
        db.set_password(c, auth.hash_password(pw))
    print("Contraseña actualizada. Se cerraron todas las sesiones abiertas.")
    return 0


def main():
    import sys
    if sys.argv[1:2] == ["set-password"]:
        raise SystemExit(set_password_cli())
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    srv = make_server(host, port)
    print(f"Project Helper escuchando en http://{host}:{port}  (base de datos: {db.DB_PATH})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
