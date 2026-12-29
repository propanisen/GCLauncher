"""Routes the game's built-in browser to the private server.

The client patch redirects the game's own requests, but the login window's "Register now" and
"Forgot password" pages are shown by a separate browser process (ZFGameBrowser.exe, Chromium) that
the patch does not reach. It loads them from account.hoyoverse.com, and it also sends its log
uploads to HoYoverse.

While the game runs, this module:

- runs a small HTTP proxy on 127.0.0.1. Connections to HoYoverse domains are answered with the
  private server's pages (TLS ends here); everything else passes through unchanged.
- sets that proxy and a local certificate authority in the game's Wine prefix only. The CA is
  created once per computer, its key never leaves it, and its name constraints let it vouch for
  the HoYoverse domains only, so it cannot impersonate any other site. On Windows, where there is
  no prefix, windows_proxy sets them for the user instead.

The prefix registry is edited only while Wine is not running for it, and the entries are removed
again after the game ended.
"""

from __future__ import annotations

import asyncio
import datetime
import hashlib
import os
import re
import shutil
import ssl
import struct
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from . import paths

DOMAINS = ("hoyoverse.com", "mihoyo.com", "hoyolab.com", "yuanshen.com")
CA_DIR = paths.DATA_DIR / "browser-ca"
LOG = paths.STATE_DIR / "browser-proxy.log"

_INET = r"Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings"
_CONNECTIONS = _INET + r"\\Connections"
_ROOT_CERTS = r"Software\\Microsoft\\SystemCertificates\\Root\\Certificates"
_MARKER = ";GCLauncher browser proxy"


class ProxyError(RuntimeError):
    pass


def log(line: str) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


def is_hoyoverse(host: str) -> bool:
    host = host.lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in DOMAINS)


# -- certificate authority ----------------------------------------------------------------------

def _ca_files() -> tuple[Path, Path]:
    return CA_DIR / "ca.key", CA_DIR / "ca.pem"


