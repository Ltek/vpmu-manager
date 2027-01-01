"""VPMU Manager: paths, saved state, downloads and processes. Standard library only (Python 3.9+)."""

from __future__ import annotations

import json
import ntpath
import os
import re
import shutil
import subprocess
import threading
import time
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from vm_version import VERSION

APP_DIR = Path(__file__).resolve().parent
DATA = Path(os.environ.get("VPMU_MANAGER_DATA") or APP_DIR / "data")  # settings, notes, history, logs: keep
HOME = DATA.parent
DOWNLOADS = HOME / "downloads"  # everything in it can be deleted and fetched again
ROMS = HOME / "roms"  # ROM sets built while there was no table yet: keep
AGENT = f"VPMU-Manager/{VERSION}"
WINDOWS = os.name == "nt"
NO_WINDOW = 0x08000000 if WINDOWS else 0
_lock = threading.RLock()


class Blocked(Exception):
    """Something the user has to do first; the message says what."""


class Cancelled(Blocked):
    """The user pressed Cancel: the work stops at its next step, nothing half done is kept."""


# ---------------------------------------------------------------- saved state

def load_json(name: str, default: Any) -> Any:
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save_json(name: str, value: Any) -> None:
    with _lock:
        DATA.mkdir(parents=True, exist_ok=True)
        part = DATA / (name + ".part")
        part.write_text(json.dumps(value, indent=1), encoding="utf-8")
        os.replace(part, DATA / name)


def tidy_old_downloads() -> None:
    """Up to 2026.12.26.9 downloads and waiting ROM sets were under ``data``: move them out, once."""
    old = DATA / "downloads"
    if not old.is_dir():
        return
    moves = [(p, ROMS / p.name) for p in (old / "software" / "ready").glob("*")]
    moves += [(p, DOWNLOADS / p.name) for p in (old / "software").glob("*") if p.name != "ready"]
    for source, dest in moves:
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(dest))
    left = any(p.is_file() for p in (old / "software").rglob("*"))
    if not left:  # what remains are VPMU's setup and update ZIPs
        shutil.rmtree(old, ignore_errors=True)


def settings() -> dict[str, Any]:
    return load_json("settings.json", {})


def set_setting(key: str, value: Any) -> None:
    with _lock:
        s = settings()
        if value in (None, "", {}):
            s.pop(key, None)
        else:
            s[key] = value
        save_json("settings.json", s)


def set_ui(key: str, value: str) -> None:
    with _lock:
        save_json("ui.json", {**load_json("ui.json", {}), key: value})


def log(text: str) -> None:
    """The history shown on the Updates tab."""
    with _lock:
        h = load_json("history.json", [])
        h.append({"when": time.strftime("%Y-%m-%d %H:%M:%S"), "text": text})
        save_json("history.json", h[-500:])
    print(text, flush=True)


# ---------------------------------------------------------------- web

def https_context() -> ssl.SSLContext:
    """The default trust store, plus every certificate in Windows' own CA and ROOT stores: some security software
    (antivirus HTTPS inspection, a corporate proxy) puts its own root there, trusted by Windows and so by a browser,
    but not read by ``ssl.create_default_context()`` on the embeddable Python this app ships with — that shows up as
    "self-signed certificate in certificate chain" for a page a browser opens fine. ``ssl.enum_certificates`` is
    Windows-only, so this is untested off Windows; it is written defensively (every store, every cert tried on its
    own, each failure to parse one ignored) so a store this has not seen does as little harm as possible."""
    ctx = ssl.create_default_context()
    if os.name != "nt" or not hasattr(ssl, "enum_certificates"):
        return ctx
    added = 0
    for store in ("CA", "ROOT", "MY"):
        try:
            certs = ssl.enum_certificates(store)
        except OSError:
            continue
        for der, encoding, _trusted in certs:  # _trusted is True or a tuple of usage OIDs: a root is wanted either way
            if encoding != "x509_asn1":
                continue
            try:
                pem = ssl.DER_cert_to_PEM_cert(der)
                ctx.load_verify_locations(cadata=pem)
                added += 1
            except (ssl.SSLError, ValueError):
                pass
    if added:
        log(f"Loaded {added} certificate(s) from Windows' own store for HTTPS")
    return ctx


