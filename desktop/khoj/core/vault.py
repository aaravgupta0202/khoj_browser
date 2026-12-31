"""Encrypts saved passwords and API keys.

A random 256-bit key encrypts secrets with AES-GCM. The key itself is wrapped by the operating
system: DPAPI on Windows (only this Windows user can unwrap it), the system keyring elsewhere.
If neither is available the vault stays locked and nothing is saved.
"""
import base64
import os
import secrets
import string
import sys
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    src = Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
    dst = Blob()
    crypt32 = ctypes.windll.crypt32
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(dst)):
        raise OSError("DPAPI failed")
    try:
        return ctypes.string_at(dst.data, dst.size)
    finally:
        ctypes.windll.kernel32.LocalFree(dst.data)


class Vault:
    def __init__(self, store):
        self.store = store
        self.error = ""
        try:
            self._aes = AESGCM(self._load_key())
        except Exception as e:
            self._aes = None
            self.error = f"Secure storage is unavailable: {e}"

    def _load_key(self):
        path = self.store.dir / "vault.key"
        if sys.platform == "win32":
            if path.exists():
                return _dpapi(path.read_bytes(), False)
            key = AESGCM.generate_key(256)
            path.write_bytes(_dpapi(key, True))
            return key
        import keyring
        name = str(self.store.dir)
        saved = keyring.get_password("Khoj Browser", name)
        if saved:
            return base64.b64decode(saved)
        key = AESGCM.generate_key(256)
        keyring.set_password("Khoj Browser", name, base64.b64encode(key).decode())
        return key

    @property
    def ready(self):
        return self._aes is not None

    def seal(self, text: str, context: str) -> bytes:
        if not self._aes:
            raise RuntimeError(self.error)
        nonce = os.urandom(12)
        return nonce + self._aes.encrypt(nonce, text.encode(), context.encode())

    def open(self, blob: bytes, context: str) -> str:
        if not self._aes:
            raise RuntimeError(self.error)
        return self._aes.decrypt(blob[:12], blob[12:], context.encode()).decode()

    # passwords ---------------------------------------------------------------
    def save(self, origin, username, password):
        blob = self.seal(password, f"{origin}\n{username}")
        self.store.run(
            "INSERT INTO passwords(origin,username,secret,added) VALUES(?,?,?,?) "
            "ON CONFLICT(origin,username) DO UPDATE SET secret=excluded.secret, added=excluded.added",
            origin, username, blob, time.time())

    def reveal(self, row):
        return self.open(row["secret"], f"{row['origin']}\n{row['username']}")

    def logins(self, origin):
        rows = self.store.rows("SELECT * FROM passwords WHERE origin=? ORDER BY used DESC, added DESC", origin)
        return [{"id": r["id"], "username": r["username"], "password": self.reveal(r)} for r in rows]

    def all(self):
        return self.store.rows("SELECT id,origin,username,secret,added FROM passwords ORDER BY origin")

    # named secrets (API keys) --------------------------------------------------
    def set_secret(self, name, value):
        if value:
            self.store.set_kv(f"secret.{name}", base64.b64encode(self.seal(value, name)).decode())
        else:
            self.store.del_kv(f"secret.{name}")

    def secret(self, name):
        raw = self.store.kv(f"secret.{name}")
        return self.open(base64.b64decode(raw), name) if raw else ""


def generate(length=20):
    pools = [string.ascii_lowercase, string.ascii_uppercase, string.digits, "!@#$%^&*-_=+?"]
    chars = [secrets.choice(p) for p in pools]
    chars += [secrets.choice("".join(pools)) for _ in range(max(8, length) - len(chars))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def weakness(password):
    """A plain-language reason the password is weak, or ''."""
    classes = sum(any(c in pool for c in password) for pool in
                  (string.ascii_lowercase, string.ascii_uppercase, string.digits, string.punctuation))
    if len(password) < 8:
        return "shorter than 8 characters"
    if len(password) < 12 and classes < 3:
        return "short and simple"
    if len(set(password)) < 5:
        return "repeats the same characters"
    return ""
