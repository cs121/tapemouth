"""Per-user Windows DPAPI storage; environment override for headless clients."""
import ctypes
import os
from ctypes import wintypes

from app.config import data_root
from services.storage import atomic_write


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def protect(data, decrypt=False):
    if os.name != "nt":
        raise RuntimeError("Use ELEVENLABS_API_KEY on non-Windows systems.")
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    result = Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                   ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise RuntimeError("Windows could not unlock the ElevenLabs credential.")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel.LocalFree(ctypes.cast(result.data, ctypes.c_void_p))


def save_api_key(key):
    if not key.strip():
        raise ValueError("Enter an API key.")
    atomic_write(data_root() / "credentials" / "elevenlabs.dpapi", protect(key.strip().encode()))


def api_key():
    if value := os.environ.get("ELEVENLABS_API_KEY", "").strip():
        return value
    path = data_root() / "credentials" / "elevenlabs.dpapi"
    if path.exists():
        return protect(path.read_bytes(), decrypt=True).decode()
    raise ValueError("Configure the ElevenLabs API key in Settings or set ELEVENLABS_API_KEY.")
