"""Secret references with platform codecs; the model only ever sees a ref."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import stat
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from cw_core.errors import CapabilityUnavailable, Forbidden, Invalid, NotFound
from cw_core.ids import new_id
from cw_core.timeutil import iso_utc


class _KeyedStreamCodec:
    """HMAC-SHA256 counter stream + HMAC tag; key material stays in the OS store."""

    def __init__(self, key: bytes) -> None:
        if len(key) < 16:
            raise Invalid("codec key is too short")
        self.key = key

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


class ScryptCodec(_KeyedStreamCodec):
    """Portable codec for Linux/tests; DPAPI/Keychain are used on desktop."""

    def __init__(self, passphrase: str, salt: bytes) -> None:
        key = hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
        super().__init__(key)


class ScryptFileCodec(_KeyedStreamCodec):
    """Linux codec: a private 0600 seed file under the workspace.

    The file stores random seed + salt, never a human password.  Any group or
    other permission bits make the vault refuse to open instead of silently
    reading a world-readable secret.
    """

    def __init__(self, path: str | Path) -> None:
        if os.name == "nt":
            raise CapabilityUnavailable("ScryptFileCodec requires POSIX file permissions")
        self.path = Path(path)
        state = self._load_or_create()
        try:
            seed = base64.b64decode(state["seed"])
            salt = base64.b64decode(state["salt"])
        except (KeyError, ValueError, TypeError) as exc:
            raise Invalid("secret key file is malformed") from exc
        key = hashlib.scrypt(seed, salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
        super().__init__(key)

    def _load_or_create(self) -> Dict[str, Any]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            payload = json.dumps({
                "version": 1,
                "seed": base64.b64encode(os.urandom(32)).decode(),
                "salt": base64.b64encode(os.urandom(16)).decode(),
            }).encode("utf-8")
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                try:
                    with os.fdopen(fd, "wb") as handle:
                        handle.write(payload)
                finally:
                    os.chmod(self.path, 0o600)
        mode = stat.S_IMODE(self.path.stat().st_mode)
        if mode != 0o600:
            raise Invalid(f"secret key file {self.path} must have mode 0600")
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise Invalid("secret key file is unreadable") from exc
        if not isinstance(state, dict) or state.get("version") != 1:
            raise Invalid("secret key file has an unsupported version")
        return state


class SecretVault:
    def __init__(self, db, clock, codec=None, *, authorizer: Optional[Callable[..., bool]] = None,
                 audit_sink: Optional[Callable[[Dict[str, Any]], None]] = None) -> None:
        self.db = db
        self.clock = clock
        self.codec = codec
        self.authorizer = authorizer
        self.audit_sink = audit_sink
        self.audit_log: List[Dict[str, Any]] = []

    def _audit(self, record: Dict[str, Any]) -> None:
        record = {**record, "atUtc": iso_utc(self.clock.now())}
        self.audit_log.append(record)
        if len(self.audit_log) > 1000:
            del self.audit_log[: len(self.audit_log) - 1000]
        if self.audit_sink is not None:
            self.audit_sink(record)

    def _seal(self, plaintext: str) -> Dict[str, str]:
        if self.codec is None:
            raise CapabilityUnavailable("no platform secret codec is available")
        cipher, nonce = self.codec.protect(plaintext.encode("utf-8"))
        return {"cipher": base64.b64encode(cipher).decode(), "nonce": base64.b64encode(nonce).decode()}

    def _open(self, cipher: str, nonce: str) -> str:
        if self.codec is None:
            raise CapabilityUnavailable("no platform secret codec is available")
        try:
            encrypted = base64.b64decode(cipher)
            nonce_bytes = base64.b64decode(nonce)
        except (ValueError, TypeError) as exc:
            raise Invalid("stored secret is malformed") from exc
        return self.codec.unprotect(encrypted, nonce_bytes).decode("utf-8")

    def put(self, secret: str, *, secret_ref: Optional[str] = None) -> str:
        if not isinstance(secret, str) or not secret:
            raise Invalid("secret must be a non-empty string")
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

    def reveal(self, secret_ref: str, *, subject: Optional[str] = None, scope: str = "",
               purpose: str = "") -> str:
        """Reveal a secret only to an identified, authorized internal subject."""
        if not subject:
            self._audit({"action": "reveal", "secretRef": secret_ref, "subject": None,
                         "scope": scope, "purpose": purpose, "outcome": "denied",
                         "reason": "missing_subject"})
            raise Forbidden("secret reveal requires a subject")
        if self.authorizer is not None:
            allowed = self.authorizer(subject=subject, scope=scope, secret_ref=secret_ref)
            if not allowed:
                self._audit({"action": "reveal", "secretRef": secret_ref, "subject": subject,
                             "scope": scope, "purpose": purpose, "outcome": "denied",
                             "reason": "authorizer"})
                raise Forbidden("subject is not authorized to reveal this secret")
        row = self.db.one("SELECT * FROM secrets WHERE secret_ref=?", (secret_ref,))
        if row is None:
            self._audit({"action": "reveal", "secretRef": secret_ref, "subject": subject,
                         "scope": scope, "purpose": purpose, "outcome": "denied",
                         "reason": "not_found"})
            raise Invalid(f"secret {secret_ref} not found")
        plaintext = self._open(row["cipher"], row["nonce"])
        self._audit({"action": "reveal", "secretRef": secret_ref, "subject": subject,
                     "scope": scope, "purpose": purpose, "outcome": "allowed"})
        return plaintext

    def redacted(self, secret_ref: str) -> Dict[str, Any]:
        present = self.db.one("SELECT 1 FROM secrets WHERE secret_ref=?", (secret_ref,)) is not None
        return {"secretRef": secret_ref, "present": present}

    def status(self) -> Dict[str, Any]:
        return {"codec": type(self.codec).__name__ if self.codec is not None else None,
                "available": self.codec is not None}


class SecretResolver:
    """Adapter-facing resolver: callers hold a ref, never the plaintext."""

    def __init__(self, vault: SecretVault, *, subject: str = "service:model",
                 scope: str = "provider", purpose: str = "model call") -> None:
        self.vault = vault
        self.subject = subject
        self.scope = scope
        self.purpose = purpose

    def resolve(self, secret_ref: str) -> str:
        return self.vault.reveal(secret_ref, subject=self.subject, scope=self.scope, purpose=self.purpose)


def bind_provider_secret(db, vault: SecretVault, provider_id: str, secret: str, *,
                         subject: str = "author:local", secret_ref: Optional[str] = None) -> str:
    """Store the credential and write only its ref into ``providers.secret_ref``."""
    row = db.one("SELECT secret_ref FROM providers WHERE provider_id=?", (provider_id,))
    if row is None:
        raise NotFound(f"provider {provider_id} not found")
    ref = vault.put(secret, secret_ref=secret_ref or row["secret_ref"])
    with db.tx():
        db.execute(
            "UPDATE providers SET secret_ref=?, revision=revision+1 WHERE provider_id=?",
            (ref, provider_id),
        )
    vault._audit({"action": "bind", "secretRef": ref, "subject": subject,
                  "scope": f"provider:{provider_id}", "purpose": "provider secret",
                  "outcome": "allowed"})
    return ref


def provider_secret_ref(db, provider_id: str) -> Optional[str]:
    row = db.one("SELECT secret_ref FROM providers WHERE provider_id=?", (provider_id,))
    if row is None:
        raise NotFound(f"provider {provider_id} not found")
    return row["secret_ref"]


def build_secret_vault(db, clock, root: str | Path, *, authorizer=None, audit_sink=None) -> SecretVault:
    """Composition-root helper: choose the platform codec and build the vault.

    Linux uses a 0600 Scrypt seed file; Windows/macOS use DPAPI/Keychain.  A
    platform whose codec is unavailable raises CapabilityUnavailable with a
    stable code so the caller can show an actionable message.
    """
    codec = default_codec(root)
    return SecretVault(db, clock, codec=codec, authorizer=authorizer, audit_sink=audit_sink)


def default_codec(root: str | Path | None = None):
    platform = sys.platform
    if platform.startswith("win"):
        from .dpapi import DPAPICodec

        return DPAPICodec()
    if platform == "darwin":
        from .keychain import KeychainCodec

        return KeychainCodec()
    if platform.startswith("linux"):
        if root is None:
            raise CapabilityUnavailable("a workspace root is required for the Linux scrypt vault")
        return ScryptFileCodec(Path(root) / ".chapterwhale" / "secrets.key")
    raise CapabilityUnavailable(f"no secret codec is available on platform {platform}")
