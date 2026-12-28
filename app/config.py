from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
BIN_DIR = ROOT / "bin"
VENDOR_DIR = ROOT / "vendor"
DATA_DIR = Path(os.environ.get("LINKPICK_DATA") or (ROOT / "data")).resolve()
JOBS_DIR = DATA_DIR / "jobs"
CACHE_DIR = DATA_DIR / "cache"
PROBE_DIR = CACHE_DIR / "probes"
IMAGE_CACHE_DIR = CACHE_DIR / "images"
TMP_DIR = DATA_DIR / "tmp"
SETTINGS_PATH = DATA_DIR / "settings.json"
COOKIE_PATH = DATA_DIR / "cookies.txt"

APP_NAME = "拾取 LinkPick"
APP_VERSION = "1.0.7"

IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0

_settings_lock = threading.RLock()
_engine_lock = threading.Lock()
_engines_cache: dict | None = None
_version_cache: dict[str, str] = {}


def ensure_dirs() -> None:
    for d in (DATA_DIR, JOBS_DIR, CACHE_DIR, PROBE_DIR, IMAGE_CACHE_DIR, TMP_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _env() -> dict:
    env = os.environ.copy()
    # PyInstaller-based engines extract themselves into TEMP. Some Windows setups
    # deny a copied binary access to the user's roaming temp directory, so keep
    # the engine temp folder inside our own data directory.
    try:
        TMP_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    env["TEMP"] = str(TMP_DIR)
    env["TMP"] = str(TMP_DIR)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    vendor = str(VENDOR_DIR)
    old = env.get("PYTHONPATH", "")
    if vendor not in old.split(os.pathsep):
        env["PYTHONPATH"] = os.pathsep.join(x for x in (vendor, old) if x)
    return env


CHILD_ENV = _env()


def refresh_child_env() -> None:
    CHILD_ENV.clear()
    CHILD_ENV.update(_env())


def _first_existing(paths: list[Path | str | None]) -> Path | None:
    for item in paths:
        if not item:
            continue
        p = Path(item)
        try:
            if p.is_file():
                return p.resolve()
        except OSError:
            continue
    return None


def _which(name: str) -> Path | None:
    found = shutil.which(name)
    return Path(found).resolve() if found else None


def ytdlp_path() -> Path | None:
    exe = "yt-dlp.exe" if IS_WINDOWS else "yt-dlp"
    return _first_existing(
        [
            os.environ.get("LINKPICK_YTDLP"),
            BIN_DIR / exe,
            BIN_DIR / "yt-dlp.exe",
            BIN_DIR / "yt-dlp",
            _which("yt-dlp"),
            _which("yt-dlp.exe"),
            Path("C:/zzml/app/yt-dlp/yt-dlp.exe"),
            Path.home() / ".local" / "bin" / "yt-dlp",
        ]
    )


def ytdlp_module_available() -> bool:
    try:
        import yt_dlp  # noqa: F401
        return True
    except Exception:
        return False


def ytdlp_version() -> str:
    try:
        import yt_dlp
        return str(getattr(getattr(yt_dlp, "version", None), "__version__", "") or "")
    except Exception:
        return ""


def js_runtime_path() -> Path | None:
    """JavaScript runtime used by yt-dlp-ejs to solve YouTube challenges."""
    return _first_existing(
        [
            os.environ.get("LINKPICK_JS_RUNTIME"),
            BIN_DIR / ("qjs.exe" if IS_WINDOWS else "qjs"),
            BIN_DIR / ("node.exe" if IS_WINDOWS else "node"),
            _which("qjs"),
            _which("qjs.exe"),
            _which("node"),
            _which("node.exe"),
        ]
    )


def ffmpeg_path() -> Path | None:
    exe = "ffmpeg.exe" if IS_WINDOWS else "ffmpeg"
    ytdlp = ytdlp_path()
    sibling = ytdlp.parent / exe if ytdlp else None
    return _first_existing(
        [
            os.environ.get("LINKPICK_FFMPEG"),
            BIN_DIR / exe,
            BIN_DIR / "ffmpeg.exe",
            _which("ffmpeg"),
            Path("C:/zzml/app/yt-dlp/ffmpeg.exe"),
            sibling,
        ]
    )


def ffprobe_path() -> Path | None:
    exe = "ffprobe.exe" if IS_WINDOWS else "ffprobe"
    ffmpeg = ffmpeg_path()
    sibling = ffmpeg.parent / exe if ffmpeg else None
    return _first_existing(
        [
            os.environ.get("LINKPICK_FFPROBE"),
            BIN_DIR / exe,
            BIN_DIR / "ffprobe.exe",
            _which("ffprobe"),
            Path("C:/zzml/app/yt-dlp/ffprobe.exe"),
            sibling,
        ]
    )


def curl_path() -> Path | None:
    return _first_existing(
        [
            os.environ.get("LINKPICK_CURL"),
            _which("curl"),
            Path("C:/Windows/System32/curl.exe"),
        ]
    )


def _run_version(cmd: list[str], timeout: int = 12) -> str:
    try:
        r = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            env=CHILD_ENV,
            creationflags=CREATE_NO_WINDOW,
        )
        out = (r.stdout or b"").decode("utf-8", "replace").strip()
        err = (r.stderr or b"").decode("utf-8", "replace").strip()
        text = out or err
        return text.splitlines()[0][:140] if text else ""
    except Exception as exc:  # pragma: no cover - diagnostics only
        return f"error: {exc}"