def ensure_ca():
    """Load the local CA, creating it on first use. Returns (key, cert)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key_path, cert_path = _ca_files()
    if key_path.exists() and cert_path.exists():
        key = serialization.load_pem_private_key(key_path.read_bytes(), None)
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        if cert.not_valid_after_utc > datetime.datetime.now(datetime.timezone.utc) + \
                datetime.timedelta(days=30):
            return key, cert
    CA_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(CA_DIR, 0o700)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,
                                         "GCLauncher local redirect (this computer only)")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False,
                                     key_encipherment=False, data_encipherment=False,
                                     key_agreement=False, key_cert_sign=True, crl_sign=True,
                                     encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.NameConstraints(
            permitted_subtrees=[x509.DNSName(d) for d in DOMAINS], excluded_subtrees=None),
            critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
                       critical=False)
        .sign(key, hashes.SHA256())
    )
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                           serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    os.chmod(key_path, 0o600)
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    for old in CA_DIR.glob("leaf-*.pem"):
        old.unlink(missing_ok=True)
    log("created a new local CA")
    return key, cert


def _ca_der() -> bytes:
    from cryptography.hazmat.primitives import serialization
    return ensure_ca()[1].public_bytes(serialization.Encoding.DER)


class _Certs:
    """TLS server contexts for HoYoverse host names, signed by the local CA."""

    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric import ec
        self.ca_key, self.ca_cert = ensure_ca()
        self.leaf_key = ec.generate_private_key(ec.SECP256R1())
        self.contexts: dict[str, ssl.SSLContext] = {}
        self.lock = threading.Lock()

    def context(self, host: str) -> ssl.SSLContext:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

        with self.lock:
            if host in self.contexts:
                return self.contexts[host]
            now = datetime.datetime.now(datetime.timezone.utc)
            cert = (
                x509.CertificateBuilder()
                .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)]))
                .issuer_name(self.ca_cert.subject).public_key(self.leaf_key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(days=1))
                .not_valid_after(now + datetime.timedelta(days=30))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
                               critical=False)
                .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                    self.ca_key.public_key()), critical=False)
                .sign(self.ca_key, hashes.SHA256())
            )
            safe = re.sub(r"[^a-z0-9.-]", "_", host.lower())
            path = CA_DIR / f"leaf-{safe}.pem"
            with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
                f.write(cert.public_bytes(serialization.Encoding.PEM))
                f.write(self.ca_cert.public_bytes(serialization.Encoding.PEM))
                f.write(self.leaf_key.private_bytes(serialization.Encoding.PEM,
                                                    serialization.PrivateFormat.PKCS8,
                                                    serialization.NoEncryption()))
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(path)
            ctx.set_alpn_protocols(["http/1.1"])
            self.contexts[host] = ctx
            return ctx


# -- proxy -----------------------------------------------------------------------------------

_HOP = {"host", "connection", "proxy-connection", "keep-alive", "content-length",
        "transfer-encoding", "accept-encoding", "upgrade", "te", "trailer",
        "proxy-authorization"}


def _forward(url: str, method: str, headers, body: bytes):
    req = urllib.request.Request(url, data=body or None, method=method)
    for k, v in headers:
        if k.lower() not in _HOP:
            req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.reason, r.getheaders(), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.reason, list(e.headers.items()), e.read()


async def _read_request(reader):
    head = await reader.readuntil(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    method, target, _version = lines[0].split(" ", 2)
    headers = []
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers.append((k.strip(), v.strip()))
    length = int(next((v for k, v in headers if k.lower() == "content-length"), "0") or 0)
    body = await reader.readexactly(length) if length else b""
    return method, target, headers, body


_CACHE_HEADERS = {"cache-control", "expires", "etag", "last-modified", "age", "pragma"}


def _response(status, reason, headers, data, keep_alive: bool, no_store: bool = False) -> bytes:
    """no_store: the browser must not keep the answer, or it would show the server's page under
    HoYoverse's address even after the redirect is off."""
    out = [f"HTTP/1.1 {status} {reason}"]
    for k, v in headers:
        name = k.lower()
        if name in _HOP or name == "content-encoding" or (no_store and name in _CACHE_HEADERS):
            continue
        out.append(f"{k}: {v}")
    if no_store:
        out.append("Cache-Control: no-store")
    out.append(f"Content-Length: {len(data)}")
    out.append("Connection: " + ("keep-alive" if keep_alive else "close"))
    return ("\r\n".join(out) + "\r\n\r\n").encode("latin-1") + data


async def _pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except Exception:  # noqa: BLE001
        pass
    finally:
        try:
            writer.close()
        except Exception:  # noqa: BLE001
            pass