def _peer_certificate(host: str, port: int, timeout: int) -> bytes | None:
    """The server's own (leaf) certificate, DER, with no verification: only to read its own fields, never trusted
    as proof of identity."""
    probe = ssl.create_default_context()
    probe.check_hostname = False
    probe.verify_mode = ssl.CERT_NONE
    with socket.create_connection((host, port), timeout=timeout) as sock:
        with probe.wrap_socket(sock, server_hostname=host) as ssock:
            return ssock.getpeercert(binary_form=True)


# the Authority Information Access extension's OID (1.3.6.1.5.5.7.1.1), and inside it, the CA Issuers access
# method's OID (1.3.6.1.5.5.7.48.2): DER-encoded, as a plain byte string to search for rather than a full ASN.1
# parse, since every field here is fixed-length and the one that is not (the URI) follows a predictable tag
_AIA_CA_ISSUERS_OID = bytes.fromhex("06082b06010505073002")


def ca_issuer_url(der: bytes) -> str:
    """The URL this certificate's own Authority Information Access extension names for its issuer's certificate
    ("CA Issuers"); "" when the certificate has none. This is exactly what a browser follows when a server does not
    send its intermediate certificate(s) itself."""
    i = der.find(_AIA_CA_ISSUERS_OID)
    if i < 0:
        return ""
    pos = i + len(_AIA_CA_ISSUERS_OID)
    # a GeneralName, context-specific primitive tag 6 (uniformResourceIdentifier): 0x86, then a length byte (short
    # form only: an AIA URL is never 128 bytes or longer in practice, and long-form adds nothing this needs)
    if pos + 2 > len(der) or der[pos] != 0x86 or der[pos + 1] & 0x80:
        return ""
    length = der[pos + 1]
    start = pos + 2
    try:
        return der[start:start + length].decode("ascii")
    except UnicodeDecodeError:
        return ""


def missing_intermediate(der: bytes, timeout: int = 15) -> str:
    """The issuer's certificate, as PEM, fetched from this certificate's own Authority Information Access URL; ""
    when it has none or it could not be fetched. The same step a browser takes when a server does not send its
    intermediate certificate(s) itself."""
    url = ca_issuer_url(der)
    if not url.startswith("http://") and not url.startswith("https://"):
        return ""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - the certificate's own stated address
            body = r.read()
    except (OSError, ValueError):
        return ""
    try:
        return ssl.DER_cert_to_PEM_cert(body)
    except ssl.SSLError:
        try:
            return body.decode("ascii") if "BEGIN CERTIFICATE" in body.decode("ascii", "replace") else ""
        except UnicodeDecodeError:
            return ""


def missing_chain(der: bytes, timeout: int = 15, limit: int = 5) -> list[str]:
    """Every certificate :func:`missing_intermediate` can reach by walking each one's own Authority Information
    Access the same way, from this one up towards a root -- a server may not send one link, or several. Stops at
    the first it cannot fetch, a self-signed one (nothing further to fetch), or ``limit`` certificates, whichever
    comes first."""
    chain: list[str] = []
    current = der
    for _ in range(limit):
        pem = missing_intermediate(current, timeout)
        if not pem:
            break
        chain.append(pem)
        try:
            next_der = ssl.PEM_cert_to_DER_cert(pem)
        except ssl.SSLError:
            break
        if ca_issuer_url(next_der) == ca_issuer_url(current):  # the same link again: stop rather than loop forever
            break
        current = next_der
    return chain