def gallery_version() -> str:
    try:
        import gallery_dl  # type: ignore

        return str(getattr(gallery_dl, "__version__", "unknown"))
    except Exception:
        return ""


def get_engines(refresh: bool = False) -> dict:
    global _engines_cache
    with _engine_lock:
        if _engines_cache is not None and not refresh:
            return _engines_cache
        yt = ytdlp_path()
        yt_module = ytdlp_module_available()
        yt_version = ytdlp_version() if yt_module else (_run_version([str(yt), "--version"]) if yt else "")
        js_runtime = js_runtime_path()
        ff = ffmpeg_path()
        fp = ffprobe_path()
        gv = gallery_version()
        engines = {
            "yt-dlp": {
                "available": bool(yt_module or yt),
                "path": str(VENDOR_DIR / "yt_dlp") if yt_module else (str(yt) if yt else ""),
                "version": yt_version,
                "javascript": str(js_runtime) if js_runtime else "",
            },
            "ffmpeg": {
                "available": bool(ff),
                "path": str(ff) if ff else "",
                "version": _run_version([str(ff), "-version"]).replace("ffmpeg version ", "") if ff else "",
            },
            "ffprobe": {
                "available": bool(fp),
                "path": str(fp) if fp else "",
                "version": _run_version([str(fp), "-version"]).replace("ffprobe version ", "") if fp else "",
            },
            "gallery-dl": {
                "available": bool(gv),
                "path": str(VENDOR_DIR / "gallery_dl"),
                "version": gv,
            },
            "python": {
                "available": True,
                "path": sys.executable,
                "version": sys.version.split()[0],
            },
        }
        _engine_cache_ok = engines["yt-dlp"]["available"] and engines["ffmpeg"]["available"] and engines["ffprobe"]["available"]
        engines["ready"] = bool(_engine_cache_ok)
        _engines_cache = engines
        return engines


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def load_settings() -> dict:
    default = {"proxy": ""}
    with _settings_lock:
        if SETTINGS_PATH.exists():
            try:
                data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    default.update({k: v for k, v in data.items() if k in ("proxy",)})
            except Exception:
                pass
        return default


def save_settings(settings: dict) -> dict:
    clean = {"proxy": str(settings.get("proxy") or "").strip()}
    with _settings_lock:
        ensure_dirs()
        tmp = SETTINGS_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, SETTINGS_PATH)
    return clean


def validate_proxy(proxy: str) -> str:
    proxy = (proxy or "").strip()
    if not proxy:
        return ""
    p = urlparse(proxy)
    if p.scheme not in ("http", "https", "socks5", "socks5h", "socks4") or not p.hostname:
        raise ValueError("代理地址格式应为 http://127.0.0.1:7890 或 socks5://127.0.0.1:1080")
    return proxy


# ---------------------------------------------------------------------------
# cookies.txt
# ---------------------------------------------------------------------------

def cookies_path() -> str | None:
    return str(COOKIE_PATH) if COOKIE_PATH.is_file() else None


def _iter_cookie_lines(text: str):
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        is_http_only = line.startswith("#HttpOnly_")
        if line.startswith("#") and not is_http_only:
            continue
        if is_http_only:
            line = line[len("#HttpOnly_"):]
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain, flag, path, secure, expires, name, value = parts[:7]
        yield {
            "domain": domain.strip().lower(),
            "include_subdomains": flag.upper() == "TRUE",
            "path": path or "/",
            "secure": secure.upper() == "TRUE",
            "expires": expires,
            "name": name,
            "value": value,
        }


def validate_cookie_text(text: str) -> dict:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("cookies.txt 内容为空")
    if len(text.encode("utf-8")) > 4 * 1024 * 1024:
        raise ValueError("cookies.txt 太大（上限 4MB）")
    rows = list(_iter_cookie_lines(text))
    if not rows:
        raise ValueError("未识别到 Netscape 格式的 Cookie 行（需要 7 列、以 Tab 分隔）")
    domains = sorted({r["domain"].lstrip(".") for r in rows if r["domain"]})
    return {"count": len(rows), "domains": domains, "text": text}


def cookie_info() -> dict:
    if not COOKIE_PATH.is_file():
        return {"present": False, "count": 0, "domains": [], "filename": "", "updated_at": 0}
    try:
        text = COOKIE_PATH.read_text(encoding="utf-8", errors="replace")
        rows = list(_iter_cookie_lines(text))
        domains = sorted({r["domain"].lstrip(".") for r in rows if r["domain"]})
        return {
            "present": True,
            "count": len(rows),
            "domains": domains[:30],
            "filename": "cookies.txt",
            "updated_at": COOKIE_PATH.stat().st_mtime,
        }
    except Exception:
        return {"present": False, "count": 0, "domains": [], "filename": "", "updated_at": 0}


