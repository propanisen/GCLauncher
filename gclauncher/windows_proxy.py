"""The browser redirect on Windows itself (see browser_proxy for what it does and why).

On Linux the proxy and the local CA go into the game's Wine prefix only. On Windows there is no
such separate environment, so:

- the proxy is set in the user's own Internet Settings (HKEY_CURRENT_USER, no admin rights) only
  while the game runs. The user's previous settings are saved first and put back afterwards, also
  after a crash (at the next launcher start).
- the local CA is added to the user's trusted root certificates once. Windows asks the user to
  confirm that. Its name constraints let it vouch for the HoYoverse domains only, so it cannot be
  used for any other site, and it stays installed for the next game starts.
"""

from __future__ import annotations

import json
import os

from . import paths

WINDOWS = os.name == "nt"
SAVED = paths.DATA_DIR / "browser-proxy-saved.json"

_INET = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
_CONNECTIONS = _INET + r"\Connections"
# (key, value name) pairs the redirect changes.
_VALUES = ((_INET, "ProxyEnable"), (_INET, "ProxyServer"), (_INET, "ProxyOverride"),
           (_CONNECTIONS, "DefaultConnectionSettings"))


def _read(key: str, name: str):
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            value, kind = winreg.QueryValueEx(k, name)
    except FileNotFoundError:
        return None
    if isinstance(value, bytes):
        value = {"hex": value.hex()}
    return [value, kind]


def _write(key: str, name: str, saved) -> None:
    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
        if saved is None:
            try:
                winreg.DeleteValue(k, name)
            except FileNotFoundError:
                pass
            return
        value, kind = saved
        if isinstance(value, dict):
            value = bytes.fromhex(value["hex"])
        winreg.SetValueEx(k, name, 0, kind, value)


def _settings_changed() -> None:
    """Tell running programs (and the game's browser) that the proxy settings changed."""
    import ctypes

    wininet = ctypes.windll.wininet
    wininet.InternetSetOptionW(None, 39, None, 0)  # INTERNET_OPTION_SETTINGS_CHANGED
    wininet.InternetSetOptionW(None, 37, None, 0)  # INTERNET_OPTION_REFRESH


def install(port: int, server_host: str, connection_settings: bytes, ca_der: bytes,
            log=lambda _m: None) -> None:
    import winreg

    if not SAVED.exists():  # after a crash the file still holds the user's real settings
        SAVED.parent.mkdir(parents=True, exist_ok=True)
        SAVED.write_text(json.dumps([[k, n, _read(k, n)] for k, n in _VALUES]), encoding="utf-8")
    proxy = f"127.0.0.1:{port}"
    _write(_INET, "ProxyEnable", [1, winreg.REG_DWORD])
    _write(_INET, "ProxyServer", [proxy, winreg.REG_SZ])
    _write(_INET, "ProxyOverride", [f"<local>;{server_host}", winreg.REG_SZ])
    _write(_CONNECTIONS, "DefaultConnectionSettings",
           [{"hex": connection_settings.hex()}, winreg.REG_BINARY])
    _settings_changed()
    log(f"Windows: proxy {proxy} set for this user")
    trust_ca(ca_der, log)


def uninstall(log=lambda _m: None) -> bool:
    """Put the user's own proxy settings back. True when nothing of ours is left."""
    if not SAVED.exists():
        return True
    for key, name, saved in json.loads(SAVED.read_text(encoding="utf-8")):
        _write(key, name, saved)
    SAVED.unlink()
    _settings_changed()
    log("Windows: the user's proxy settings are back")
    return True


def is_installed() -> bool:
    return SAVED.exists()


# -- trusted root certificate ---------------------------------------------------------------------

def _root_store():
    import ctypes

    crypt32 = ctypes.windll.crypt32
    crypt32.CertOpenStore.restype = ctypes.c_void_p
    store = crypt32.CertOpenStore(
        ctypes.c_char_p(10),          # CERT_STORE_PROV_SYSTEM_W
        0, None, 0x00010000,          # CERT_SYSTEM_STORE_CURRENT_USER
        ctypes.c_wchar_p("Root"))
    if not store:
        raise OSError("cannot open the user's root certificate store")
    return crypt32, ctypes.c_void_p(store)


def ca_trusted(ca_der: bytes) -> bool:
    import ctypes
    import hashlib

    crypt32, store = _root_store()
    try:
        digest = hashlib.sha1(ca_der).digest()

        class CRYPT_HASH_BLOB(ctypes.Structure):
            _fields_ = [("cbData", ctypes.c_ulong), ("pbData", ctypes.c_char_p)]

        blob = CRYPT_HASH_BLOB(len(digest), digest)
        crypt32.CertFindCertificateInStore.restype = ctypes.c_void_p
        found = crypt32.CertFindCertificateInStore(
            store, 0x00000001, 0, 0x00010000,  # X509_ASN_ENCODING, CERT_FIND_SHA1_HASH
            ctypes.byref(blob), None)
        if found:
            crypt32.CertFreeCertificateContext(ctypes.c_void_p(found))
        return bool(found)
    finally:
        crypt32.CertCloseStore(store, 0)


def trust_ca(ca_der: bytes, log=lambda _m: None) -> None:
    """Add the local CA to the user's trusted roots; Windows shows its own confirmation."""
    import ctypes

    if ca_trusted(ca_der):
        return
    crypt32, store = _root_store()
    try:
        ok = crypt32.CertAddEncodedCertificateToStore(
            store, 0x00000001, ctypes.c_char_p(ca_der), len(ca_der),
            3, None)  # CERT_STORE_ADD_REPLACE_EXISTING
    finally:
        crypt32.CertCloseStore(store, 0)
    if not ok:
        raise OSError("the local certificate was not added (declined in the Windows prompt?)")
    log("Windows: local CA added to the user's trusted root certificates")


def remove_ca(ca_der: bytes, log=lambda _m: None) -> bool:
    """Take the local CA out of the user's trusted roots again (Windows asks to confirm)."""
    import ctypes
    import hashlib

    crypt32, store = _root_store()
    try:
        digest = hashlib.sha1(ca_der).digest()

        class CRYPT_HASH_BLOB(ctypes.Structure):
            _fields_ = [("cbData", ctypes.c_ulong), ("pbData", ctypes.c_char_p)]

        blob = CRYPT_HASH_BLOB(len(digest), digest)
        crypt32.CertFindCertificateInStore.restype = ctypes.c_void_p
        found = crypt32.CertFindCertificateInStore(
            store, 0x00000001, 0, 0x00010000, ctypes.byref(blob), None)
        if not found:
            return True
        ok = bool(crypt32.CertDeleteCertificateFromStore(ctypes.c_void_p(found)))
    finally:
        crypt32.CertCloseStore(store, 0)
    if ok:
        log("Windows: local CA removed from the user's trusted root certificates")
    return ok