class BrowserProxy:
    """The proxy, run on its own thread with its own event loop."""

    def __init__(self, server_base_url: str):
        self.server = server_base_url.rstrip("/")
        self.certs = _Certs()
        self.port = 0
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._error: BaseException | None = None

    # The browser's HTTPS to HoYoverse: answered by the server.
    async def _serve_hoyoverse(self, host, reader, writer):
        while True:
            try:
                method, target, headers, body = await _read_request(reader)
            except Exception:  # noqa: BLE001
                break
            try:
                status, reason, rh, data = await asyncio.to_thread(
                    _forward, self.server + target, method, headers, body)
            except Exception as e:  # noqa: BLE001
                status, reason, rh, data = 502, "Bad Gateway", [], str(e).encode()
            log(f"{host} {method} {target[:100]} -> server {status}")
            writer.write(_response(status, reason, rh, data, keep_alive=True, no_store=True))
            await writer.drain()
        writer.close()

    async def _handle(self, reader, writer):
        try:
            method, target, headers, body = await _read_request(reader)
        except Exception:  # noqa: BLE001
            writer.close()
            return
        if method == "CONNECT":
            host, _, port = target.rpartition(":")
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await writer.drain()
            if is_hoyoverse(host):
                try:
                    await writer.start_tls(self.certs.context(host))
                except Exception as e:  # noqa: BLE001
                    log(f"TLS with the browser failed for {host}: {e!r}")
                    writer.close()
                    return
                await self._serve_hoyoverse(host, reader, writer)
                return
            try:
                up_r, up_w = await asyncio.open_connection(host, int(port or 443))
            except Exception as e:  # noqa: BLE001
                log(f"tunnel to {target} failed: {e}")
                writer.close()
                return
            await asyncio.gather(_pipe(reader, up_w), _pipe(up_r, writer))
            return
        # Plain HTTP with an absolute URL.
        parts = urlsplit(target)
        path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
        ours = is_hoyoverse(parts.hostname or "")
        url = self.server + path if ours else target
        try:
            status, reason, rh, data = await asyncio.to_thread(_forward, url, method, headers,
                                                               body)
        except Exception as e:  # noqa: BLE001
            status, reason, rh, data = 502, "Bad Gateway", [], str(e).encode()
        writer.write(_response(status, reason, rh, data, keep_alive=False, no_store=ours))
        await writer.drain()
        writer.close()

    def _run(self):
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            srv = loop.run_until_complete(asyncio.start_server(self._handle, "127.0.0.1", 0))
            self.port = srv.sockets[0].getsockname()[1]
        except BaseException as e:  # noqa: BLE001
            self._error = e
            self._ready.set()
            return
        self._ready.set()
        log(f"proxy on 127.0.0.1:{self.port} -> {self.server}")
        try:
            loop.run_forever()
        finally:
            srv.close()
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()

    def start(self) -> int:
        self._thread = threading.Thread(target=self._run, name="browser-proxy", daemon=True)
        self._thread.start()
        self._ready.wait(10)
        if self._error or not self.port:
            raise ProxyError(f"browser proxy did not start: {self._error}")
        return self.port

    def stop(self) -> None:
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(5)
        log("proxy stopped")


# -- Wine prefix registry ------------------------------------------------------------------------

def wine_running(prefix: Path) -> bool:
    """True if a wineserver (or any Wine process) for this prefix is alive."""
    want = str(prefix.expanduser().resolve())
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            env = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
            comm = Path(f"/proc/{pid}/comm").read_text().strip()
        except OSError:
            continue
        if comm != "wineserver" and not comm.endswith(".exe"):
            continue
        for item in env:
            if item.startswith(b"WINEPREFIX="):
                value = item[len(b"WINEPREFIX="):].decode(errors="replace")
                try:
                    if str(Path(value).expanduser().resolve()) == want:
                        return True
                except OSError:
                    pass
    return False


def wait_for_wine_exit(prefix: Path, timeout: float = 30) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if not wine_running(prefix):
            return True
        time.sleep(0.5)
    return not wine_running(prefix)


def _user_reg(prefix: Path) -> Path:
    return prefix.expanduser() / "user.reg"


def _hex(data: bytes) -> str:
    return ",".join(f"{b:02x}" for b in data)


def _connection_settings(proxy: str, bypass: str) -> bytes:
    p, b = proxy.encode(), bypass.encode()
    return (struct.pack("<III", 0x46, 1, 3) + struct.pack("<I", len(p)) + p
            + struct.pack("<I", len(b)) + b + struct.pack("<I", 0) + b"\0" * 32)


