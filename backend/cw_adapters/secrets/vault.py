"""Secret references with platform codecs; the model only ever sees a ref."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from typing import Any, Dict, Optional

from cw_core.errors import Invalid
from cw_core.ids import new_id
from cw_core.timeutil import iso_utc


class SecretVault:
    def __init__(self, db, clock, codec=None) -> None:
        self.db = db
        self.clock = clock
        self.codec = codec

    def _seal(self, plaintext: str) -> Dict[str, str]:
        if self.codec is None:
            raise Invalid("no platform codec available; use the protected input channel")
        cipher, nonce = self.codec.protect(plaintext.encode("utf-8"))
        return {"cipher": base64.b64encode(cipher).decode(), "nonce": base64.b64encode(nonce).decode()}

    def _open(self, cipher: str, nonce: str) -> str:
        if self.codec is None:
            raise Invalid("no platform codec available")
        return self.codec.unprotect(base64.b64decode(cipher), base64.b64decode(nonce)).decode("utf-8")

    def put(self, secret: str, *, secret_ref: Optional[str] = None) -> str:
        ref = secret_ref or new_id("sec")
        sealed = self._seal(secret)
        now = iso_utc(self.clock.now())
        with self.db.tx():
            self.db.execute(
                "INSERT INTO secrets (secret_ref, cipher, nonce, created_utc, updated_utc)"
                " VALUES (?,?,?,?,?) ON CONFLICT(secret_ref) DO UPDATE SET cipher=excluded.cipher,"
                " nonce=excluded.nonce, updated_utc=excluded.updated_utc",
                (ref, sealed["cipher"], sealed["nonce"], now, now),
            )
        return ref

    def reveal(self, secret_ref: str) -> str:
        row = self.db.one("SELECT * FROM secrets WHERE secret_ref=?", (secret_ref,))
        if row is None:
            raise Invalid(f"secret {secret_ref} not found")
        return self._open(row["cipher"], row["nonce"])

    def redacted(self, secret_ref: str) -> Dict[str, Any]:
        return {"secretRef": secret_ref, "present": True}


class ScryptCodec:
    """Portable fallback codec for Linux tests; DPAPI/Keychain are used on desktop."""

    def __init__(self, passphrase: str, salt: bytes) -> None:
        self.key = hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)

    def _stream(self, nonce: bytes, length: int) -> bytes:
        out = b""
        counter = 0
        while len(out) < length:
            out += hmac.new(self.key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest()
            counter += 1
        return out[:length]

    def protect(self, data: bytes) -> tuple[bytes, bytes]:
        nonce = os.urandom(16)
        stream = self._stream(nonce, len(data))
        cipher = bytes(a ^ b for a, b in zip(data, stream))
        tag = hmac.new(self.key, nonce + cipher, hashlib.sha256).digest()
        return cipher + tag, nonce

    def unprotect(self, cipher: bytes, nonce: bytes) -> bytes:
        body, tag = cipher[:-32], cipher[-32:]
        expected = hmac.new(self.key, nonce + body, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, expected):
            raise Invalid("secret failed integrity check")
        stream = self._stream(nonce, len(body))
        return bytes(a ^ b for a, b in zip(body, stream))
