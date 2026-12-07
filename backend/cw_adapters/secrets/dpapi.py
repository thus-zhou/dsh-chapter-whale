"""Windows DPAPI codec (user scope).

The module is importable on every platform; constructing the codec elsewhere
fails with a typed ``CapabilityUnavailable`` instead of silently falling back to
plaintext.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import sys

from cw_core.errors import CapabilityUnavailable

CRYPTPROTECT_UI_FORBIDDEN = 0x1


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes):
    buffer = ctypes.create_string_buffer(data, len(data))
    blob = _DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    return blob, buffer


class DPAPICodec:
    """Protect/unprotect with the current Windows user's DPAPI key."""

    def __init__(self) -> None:
        if not sys.platform.startswith("win"):
            raise CapabilityUnavailable("DPAPI is only available on Windows")
        self._crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        self._kernel32 = ctypes.windll.kernel32
        self._crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(_DATA_BLOB),
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
        ]
        self._crypt32.CryptProtectData.restype = wintypes.BOOL
        self._crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(_DATA_BLOB),
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
        ]
        self._crypt32.CryptUnprotectData.restype = wintypes.BOOL
        self._kernel32.LocalFree.argtypes = [ctypes.c_void_p]

    def protect(self, data: bytes) -> tuple[bytes, bytes]:
        blob_in, _keep_in = _blob(data)
        blob_out = _DATA_BLOB()
        ok = self._crypt32.CryptProtectData(
            ctypes.byref(blob_in), None, None, None, None, CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(blob_out),
        )
        if not ok:
            raise CapabilityUnavailable(f"DPAPI protect failed (Windows error 0x{ctypes.get_last_error() & 0xffffffff:08x})")
        try:
            payload = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            self._kernel32.LocalFree(blob_out.pbData)
        return payload, b""

    def unprotect(self, cipher: bytes, nonce: bytes) -> bytes:
        blob_in, _keep_in = _blob(cipher)
        blob_out = _DATA_BLOB()
        ok = self._crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(blob_out),
        )
        if not ok:
            raise CapabilityUnavailable(f"DPAPI unprotect failed (Windows error 0x{ctypes.get_last_error() & 0xffffffff:08x})")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            self._kernel32.LocalFree(blob_out.pbData)