class _Reg:
    """Minimal editor for Wine's user.reg: sections of "name"=value lines."""

    def __init__(self, text: str):
        self.lines = text.split("\n")

    def text(self) -> str:
        return "\n".join(self.lines)

    def _find(self, key: str) -> int | None:
        head = "[" + key + "]"
        for i, line in enumerate(self.lines):
            if line.lower().startswith(head.lower() + " ") or line.lower() == head.lower():
                return i
        return None

    def _end(self, start: int) -> int:
        i = start + 1
        while i < len(self.lines) and self.lines[i].strip() != "" \
                and not self.lines[i].startswith("["):
            i += 1
        return i

    def _value(self, key: str, name: str) -> tuple[int, int] | None:
        """Line span of a value; Wine wraps long hex values onto lines ending in a backslash."""
        start = self._find(key)
        if start is None:
            return None
        prefix = f'"{name}"='.lower()
        end = self._end(start)
        for i in range(start + 1, end):
            if self.lines[i].lower().startswith(prefix):
                j = i
                while j + 1 < end and self.lines[j].rstrip().endswith("\\"):
                    j += 1
                return i, j + 1
        return None

    def set(self, key: str, name: str, value: str) -> None:
        start = self._find(key)
        if start is None:
            if self.lines and self.lines[-1] != "":
                self.lines.append("")
            self.lines += [f"[{key}] {int(time.time())}", f'"{name}"={value}', ""]
            return
        span = self._value(key, name)
        if span:
            self.lines[span[0]:span[1]] = [f'"{name}"={value}']
        else:
            self.lines.insert(self._end(start), f'"{name}"={value}')

    def delete(self, key: str, name: str) -> None:
        span = self._value(key, name)
        if span:
            del self.lines[span[0]:span[1]]

    def get(self, key: str, name: str) -> str | None:
        """The value with Wine's line wrapping removed."""
        span = self._value(key, name)
        if not span:
            return None
        raw = "".join(l.strip().removesuffix("\\") for l in self.lines[span[0]:span[1]])
        return raw.split("=", 1)[1]

    def drop(self, key: str) -> None:
        start = self._find(key)
        if start is None:
            return
        end = self._end(start)
        while end < len(self.lines) and self.lines[end].strip() == "":
            end += 1
        del self.lines[start:end]


def prefix_value(prefix: Path, key: str, name: str) -> str | None:
    """A value from the prefix's user.reg as Wine writes it, None if it is not there."""
    try:
        return _Reg(_user_reg(prefix).read_text(encoding="utf-8", errors="replace")).get(key, name)
    except OSError:
        return None


def _ca_reg_key() -> str:
    der = _ca_der()
    return _ROOT_CERTS + "\\\\" + hashlib.sha1(der).hexdigest().upper()


def _write_reg(path: Path, reg: _Reg) -> None:
    backup = path.with_name("user.reg.gclauncher-backup")
    if not backup.exists():
        backup.write_bytes(path.read_bytes())
    tmp = path.with_name("user.reg.gclauncher-tmp")
    tmp.write_text(reg.text(), encoding="utf-8")
    tmp.replace(path)


def install(prefix: Path, port: int, server_host: str) -> None:
    """Point the prefix's browser at the proxy and trust the local CA. Wine must not run."""
    path = _user_reg(prefix)
    if not path.exists():
        raise ProxyError("the Wine prefix is not set up yet; it is used from the next start on")
    if wine_running(prefix):
        raise ProxyError("Wine is still running for this prefix")
    der = _ca_der()
    reg = _Reg(path.read_text(encoding="utf-8"))
    proxy = f"127.0.0.1:{port}"
    # The game's own requests already go to the server; let them skip the proxy.
    bypass = f"<local>;{server_host}"
    reg.set(_INET, "ProxyEnable", "dword:00000001")
    reg.set(_INET, "ProxyServer", f'"{proxy}"')
    reg.set(_INET, "ProxyOverride", f'"{bypass}"')
    settings = _connection_settings(proxy, bypass)
    reg.set(_CONNECTIONS, "DefaultConnectionSettings", "hex:" + _hex(settings))
    reg.set(_CONNECTIONS, "SavedLegacySettings", "hex:" + _hex(settings))
    blob = struct.pack("<III", 32, 1, len(der)) + der
    reg.set(_ca_reg_key(), "Blob", "hex:" + _hex(blob))
    _write_reg(path, reg)
    log(f"prefix {prefix}: proxy {proxy} and the local CA set")