def tls_diagnosis(host: str, port: int = 443, timeout: int = 10) -> str:
    """Why a site's own certificate does not verify, once the certificate itself is not the reason (this app's own
    trust, Windows' store included, already has enough roots): most often the site is not sending the intermediate
    certificate(s) between its own and the trusted root, which a browser's own, separate certificate store or its
    own fetching of missing intermediates can paper over. ``fetch`` tries that fetch itself first; this explains it
    when that did not work either."""
    try:
        der = _peer_certificate(host, port, timeout)
        if not der:
            return "the site sent no certificate to look at"
        return (f"the connection and the handshake itself work ({len(der)} bytes of certificate received from "
                f"{host}:{port}); the site most likely does not send the certificate(s) between its own and a "
                "trusted root, which a browser can sometimes still complete and this app tried the same way and "
                "could not")
    except (OSError, ssl.SSLError) as exc:
        return f"could not even connect without checking the certificate ({exc}); the network, not just trust, may be the problem"


def verified_context(url: str, timeout: int = 15) -> ssl.SSLContext:
    """An ``ssl.SSLContext`` good for a real request to ``url``: the default (certificate-store-backed) one, unless
    that would fail only because the server does not send its own full certificate chain, in which case the missing
    link(s) are fetched the way a browser does (see :func:`missing_chain`) and added. Every caller that makes an
    HTTPS request (``fetch``, ``final_name``, ``download``) goes through this, so all three recover the same way;
    none of them should build or pass their own context. A probe connection is made and then closed without being
    reused for the real request, which opens its own: simpler, and the cost is one extra handshake only when a
    certificate problem is about to happen anyway."""
    ctx = https_context()
    host, port = urllib.parse.urlparse(url).hostname, urllib.parse.urlparse(url).port or 443
    if not host:
        return ctx
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=host):
                return ctx  # verifies fine already: nothing to add
    except ssl.SSLCertVerificationError:
        pass
    except (OSError, ssl.SSLError):
        return ctx  # a different problem (network, hostname mismatch, ...): let the real request raise its own error
    try:
        der = _peer_certificate(host, port, timeout)
    except (OSError, ssl.SSLError):
        return ctx
    for pem in missing_chain(der, timeout):
        try:
            ctx.load_verify_locations(cadata=pem)
        except ssl.SSLError:
            pass
    return ctx


def fetch(url: str, timeout: int = 30, gzip: bool = False) -> str:
    """``gzip``: ask for it compressed (the VPS database: 8.5 MB plain, 1.8 MB compressed)."""
    ctx = verified_context(url, timeout)
    try:
        headers = {"User-Agent": AGENT, **({"Accept-Encoding": "gzip"} if gzip else {})}
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:  # noqa: S310 - fixed https addresses
            data = r.read()
            if r.headers.get("Content-Encoding", "").lower() == "gzip":
                import gzip as gz
                data = gz.decompress(data)
            return data.decode("utf-8", errors="replace")
    except urllib.error.URLError as exc:
        if not (isinstance(exc.reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(exc)):
            raise
        host = urllib.parse.urlparse(url).hostname or url
        port = urllib.parse.urlparse(url).port or 443
        raise OSError(f"{exc} -- {host}: {tls_diagnosis(host, port)}") from exc


def file_name(url: str) -> str:
    name = url.split("?")[0].split("#")[0].rstrip("/").rsplit("/", 1)[-1]
    name = re.sub(r"[^A-Za-z0-9._ ()+-]", "_", name).strip(" .")
    return name or "download.bin"


def final_name(url: str) -> str:
    """The file's name after redirects (Chicago Gaming's links all end in /latest), or as the server names it
    (Google Drive's links end in /download)."""
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30, context=verified_context(url)) as r:  # noqa: S310 - https, checked again by download()
        said = re.search(r'filename="([^"]+)"', str(r.headers.get("Content-Disposition") or ""))
        name = file_name(said.group(1).replace("\\", "/")) if said else file_name(r.geturl())
    # VPMU's builder knows a Cactus Canyon file by its name
    return "CactusCanyon_" + name if name.startswith("Lyman_Sheats") else name


# the user's rule: a drive must have at least 10% more free space than a download and its unpacking need
SPACE_MARGIN = 1.10


def gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e8 else f"{n / 1e6:.0f} MB"


def free_space(folder: Path) -> tuple[int, str]:
    """Free bytes on the drive ``folder`` is on (it need not exist yet), and that drive's name."""
    p = Path(folder)
    while not p.exists() and p.parent != p:
        p = p.parent
    return shutil.disk_usage(p).free, (p.anchor or str(p))


def check_space(folder: Path, need: int, what: str, hint: str = "",
                done: str = "Nothing was downloaded or changed.") -> None:
    """Blocked unless the drive of ``folder`` has ``need`` bytes free and 10% to spare."""
    if need <= 0:
        return
    free, drive = free_space(folder)
    want = int(need * SPACE_MARGIN)
    if free < want:
        raise Blocked(f"Not enough free space on {drive}: {what} needs {gb(need)}, {gb(want)} with 10% to spare, "
                      f"and {drive} has {gb(free)} free. {done}{hint}")


def remote_size(url: str) -> int:
    """The size of the file at ``url`` as the server says, or 0 when it does not say (or cannot be asked)."""
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": AGENT})
        with urllib.request.urlopen(req, timeout=30, context=verified_context(url)) as r:  # noqa: S310 - https
            return int(r.headers.get("Content-Length") or 0)
    except (OSError, ValueError):
        return 0


