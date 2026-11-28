import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from pulso import app, auth, db

PASSWORD = "contraseña-segura-123"
LEADER = {"name": "Ana Líder", "email": "ana@equipo.com", "password": PASSWORD}


class Base(unittest.TestCase):
    """Servidor compartido por clase; base de datos nueva en cada prueba."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        db.DB_PATH = os.path.join(cls.tmp.name, "init.db")
        cls.srv = app.make_server("127.0.0.1", 0)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self._n = getattr(self, "_n", 0) + 1
        db.DB_PATH = os.path.join(self.tmp.name, f"{self.id()}.db")
        db.init()
        app.LIMITER = auth.RateLimiter(limit=5, window=300)
        os.environ.pop("PULSO_SETUP_CODE", None)
        self.cookie = None

    def call(self, method, path, body=None, cookie="auto", csrf=True):
        """Devuelve (status, cuerpo_json_o_bytes, headers)."""
        headers = {"Content-Type": "application/json"}
        if csrf:
            headers["X-Requested-With"] = "pulso"
        ck = self.cookie if cookie == "auto" else cookie
        if ck:
            headers["Cookie"] = ck
        req = urllib.request.Request(self.base + path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req) as r:
                raw, st, hd = r.read(), r.status, r.headers
        except urllib.error.HTTPError as e:
            raw, st, hd = e.read(), e.code, e.headers
        if raw and "json" in (hd.get("Content-Type") or ""):
            raw = json.loads(raw)
        return st, raw, hd

    def register(self, **over):
        st, data, hd = self.call("POST", "/api/auth/register", {**LEADER, **over}, cookie=None)
        if st == 201:
            self.cookie = hd["Set-Cookie"].split(";")[0]
        return st, data, hd


class ApiTests(Base):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.register()[0], 201)

    def test_health_and_frontend_are_public(self):
        self.assertEqual(self.call("GET", "/api/health", cookie=None)[:2], (200, {"status": "ok"}))
        st, html, _ = self.call("GET", "/", cookie=None)
        self.assertEqual(st, 200)
        self.assertIn(b"Project Helper", html)
        self.assertEqual(self.call("GET", "/app.js", cookie=None)[0], 200)

    def test_static_path_traversal_blocked(self):
        self.assertEqual(self.call("GET", "/../app.py", cookie=None)[0], 404)
        self.assertEqual(self.call("GET", "/%2e%2e/app.py", cookie=None)[0], 404)

    def test_security_headers(self):
        _, _, hd = self.call("GET", "/", cookie=None)
        self.assertIn("default-src 'self'", hd["Content-Security-Policy"])
        self.assertEqual(hd["X-Frame-Options"], "DENY")

    def test_full_project_lifecycle(self):
        st, p, _ = self.call("POST", "/api/projects", {"name": "Demo", "demo": True})
        self.assertEqual(st, 201)
        self.assertEqual(len(p["tasks"]), 7)
        pid = p["id"]

        st, res, _ = self.call("GET", f"/api/projects/{pid}/analysis")
        self.assertEqual(st, 200)
        self.assertGreater(res["analysis"]["delay_days"], 0)

        t3 = next(t for t in p["tasks"] if t["num"] == 3)
        self.assertEqual(self.call("PUT", f"/api/tasks/{t3['id']}", {"blocked_days": 0})[0], 200)
        _, res2, _ = self.call("GET", f"/api/projects/{pid}/analysis")
        ext = lambda r: next(c for c in r["analysis"]["causes"] if c["key"] == "ext")["days"]
        self.assertEqual(ext(res), 5)
        self.assertEqual(ext(res2), 0)

        st, new, _ = self.call("POST", f"/api/projects/{pid}/tasks", {"name": "Extra", "planned_days": 2})
        self.assertEqual((st, new["num"]), (201, 8))
        self.assertEqual(self.call("DELETE", f"/api/tasks/{t3['id']}")[0], 204)
        self.assertEqual(self.call("DELETE", f"/api/projects/{pid}")[0], 204)
        self.assertEqual(self.call("GET", f"/api/projects/{pid}")[0], 404)

    def test_empty_project_has_no_analysis(self):
        _, p, _ = self.call("POST", "/api/projects", {"name": "Vacío"})
        _, res, _ = self.call("GET", f"/api/projects/{p['id']}/analysis")
        self.assertIsNone(res["analysis"])

    def test_validation(self):
        _, p, _ = self.call("POST", "/api/projects", {"name": "V"})
        pid = p["id"]
        self.assertEqual(self.call("POST", "/api/projects", {"name": "  "})[0], 400)
        self.assertEqual(self.call("POST", "/api/projects", {"name": "x", "cut": "mañana"})[0], 400)
        self.assertEqual(self.call("POST", f"/api/projects/{pid}/tasks", {"progress": 150})[0], 400)
        self.assertEqual(self.call("POST", f"/api/projects/{pid}/tasks", {"planned_days": "abc"})[0], 400)
        self.assertEqual(self.call("POST", f"/api/projects/{pid}/tasks", {"start": "2026-13-45"})[0], 400)
        self.assertEqual(self.call("POST", f"/api/projects/{pid}/tasks", {"added": "si"})[0], 400)
        self.assertEqual(self.call("PUT", "/api/tasks/99999", {"name": "x"})[0], 404)
        self.assertEqual(self.call("GET", "/api/nada")[0], 404)
        self.assertEqual(self.call("PATCH", "/api/projects")[0], 405)

    def test_malformed_json(self):
        req = urllib.request.Request(self.base + "/api/projects", method="POST", data=b"{no json",
                                     headers={"Content-Type": "application/json", "X-Requested-With": "pulso",
                                              "Cookie": self.cookie})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req)
        self.assertEqual(cm.exception.code, 400)


class AuthTests(Base):
    def test_api_requires_login(self):
        for method, path in [("GET", "/api/projects"), ("POST", "/api/projects"), ("GET", "/api/projects/1"),
                             ("GET", "/api/projects/1/analysis"), ("GET", "/api/projects/1/export"),
                             ("PUT", "/api/tasks/1"), ("DELETE", "/api/tasks/1")]:
            st, data, _ = self.call(method, path, {} if method in ("POST", "PUT") else None, cookie=None)
            self.assertEqual(st, 401, f"{method} {path} debería exigir sesión")
        # cookie inventada tampoco sirve
        self.assertEqual(self.call("GET", "/api/projects", cookie="pulso_session=inventada")[0], 401)

    def test_first_user_registers_then_registration_closes(self):
        _, status, _ = self.call("GET", "/api/auth/status", cookie=None)
        self.assertEqual((status["registered"], status["authenticated"]), (False, False))

        st, user, hd = self.register()
        self.assertEqual(st, 201)
        self.assertEqual(user, {"name": "Ana Líder", "email": "ana@equipo.com"})
        flags = hd["Set-Cookie"]
        self.assertIn("HttpOnly", flags)
        self.assertIn("SameSite=Strict", flags)

        _, status, _ = self.call("GET", "/api/auth/status")
        self.assertEqual((status["registered"], status["authenticated"]), (True, True))
        self.assertEqual(self.call("GET", "/api/projects")[0], 200)

        # nadie más puede registrarse
        st, err, _ = self.call("POST", "/api/auth/register", {**LEADER, "email": "otro@x.com"}, cookie=None)
        self.assertEqual(st, 409)

    def test_register_validation(self):
        self.assertEqual(self.register(password="corta")[0], 400)
        self.assertEqual(self.register(email="no-es-correo")[0], 400)
        self.assertEqual(self.register(name="  ")[0], 400)
        self.assertEqual(self.register(password=12345678901)[0], 400)
        self.assertEqual(self.call("GET", "/api/auth/status", cookie=None)[1]["registered"], False)

    def test_login_and_logout(self):
        self.register()
        old = self.cookie
        # credenciales incorrectas: mismo mensaje exista o no el correo
        st1, e1, _ = self.call("POST", "/api/auth/login", {"email": LEADER["email"], "password": "mala-contraseña"}, cookie=None)
        st2, e2, _ = self.call("POST", "/api/auth/login", {"email": "nadie@x.com", "password": "mala-contraseña"}, cookie=None)
        self.assertEqual((st1, st2), (401, 401))
        self.assertEqual(e1, e2)

        st, user, hd = self.call("POST", "/api/auth/login", {"email": "ANA@equipo.com", "password": PASSWORD}, cookie=None)
        self.assertEqual(st, 200)
        self.cookie = hd["Set-Cookie"].split(";")[0]
        self.assertEqual(self.call("GET", "/api/projects")[0], 200)

        self.assertEqual(self.call("POST", "/api/auth/logout")[0], 204)
        self.assertEqual(self.call("GET", "/api/projects")[0], 401)  # sesión destruida en el servidor
        self.assertEqual(self.call("GET", "/api/projects", cookie=old)[0], 200)  # otra sesión sigue viva

    def test_csrf_header_required_for_writes(self):
        self.register()
        self.assertEqual(self.call("POST", "/api/auth/login", LEADER, cookie=None, csrf=False)[0], 403)
        self.assertEqual(self.call("POST", "/api/projects", {"name": "x"}, csrf=False)[0], 403)
        self.assertEqual(self.call("GET", "/api/projects", csrf=False)[0], 200)  # lecturas no lo necesitan

    def test_rate_limit_blocks_brute_force(self):
        self.register()
        bad = {"email": LEADER["email"], "password": "adivinando-123"}
        for _ in range(5):
            self.assertEqual(self.call("POST", "/api/auth/login", bad, cookie=None)[0], 401)
        # ya bloqueado: ni la contraseña correcta entra
        self.assertEqual(self.call("POST", "/api/auth/login", {**bad, "password": PASSWORD}, cookie=None)[0], 429)

    def test_setup_code_protects_first_registration(self):
        os.environ["PULSO_SETUP_CODE"] = "codigo-secreto"
        try:
            self.assertTrue(self.call("GET", "/api/auth/status", cookie=None)[1]["setup_code_required"])
            self.assertEqual(self.register()[0], 403)
            self.assertEqual(self.register(setup_code="incorrecto")[0], 403)
            self.assertEqual(self.register(setup_code="codigo-secreto")[0], 201)
        finally:
            os.environ.pop("PULSO_SETUP_CODE", None)

    def test_expired_session_is_rejected(self):
        self.register()
        self.assertEqual(self.call("GET", "/api/projects")[0], 200)
        with db.session() as c:
            c.execute("UPDATE sessions SET expires_at = 1")
        self.assertEqual(self.call("GET", "/api/projects")[0], 401)

    def test_password_and_token_are_not_stored_in_clear(self):
        self.register()
        token = self.cookie.split("=", 1)[1]
        with db.session() as c:
            pw_hash = c.execute("SELECT pw_hash FROM users").fetchone()[0]
            tokens = [r[0] for r in c.execute("SELECT token_hash FROM sessions")]
        self.assertTrue(pw_hash.startswith("scrypt$"))
        self.assertNotIn(PASSWORD, pw_hash)
        self.assertNotIn(token, tokens)

    def test_database_enforces_single_leader(self):
        self.register()
        with db.session() as c:
            with self.assertRaises(sqlite3.IntegrityError):
                db.create_leader(c, "Otro", "otro@x.com", "x")

    def test_password_reset_closes_sessions(self):
        self.register()
        with db.session() as c:
            db.set_password(c, auth.hash_password("nueva-contraseña-456"))
        self.assertEqual(self.call("GET", "/api/projects")[0], 401)
        st, _, _ = self.call("POST", "/api/auth/login", {"email": LEADER["email"], "password": "nueva-contraseña-456"}, cookie=None)
        self.assertEqual(st, 200)
        st, _, _ = self.call("POST", "/api/auth/login", {"email": LEADER["email"], "password": PASSWORD}, cookie=None)
        self.assertEqual(st, 401)


if __name__ == "__main__":
    unittest.main()
