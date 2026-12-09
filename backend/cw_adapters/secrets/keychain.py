"""macOS Keychain codec.

A random 32-byte master key lives in the login Keychain as a generic password;
secret payloads are protected with that key.  Non-macOS construction fails with
``CapabilityUnavailable``.
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys

from cw_core.errors import CapabilityUnavailable, Invalid
from .vault import _KeyedStreamCodec


class KeychainCodec(_KeyedStreamCodec):
    def __init__(self, *, service: str = "com.chapterwhale.model-secrets",
                 account: str = "chapterwhale-vault") -> None:
        if sys.platform != "darwin":
            raise CapabilityUnavailable("Keychain is only available on macOS")
        self.service = service
        self.account = account
        super().__init__(self._master_key())

    def _master_key(self) -> bytes:
        found = subprocess.run(
            ["security", "find-generic-password", "-s", self.service, "-a", self.account, "-w"],
            capture_output=True, text=True, check=False,
        )
        if found.returncode == 0 and found.stdout.strip():
            try:
                key = base64.b64decode(found.stdout.strip())
            except (ValueError, TypeError) as exc:
                raise Invalid("Keychain entry is not valid base64") from exc
            if len(key) >= 32:
                return key
        key = os.urandom(32)
        encoded = base64.b64encode(key).decode()
        added = subprocess.run(
            ["security", "add-generic-password", "-s", self.service, "-a", self.account,
             "-w", encoded, "-U"],
            capture_output=True, text=True, check=False,
        )
        if added.returncode != 0:
            raise CapabilityUnavailable(
                f"Keychain refused to store the vault key: {added.stderr.strip()[:200]}"
            )
        return key