def download(url: str, dest: Path, progress: Callable[[str, float], None] | None = None,
             cancel: threading.Event | None = None, unpacked: float = 0.0, hint: str = "") -> Path:
    """HTTPS download to ``dest``; goes on where an interrupted one left off, and checks the size. Before anything
    is written, the drive must have room for the rest of the download plus ``unpacked`` times the file's size (what
    unpacking or building from it takes), with 10% to spare."""
    if not url.startswith("https://"):
        raise OSError("Only https downloads are taken: " + url)
    if dest.is_file():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.is_file() else 0
    headers = {"User-Agent": AGENT}
    if have:
        headers["Range"] = f"bytes={have}-"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60, context=verified_context(url)) as r:  # noqa: S310
        if not r.geturl().startswith("https://"):
            raise OSError("The download was redirected to an address that is not https.")
        if "text/html" in str(r.headers.get("Content-Type") or "").lower():  # a "try again later" page, not the file
            raise Blocked(f"The server gave a web page instead of {dest.name} (Google Drive does this when a file has been "
                          "downloaded too often). Try later, or download it in your browser and tick Maker File.")
        if have and getattr(r, "status", 200) != 206:
            have = 0
        length = int(r.headers.get("Content-Length") or 0)
        total = have + length if length else 0
        if total:
            check_space(dest.parent, length + int(total * unpacked),
                        f"{dest.name} ({gb(total)}" + (", and unpacking it)" if unpacked else ")"), hint)
        done = have
        with open(part, "ab" if have else "wb") as f:
            while True:
                if cancel is not None and cancel.is_set():
                    raise Blocked("Stopped. Start it again to go on where it left off.")
                chunk = r.read(1024 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(f"Downloading {dest.name}: {done / 1e6:,.0f} MB"
                             + (f" of {total / 1e6:,.0f} MB" if total else ""), done / total if total else -1)
    if total and done != total:
        raise OSError(f"The download of {dest.name} is incomplete. Try again: it goes on where it stopped.")
    os.replace(part, dest)
    return dest


# ---------------------------------------------------------------- processes

def run(args: list[str], input_text: str = "", timeout: int = 600) -> tuple[int, str]:
    """Run a program with no window; returns its exit code and everything it printed."""
    p = subprocess.run(args, input=input_text.encode("utf-8"), capture_output=True, timeout=timeout,
                       creationflags=NO_WINDOW, check=False)
    return p.returncode, (p.stdout + p.stderr).decode("utf-8", errors="replace")


def processes() -> set[str]:
    if not WINDOWS:
        return set()
    code, out = run(["tasklist", "/FO", "CSV", "/NH"], timeout=30)
    return {line.split('","')[0].strip('"').lower() for line in out.splitlines() if line.startswith('"')} if code == 0 else set()


def vpx_running(names: set[str] | None = None) -> bool:
    return any(n.startswith("vpinballx") for n in (processes() if names is None else names))


def popper_running(names: set[str] | None = None) -> bool:
    return bool((processes() if names is None else names) & {"pinupmenu.exe", "pinuppopper.exe", "pinupplayer.exe"})


def norm_path(p: str) -> str:
    """A Windows path, case- and separator-normalised, no trailing backslash: so two spellings of one folder
    compare equal."""
    return ntpath.normcase(ntpath.normpath(p)).rstrip("\\")


def _is_this_computer(host: str) -> bool:
    """Whether a UNC path's server name is this machine's own: a share reached by hostname (``\\\\ARCADE-PIN\\...``)
    is the same place as the local path under it, not a genuinely remote one. "This computer's own network name"
    under Folders and options is checked too, for when the automatic guess (the real computer name) misses it."""
    if not host:
        return False
    try:
        import socket
        mine = {os.environ.get("COMPUTERNAME", "").lower(), socket.gethostname().lower()}
        said = settings().get("this_computer_name", "").strip().lower()
        if said:
            mine.add(said)
        return host.lower() in mine or host.lower() == "localhost"
    except OSError:
        return False


def _local_share_path(share: str) -> str:
    """The real local folder a Windows share name points at (``NetShareGetInfo``, level 2's ``shi2_path``); "" if
    it cannot be found. Only meant to be called once the share's own server is known to be this machine."""
    try:
        import ctypes

        class ShareInfo2(ctypes.Structure):
            _fields_ = [("shi2_netname", ctypes.c_wchar_p), ("shi2_type", ctypes.c_uint32),
                        ("shi2_remark", ctypes.c_wchar_p), ("shi2_permissions", ctypes.c_uint32),
                        ("shi2_max_uses", ctypes.c_uint32), ("shi2_current_uses", ctypes.c_uint32),
                        ("shi2_path", ctypes.c_wchar_p), ("shi2_passwd", ctypes.c_wchar_p)]

        buf = ctypes.c_void_p()
        res = ctypes.windll.netapi32.NetShareGetInfo(None, share, 2, ctypes.byref(buf))
        if res != 0 or not buf.value:
            return ""
        try:
            return ctypes.cast(buf, ctypes.POINTER(ShareInfo2)).contents.shi2_path or ""
        finally:
            ctypes.windll.netapi32.NetApiBufferFree(buf)
    except (OSError, AttributeError, ImportError):
        return ""


# ---------- the cabinet's folder, on the cabinet and over the network
# Two settings under Folders and options: the cabinet's folder as the cabinet writes it (``C:\\vPinball``) and the
# same folder over the network (``\\\\ARCADE-PIN\\vPinball``).  The app runs "over the network" when its own
# folder is under the network one (started from another PC).  Paths are then opened through the network one, and
# written for VPX, Popper and VPMU (which run on the cabinet) in the cabinet's own form.


def cabinet_roots() -> tuple[str, str]:
    """``(on the cabinet, over the network)`` as the user wrote them (no trailing backslash); "" when not set."""
    s = settings()
    clean = lambda v: ntpath.normpath(str(v).strip().strip('"')).rstrip("\\") if str(v or "").strip() else ""  # noqa: E731
    return clean(s.get("cabinet_local")), clean(s.get("cabinet_network"))


def _swap(path: str, old: str, new: str) -> str | None:
    """``path`` moved from under ``old`` to under ``new``; None when it is not under ``old``."""
    if not (path and old and new):
        return None
    n, o = norm_path(str(path).strip().strip('"')), norm_path(old)
    if n == o or n.startswith(o + "\\"):
        rest = ntpath.normpath(str(path).strip().strip('"'))[len(o):]
        return new + rest
    return None


def _app_dir_forms() -> list[str]:
    """The app's own folder, also as a mapped drive's network path (started from ``Z:\\...``)."""
    return path_forms(str(APP_DIR), cabinet=False)


def on_network() -> bool:
    """The app was started from the cabinet's folder over the network (its own folder is under the network one)."""
    local, net = cabinet_roots()
    if not net:
        return False
    return any(_swap(f, net, local or net) is not None for f in _app_dir_forms())


def to_here(path: str) -> str:
    """A cabinet path as this computer opens it: over the network, ``C:\\vPinball\\...`` becomes
    ``\\\\ARCADE-PIN\\vPinball\\...``; on the cabinet, unchanged."""
    if not path or not on_network():
        return path
    local, net = cabinet_roots()
    return _swap(path, local, net) or path


def to_cabinet(path: str) -> str:
    """A path as the cabinet writes it (for VPX, Popper and VPMU settings): ``\\\\ARCADE-PIN\\vPinball\\...`` becomes
    ``C:\\vPinball\\...``. Unchanged when it is not under the network folder, or the settings are not filled in."""
    local, net = cabinet_roots()
    return (_swap(path, net, local) if local else None) or path


def mode_file(name: str) -> str:
    """What the app found is kept apart per place it runs: ``scan.json`` on the cabinet, ``scan-network.json`` over
    the network, so the two never mix."""
    return name.replace(".json", "-network.json") if on_network() else name


def path_forms(path: str, cabinet: bool = True) -> list[str]:
    """A path as written, and (Windows) the same place written as a mapped drive, a network path, or (a UNC path
    naming this machine's own hostname) the matching local path: a games or Tables folder may be known as
    ``Z:\\...`` under one name, ``\\\\nas\\...`` under another, or ``\\\\THIS-MACHINE\\share\\...`` under a third when
    a table was installed or chosen by its own computer's network name instead of a local drive letter."""
    out = [norm_path(path)]
    local, net = cabinet_roots() if cabinet else ("", "")
    for other in (_swap(path, local, net), _swap(path, net, local)):
        if other:
            out.append(norm_path(other))
    if os.name != "nt" or not path:
        return out
    norm = norm_path(path)
    if len(norm) > 1 and norm.startswith("\\\\") and norm[1] != ":":
        parts = [p for p in norm.lstrip("\\").split("\\", 2) if p]
        if len(parts) >= 2 and _is_this_computer(parts[0]):
            local_root = _local_share_path(parts[1])
            if local_root:
                tail = "\\" + parts[2] if len(parts) > 2 else ""
                out.append(norm_path(local_root + tail))
    try:
        import ctypes
        import string
        remotes: dict[str, str] = {}
        for c in string.ascii_uppercase:
            buf = ctypes.create_unicode_buffer(1024)
            size = ctypes.c_ulong(1024)
            if ctypes.windll.mpr.WNetGetConnectionW(f"{c}:", buf, ctypes.byref(size)) == 0:
                remotes[c] = buf.value
        if len(norm) > 1 and norm[1] == ":" and norm[0].upper() in remotes:
            out.append(norm_path(remotes[norm[0].upper()] + norm[2:]))
        else:
            for c, unc in remotes.items():
                u = norm_path(unc)
                if norm == u or norm.startswith(u + "\\"):
                    out.append(norm_path(f"{c}:" + norm[len(u):]))
    except (OSError, AttributeError, ImportError):
        pass
    return out


def same_place(a: str, b: str) -> bool:
    """Whether two paths are the same folder or file, whichever way each is written (a mapped drive, a network
    path, or plain case/separator differences)."""
    return bool(set(path_forms(a)) & set(path_forms(b)))


def sqlite_uri(path: Path, mode: str) -> str:
    """A database's SQLite URI, network paths (\\\\server\\share) included."""
    p = path.as_posix()
    if p.startswith("//"):
        p = "//" + p
    return f"file:{urllib.parse.quote(p, safe='/:')}?mode={mode}"


def version_key(v: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", v or "")) or (0,)