def save_cookie_text(text: str) -> dict:
    info = validate_cookie_text(text)
    with _settings_lock:
        ensure_dirs()
        tmp = COOKIE_PATH.with_suffix(".tmp")
        tmp.write_text(info["text"], encoding="utf-8")
        os.replace(tmp, COOKIE_PATH)
    return cookie_info()


def delete_cookies() -> None:
    with _settings_lock:
        try:
            COOKIE_PATH.unlink()
        except FileNotFoundError:
            pass


def _cookie_domain_matches(host: str, domain: str, include_subdomains: bool) -> bool:
    """RFC 6265-style domain match that respects the include_subdomains flag."""
    host = (host or "").strip().lower().rstrip(".")
    raw = (domain or "").strip().lower()
    if not host or not raw:
        return False
    # The Netscape TRUE/FALSE column is authoritative: a host-only cookie
    # (FALSE) must never be sent to subdomains, even if its domain is stored
    # with a legacy leading dot.
    allow_subdomains = bool(include_subdomains)
    bare = raw.lstrip(".")
    if not bare:
        return False
    if host == bare:
        return True
    return allow_subdomains and host.endswith("." + bare)


def _cookie_path_matches(request_path: str, cookie_path: str) -> bool:
    """RFC 6265 path match: /foo matches /foo and /foo/bar, never /foobar."""
    request_path = request_path or "/"
    cookie_path = cookie_path or "/"
    if not cookie_path.startswith("/"):
        cookie_path = "/" + cookie_path
    if request_path == cookie_path:
        return True
    if not request_path.startswith(cookie_path):
        return False
    if cookie_path.endswith("/"):
        return True
    return len(request_path) > len(cookie_path) and request_path[len(cookie_path)] == "/"


def cookie_header_for(url: str, path: str | None = None) -> str:
    """Build a Cookie header for a URL using the local Netscape cookies file."""
    file_path = Path(path) if path else COOKIE_PATH
    if not file_path.is_file():
        return ""
    parsed_url = urlparse(url)
    host = (parsed_url.hostname or "").strip().lower().rstrip(".")
    target_path = parsed_url.path or "/"
    is_https = parsed_url.scheme.lower() == "https"
    pairs: list[str] = []
    try:
        rows = list(_iter_cookie_lines(file_path.read_text(encoding="utf-8", errors="replace")))
    except Exception:
        return ""
    for row in rows:
        if not _cookie_domain_matches(host, row["domain"], row["include_subdomains"]):
            continue
        if row["secure"] and not is_https:
            continue
        if not _cookie_path_matches(target_path, row["path"]):
            continue
        pairs.append(f'{row["name"]}={row["value"]}')
    return "; ".join(pairs)


# ---------------------------------------------------------------------------
# Signed local image proxy
# ---------------------------------------------------------------------------

_image_key_lock = threading.Lock()
_image_keys: dict[str, bytes] = {}


def _image_key_path() -> Path:
    return DATA_DIR / "image-signing.key"


def image_sign_key() -> bytes:
    """Return the persistent per-data-dir key used to sign /api/image URLs."""
    path = _image_key_path()
    cache_key = str(path)
    cached = _image_keys.get(cache_key)
    if cached:
        return cached
    with _image_key_lock:
        cached = _image_keys.get(cache_key)
        if cached:
            return cached
        key = b""
        try:
            if path.is_file():
                key = bytes.fromhex(path.read_text(encoding="ascii").strip())
                if len(key) != 32:
                    key = b""
        except Exception:
            key = b""
        if not key:
            key = secrets.token_bytes(32)
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
                tmp.write_text(key.hex(), encoding="ascii")
                os.replace(tmp, path)
                if not IS_WINDOWS:
                    try:
                        os.chmod(path, 0o600)
                    except OSError:
                        pass
            except OSError:
                # Read-only data dir: fall back to an in-process key. URLs stay
                # consistent for this run, but will not verify after a restart.
                pass
        _image_keys[cache_key] = key
        return key


def _image_signature(url: str, referer: str) -> str:
    msg = f"{url}\n{referer or ''}".encode("utf-8")
    return hmac.new(image_sign_key(), msg, hashlib.sha256).hexdigest()[:32]


def sign_image_url(url: str, referer: str = "") -> str:
    return _image_signature(url, referer or "")


def verify_image_signature(url: str, referer: str, signature: str) -> bool:
    if not url or not signature:
        return False
    try:
        expected = _image_signature(url, referer or "")
        return hmac.compare_digest(expected, str(signature))
    except Exception:
        return False


def proxy_for_requests(proxy: str) -> dict | None:
    proxy = (proxy or "").strip()
    if not proxy:
        return None
    return {"http": proxy, "https": proxy}


def static_version() -> str:
    parts = [APP_VERSION]
    for name in ("app.js", "app.css", "index.html"):
        p = WEB_DIR / name
        try:
            parts.append(str(int(p.stat().st_mtime)))
        except OSError:
            pass
    return "-".join(parts)
