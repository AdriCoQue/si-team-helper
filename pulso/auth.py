"""Autenticación del líder del equipo (solo biblioteca estándar).

* Contraseñas con scrypt y sal aleatoria por usuario.
* Sesiones: token aleatorio de 256 bits; en la base solo se guarda su hash SHA-256.
* Limitador de intentos fallidos por IP para frenar fuerza bruta.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time

SESSION_TTL = 7 * 24 * 3600  # 7 días
COOKIE = "pulso_session"
MIN_PASSWORD = 10
_N, _R, _P = 2 ** 14, 8, 1
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    """Tiempo similar exista o no el usuario (evita revelar si el correo existe)."""
    try:
        _, n, r, p, salt, expected = (stored or DUMMY).split("$")
        dk = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt),
                            n=int(n), r=int(r), p=int(p), dklen=32)
        ok = hmac.compare_digest(dk, bytes.fromhex(expected))
    except (ValueError, TypeError):
        return False
    return ok and stored is not None


DUMMY = hash_password(secrets.token_hex(8))


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def valid_email(email: str) -> bool:
    return len(email) <= 200 and bool(_EMAIL.match(email))


def check_password_strength(password: str) -> str | None:
    if len(password) < MIN_PASSWORD:
        return f"La contraseña debe tener al menos {MIN_PASSWORD} caracteres"
    if len(password) > 200:
        return "La contraseña es demasiado larga"
    return None


class RateLimiter:
    """Bloquea una IP tras `limit` fallos dentro de `window` segundos."""

    def __init__(self, limit: int = 5, window: int = 300):
        self.limit, self.window = limit, window
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str) -> list[float]:
        now = time.time()
        recent = [t for t in self._fails.get(key, []) if now - t < self.window]
        self._fails[key] = recent
        return recent

    def blocked(self, key: str) -> int:
        """Segundos restantes de bloqueo (0 si puede intentar)."""
        with self._lock:
            recent = self._recent(key)
            if len(recent) >= self.limit:
                return max(1, int(self.window - (time.time() - recent[0])))
            return 0

    def fail(self, key: str) -> None:
        with self._lock:
            self._recent(key).append(time.time())

    def reset(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)