def uninstall(prefix: Path) -> bool:
    """Remove what install() set. Returns False if Wine still runs (nothing changed then)."""
    path = _user_reg(prefix)
    if not path.exists():
        return True
    if wine_running(prefix):
        return False
    reg = _Reg(path.read_text(encoding="utf-8"))
    ours_inet = (reg.get(_INET, "ProxyServer") or "").startswith('"127.0.0.1:')
    ours_conn = _hex(b"127.0.0.1:") in (reg.get(_CONNECTIONS, "DefaultConnectionSettings") or "")
    try:
        ca_key = _ca_reg_key()
    except Exception:  # noqa: BLE001 - no CA could be made, so none of ours is in the prefix
        ca_key = None
    ours_ca = ca_key is not None and reg.get(ca_key, "Blob") is not None
    if not (ours_inet or ours_conn or ours_ca):
        return True
    if ours_inet:
        reg.set(_INET, "ProxyEnable", "dword:00000000")
        reg.delete(_INET, "ProxyServer")
        reg.delete(_INET, "ProxyOverride")
    if ours_conn:
        reg.drop(_CONNECTIONS)
    if ours_ca:
        reg.drop(ca_key)
    _write_reg(path, reg)
    log(f"prefix {prefix}: proxy and local CA removed")
    return True


def is_installed(prefix: Path) -> bool:
    path = _user_reg(prefix)
    if not path.exists():
        return False
    reg = _Reg(path.read_text(encoding="utf-8"))
    return (reg.get(_INET, "ProxyServer") or "").startswith('"127.0.0.1:')


def clear_browser_cache(game_dir: Path | None) -> None:
    """Empty the in-game browser's HTTP cache.

    The browser keeps HoYoverse's account page in it and then shows that copy without asking the
    network, so the proxy never sees the request. Only the HTTP cache goes; the browser rebuilds
    it, and logins, settings and local storage stay.
    """
    if not game_dir:
        return
    for cache in Path(game_dir).glob("*_Data/webCaches/*/Cache"):
        try:
            shutil.rmtree(cache)
            log(f"cleared the in-game browser cache {cache}")
        except OSError as e:
            log(f"could not clear {cache}: {e}")


def cleanup(prefix: Path) -> None:
    """Undo what a crashed session left behind (at launcher start)."""
    if os.name == "nt":
        from . import windows_proxy

        windows_proxy.uninstall(log)
    elif not wine_running(prefix):
        uninstall(prefix)


class Session:
    """One game run: proxy up and the browser pointed at it; close() undoes both."""

    def __init__(self, prefix: Path, server_base_url: str, server_host: str,
                 game_dir: Path | None = None):
        self.prefix = prefix
        self.game_dir = game_dir
        clear_browser_cache(game_dir)
        self.proxy = BrowserProxy(server_base_url)
        port = self.proxy.start()
        try:
            if os.name == "nt":
                from . import windows_proxy

                bypass = f"<local>;{server_host}"
                windows_proxy.install(port, server_host,
                                      _connection_settings(f"127.0.0.1:{port}", bypass),
                                      _ca_der(), log)
            else:
                install(prefix, port, server_host)
        except Exception:
            if os.name == "nt":
                from . import windows_proxy

                windows_proxy.uninstall(log)
            self.proxy.stop()
            raise

    def close(self, wait: float = 30) -> bool:
        """Wait for the game to exit, remove the browser settings, stop the proxy."""
        if os.name == "nt":
            from . import windows_proxy

            done = windows_proxy.uninstall(log)
            clear_browser_cache(self.game_dir)
            self.proxy.stop()
            return done
        exited = wait_for_wine_exit(self.prefix, wait)
        done = uninstall(self.prefix)
        if exited:
            clear_browser_cache(self.game_dir)  # so a later run without the redirect sees HoYoverse's page
        self.proxy.stop()
        if not done:
            log("Wine still ran; the prefix entries are removed at the next launcher start")
        return done
