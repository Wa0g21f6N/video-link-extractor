from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import socket
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urljoin, urlparse

import requests

from . import config

UA_DESKTOP = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
UA_MOBILE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)
UA_WECHAT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
    "Mobile/15E148 MicroMessenger/8.0.50"
)


class AppError(Exception):
    """An error that can be shown to the user with a recovery hint."""

    def __init__(self, code: str, message: str, hint: str = "", detail: str = ""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
        self.detail = (detail or "")[:800]

    def to_dict(self) -> dict:
        out = {"code": self.code, "message": self.message, "hint": self.hint}
        if self.detail:
            out["detail"] = self.detail
        return out


class JobCancelled(Exception):
    pass


_local = threading.local()


def _session() -> requests.Session:
    s = getattr(_local, "session", None)
    if s is None:
        s = requests.Session()
        _local.session = s
    # Cookies are supplied per request from cookies.txt (with domain matching),
    # so never retain Set-Cookie state from an earlier site in this thread.
    s.cookies.clear()
    return s


def _headers(url: str, ua: str, extra: dict | None, cookies_path: str | None, accept: str | None) -> dict:
    h = {
        "User-Agent": ua,
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
    }
    if accept:
        h["Accept"] = accept
    if extra:
        h.update(extra)
    cookie = config.cookie_header_for(url, cookies_path)
    if cookie:
        existing = h.get("Cookie", "")
        h["Cookie"] = f"{existing}; {cookie}" if existing else cookie
    return h


def _decode(resp: requests.Response) -> str:
    ctype = (resp.headers.get("Content-Type") or "").lower()
    raw = resp.content
    candidates = []
    if "charset=" in ctype:
        candidates.append(resp.encoding or "")
    candidates.extend(["utf-8", resp.apparent_encoding or "", "gb18030"])
    for enc in candidates:
        if not enc:
            continue
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def fetch_html(
    url: str,
    *,
    ua: str = UA_DESKTOP,
    headers: dict | None = None,
    cookies_path: str | None = None,
    proxy: str = "",
    timeout: float = 25,
    allow_redirects: bool = True,
) -> dict:
    """Fetch a page. Returns text, bytes, final url, status and headers."""
    h = _headers(
        url, ua, headers, cookies_path or config.cookies_path(),
        "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    )
    try:
        r = _session().get(
            url, headers=h, timeout=(min(10, timeout), timeout), allow_redirects=allow_redirects,
            proxies=config.proxy_for_requests(proxy), stream=False,
        )
    except requests.RequestException as exc:
        raise AppError(
            "NETWORK",
            "无法连接目标平台，可能是网络受限或需要代理",
            hint="检查网络后重试；如果访问 YouTube / X / Instagram 受限，请在右上角「设置」里填写可用的代理。",
            detail=str(exc),
        ) from exc
    try:
        text = _decode(r)
    except Exception:
        text = (r.content or b"").decode("utf-8", "replace")
    return {
        "text": text,
        "content": r.content,
        "url": str(r.url),
        "status": r.status_code,
        "headers": dict(r.headers),
    }


def fetch_json(
    url: str,
    *,
    ua: str = UA_MOBILE,
    headers: dict | None = None,
    cookies_path: str | None = None,
    proxy: str = "",
    timeout: float = 30,
) -> tuple[object | None, str, int]:
    h = _headers(url, ua, headers, cookies_path or config.cookies_path(), "application/json,text/plain,*/*")
    try:
        r = _session().get(
            url, headers=h, timeout=(min(10, timeout), timeout),
            proxies=config.proxy_for_requests(proxy), stream=False,
        )
    except requests.RequestException as exc:
        raise AppError(
            "NETWORK",
            "解析服务连接失败",
            hint="检查网络后重试，或在设置中配置代理。",
            detail=str(exc),
        ) from exc
    text = _decode(r)
    try:
        return json.loads(text), text, r.status_code
    except Exception:
        return None, text, r.status_code


def download_file(
    url: str,
    dest: str | Path,
    *,
    headers: dict | None = None,
    ua: str = UA_DESKTOP,
    cookies_path: str | None = None,
    proxy: str = "",
    on_progress=None,
    cancel_event: threading.Event | None = None,
    timeout: tuple[float, float] = (20, 180),
    max_bytes: int | None = None,
) -> dict:
    """Stream a URL to disk. Returns content_type, size and final_url."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    h = _headers(
        url, ua, headers, cookies_path or config.cookies_path(),
        "*/*",
    )
    downloaded = 0
    total = None
    try:
        with _session().get(
            url, headers=h, stream=True, allow_redirects=True,
            timeout=timeout, proxies=config.proxy_for_requests(proxy),
        ) as r:
            if r.status_code >= 400:
                raise AppError(
                    "DOWNLOAD",
                    f"下载失败（HTTP {r.status_code}）",
                    hint="直链可能已过期。重新复制分享链接再解析一次。",
                )
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            clen = r.headers.get("Content-Length")
            try:
                total = int(clen) if clen else None
            except ValueError:
                total = None
            if max_bytes and total and total > max_bytes:
                raise AppError("TOO_LARGE", "文件超过大小限制", detail=f"{total} bytes")
            with open(part, "wb") as fh:
                for chunk in r.iter_content(64 * 1024):
                    if cancel_event is not None and cancel_event.is_set():
                        raise JobCancelled()
                    if not chunk:
                        continue
                    fh.write(chunk)
                    downloaded += len(chunk)
                    if max_bytes and downloaded > max_bytes:
                        raise AppError("TOO_LARGE", "文件超过大小限制")
                    if on_progress:
                        on_progress(downloaded, total)
            final_url = str(r.url)
        os.replace(part, dest)
    except JobCancelled:
        _unlink_quiet(part)
        raise
    except AppError:
        _unlink_quiet(part)
        raise
    except requests.RequestException as exc:
        _unlink_quiet(part)
        raise AppError(
            "NETWORK",
            "媒体下载中断或网络连接失败",
            hint="检查网络或代理后重试。",
            detail=str(exc),
        ) from exc
    except OSError as exc:
        _unlink_quiet(part)
        raise AppError("DISK", "写入本地文件失败，请检查磁盘空间", detail=str(exc)) from exc
    return {"content_type": ctype, "size": downloaded, "url": final_url}


def _unlink_quiet(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def _detect_image_magic(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"BM"):
        return "image/bmp"
    if len(data) > 12 and data[4:12] in (b"ftypavif", b"ftypavis"):
        return "image/avif"
    if len(data) > 12 and data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1"):
        return "image/heic"
    return ""


# ---------------------------------------------------------------------------
# Image proxy URL signing (the network-side checks live in fetch_remote_image)
# ---------------------------------------------------------------------------

def image_proxy_url(url: str, referer: str = "") -> str:
    """Build a local /api/image URL signed with the install's HMAC key."""
    if not url:
        return ""
    out = "/api/image?url=" + quote(url, safe="")
    if referer:
        out += "&ref=" + quote(referer, safe="")
    out += "&sig=" + quote(config.sign_image_url(url, referer), safe="")
    return out


def resign_image_proxy_url(local_url: str) -> str:
    """Re-sign an older stored /api/image URL (used for pre-upgrade jobs)."""
    if not isinstance(local_url, str) or not local_url.startswith("/api/image?"):
        return local_url or ""
    parsed = urlparse(local_url)
    qs = parse_qs(parsed.query)
    url = (qs.get("url") or [""])[-1]
    ref = (qs.get("ref") or [""])[-1]
    if not url:
        return local_url
    return image_proxy_url(url, ref)


def _is_public_ip(ip) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def validate_remote_target(url: str) -> None:
    """Reject non-http(s) URLs and hosts resolving to loopback/private ranges.

    Every resolved address must be public, so a hostname mixing a public and a
    private A/AAAA record is rejected as well.
    """
    try:
        u = urlparse(url)
        scheme = (u.scheme or "").lower()
        host = (u.hostname or "").strip().lower().rstrip(".")
        if scheme not in ("http", "https") or not host:
            raise AppError("BAD_URL", "图片地址无效")
        if u.username or u.password:
            raise AppError("BAD_URL", "图片地址无效")
        try:
            port = u.port or (443 if scheme == "https" else 80)
        except ValueError:
            raise AppError("BAD_URL", "图片地址无效")
    except AppError:
        raise
    except ValueError:
        raise AppError("BAD_URL", "图片地址无效")
    if host == "localhost" or host.endswith(".localhost"):
        raise AppError("BAD_URL", "图片地址指向本机或内网，已拒绝")
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
        if not _is_public_ip(ip):
            raise AppError("BAD_URL", "图片地址指向本机或内网，已拒绝")
        return
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise AppError("BAD_URL", "图片地址无法解析", detail=str(exc)) from exc
    if not infos:
        raise AppError("BAD_URL", "图片地址无法解析")
    for info in infos:
        addr = str(info[4][0]).split("%")[0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            raise AppError("BAD_URL", "图片地址解析结果无效")
        if not _is_public_ip(ip):
            raise AppError("BAD_URL", "图片地址指向本机或内网，已拒绝")


def _request_remote_image(url: str, headers: dict, max_redirects: int = 5):
    """Stream a remote image, validating every redirect hop before following."""
    current = url
    proxy = config.proxy_for_requests(config.load_settings().get("proxy", ""))
    for _ in range(max_redirects + 1):
        validate_remote_target(current)
        try:
            r = _session().get(
                current, headers=headers, timeout=(10, 25), stream=True,
                allow_redirects=False, proxies=proxy,
            )
        except requests.RequestException as exc:
            raise AppError("IMAGE", "封面加载失败", detail=str(exc)) from exc
        if r.status_code in (301, 302, 303, 307, 308):
            loc = r.headers.get("Location")
            r.close()
            if not loc:
                raise AppError("IMAGE", "封面加载失败（重定向地址无效）")
            current = urljoin(current, loc)
            continue
        if r.status_code >= 400:
            code = r.status_code
            r.close()
            raise AppError("IMAGE", f"封面加载失败（HTTP {code}）")
        return r
    raise AppError("IMAGE", "封面加载失败（重定向次数过多）")


def fetch_remote_image(url: str, referer: str = "") -> tuple[bytes, str]:
    """Download a remote preview image with a local disk cache.

    Only public http(s) targets are allowed. Redirects are followed manually
    so a public URL cannot bounce the server into the local network.
    """
    validate_remote_target(url)
    config.ensure_dirs()
    key = hashlib.sha1((url + "|" + referer).encode("utf-8")).hexdigest()
    data_path = config.IMAGE_CACHE_DIR / f"{key}.bin"
    meta_path = config.IMAGE_CACHE_DIR / f"{key}.json"
    if data_path.is_file() and meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            return data_path.read_bytes(), meta.get("content_type", "image/jpeg")
        except Exception:
            pass
    headers = {
        "User-Agent": UA_DESKTOP,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
    }
    if referer:
        headers["Referer"] = referer
    r = _request_remote_image(url, headers)
    try:
        with r:
            if r.status_code >= 400:
                raise AppError("IMAGE", f"封面加载失败（HTTP {r.status_code}）")
            chunks = []
            total = 0
            for chunk in r.iter_content(64 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > 18 * 1024 * 1024:
                    raise AppError("IMAGE", "封面文件过大")
                chunks.append(chunk)
            data = b"".join(chunks)
    except requests.RequestException as exc:
        raise AppError("IMAGE", "封面加载失败", detail=str(exc)) from exc
    if not data:
        raise AppError("IMAGE", "封面内容为空")
    ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    magic = _detect_image_magic(data)
    if magic:
        ctype = magic
    elif not ctype.startswith("image/"):
        raise AppError("IMAGE", "远程资源不是图片")
    try:
        data_path.write_bytes(data)
        meta_path.write_text(json.dumps({"content_type": ctype, "at": time.time()}), encoding="utf-8")
    except OSError:
        pass
    return data, ctype


def scrub_text(text: str, limit: int = 4000) -> str:
    """Remove query strings from URLs before keeping error details in logs."""
    import re

    def repl(m: re.Match) -> str:
        base = m.group(1)
        return base + ("?…" if "?" in m.group(0) else "")

    cleaned = re.sub(r"(https?://[^\s\"'<>?]+)(\?[^\s\"'<>]*)?", repl, text or "")
    return cleaned[-limit:]
