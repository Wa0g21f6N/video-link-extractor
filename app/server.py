from __future__ import annotations

import html
import hmac
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import config, extract, httpkit
from .httpkit import AppError
from .runner import JobManager, STEP_LABELS
from .store import Store, public_job, valid_id

_zip_lock = threading.Lock()


def _status_for(code: str) -> int:
    if code in ("NOT_FOUND",):
        return 404
    if code in ("FORBIDDEN",):
        return 403
    if code in ("UNSUPPORTED_MEDIA_TYPE",):
        return 415
    if code in ("BUSY", "PROBE_EXPIRED"):
        return 409
    if code in ("NETWORK",):
        return 502
    if code in (
        "NEED_LOGIN", "VERIFY", "UNAVAILABLE", "UNSUPPORTED", "RATE", "NO_MEDIA",
        "DRM", "ENGINE", "DOWNLOAD", "PHOTOS", "AUDIO", "INVALID_MEDIA", "NO_RESULTS",
    ):
        return 422
    if code in ("ENGINE_MISSING",):
        return 503
    return 400


class State:
    def __init__(self):
        self.store = Store()
        self.manager = JobManager(self.store)
        # Random per-process token injected into index.html. Cross-site pages
        # cannot read it (same-origin policy) and cannot set the custom header
        # without a CORS preflight, which this server never approves.
        self.csrf_token = secrets.token_urlsafe(32)


def _content_disposition(kind: str, filename: str) -> str:
    fallback = re.sub(r"[^A-Za-z0-9._ -]+", "_", filename).strip() or "file"
    if not fallback:
        fallback = "file"
    return f"{kind}; filename=\"{fallback}\"; filename*=UTF-8''{urllib.parse.quote(filename, safe='')}"


def _parse_range(header: str, size: int) -> tuple[int, int] | None:
    if not header:
        return None
    m = re.match(r"^bytes=(\d*)-(\d*)$", header.strip())
    if not m:
        return None
    a, b = m.group(1), m.group(2)
    if not a and not b:
        return None
    if a:
        start = int(a)
        end = int(b) if b else size - 1
    else:
        n = int(b)
        start = max(0, size - n)
        end = size - 1
    if start >= size or end < start:
        return None
    return start, min(end, size - 1)


def _resolve_result_path(job_dir: Path, relpath: str) -> Path:
    root = job_dir.resolve()
    target = (job_dir / relpath).resolve()
    if target != root and root not in target.parents:
        raise AppError("BAD_PATH", "文件路径无效")
    return target


def _zip_folder(category: str) -> str:
    return {
        "video": "视频", "audio": "音频", "photos": "图片",
        "caption": "文案", "subtitle": "字幕", "cover": "封面",
    }.get(category, "其他")


def _build_zip(store: Store, job: dict) -> Path:
    job_dir = store.job_dir(job["id"]).resolve()
    bundle = job_dir / "_bundle.zip"
    results = job.get("results") or []
    with _zip_lock:
        try:
            if bundle.is_file() and bundle.stat().st_mtime >= float(job.get("updated_at") or 0) - 0.5:
                return bundle
        except OSError:
            pass
        if not results:
            raise AppError("NO_RESULTS", "这个任务还没有可下载的文件")
        tmp = job_dir / "_bundle.tmp.zip"
        used: set[str] = set()
        with zipfile.ZipFile(tmp, "w", allowZip64=True) as z:
            for item in results:
                src = _resolve_result_path(job_dir, item.get("relpath") or "")
                if not src.is_file():
                    continue
                arc = f"{_zip_folder(item.get('category') or '')}/{item.get('name') or src.name}"
                if arc in used:
                    stem, dot, ext = arc.rpartition(".")
                    n = 2
                    while True:
                        cand = f"{stem}-{n}{dot}{ext}" if dot else f"{arc}-{n}"
                        if cand not in used:
                            arc = cand
                            break
                        n += 1
                used.add(arc)
                compress = zipfile.ZIP_DEFLATED if (item.get("ext") or "") in ("txt", "srt", "vtt", "ass", "json") else zipfile.ZIP_STORED
                z.write(src, arc, compress_type=compress)
        os.replace(tmp, bundle)
        return bundle


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "LinkPick/1.0"
    sys_version = ""

    @property
    def state(self) -> State:
        return self.server.state  # type: ignore[attr-defined]

    def log_message(self, fmt, *args):  # noqa: A003 - silence polling noise
        return

    # -- low-level helpers -------------------------------------------------
    def _send_json(self, status: int, payload) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.close_connection:
            # A rejected request may still have an unread body (e.g. CSRF or
            # Content-Type checks run before _read_json). Never let that body
            # be parsed as the next request on a keep-alive connection.
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_error(self, status: int, code: str, message: str, hint: str = "", detail: str = "") -> None:
        err = {"code": code, "message": message, "hint": hint}
        if detail:
            err["detail"] = detail[:600]
        self._send_json(status, {"ok": False, "error": err})

    def _read_json(self) -> dict:
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            raise AppError("UNSUPPORTED_MEDIA_TYPE", "请求内容类型必须是 application/json")
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length > 8 * 1024 * 1024:
            raise AppError("TOO_LARGE", "请求内容过大")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            raise AppError("BAD_REQUEST", "请求格式无效")
        if not isinstance(data, dict):
            raise AppError("BAD_REQUEST", "请求格式无效")
        return data

    def _query(self) -> dict:
        q = urllib.parse.urlparse(self.path).query
        return {k: v[-1] for k, v in urllib.parse.parse_qs(q, keep_blank_values=True).items()}

    # -- request boundary checks -------------------------------------------
    def _host_name(self) -> str:
        host = (self.headers.get("Host") or "").strip()
        if not host:
            return ""
        try:
            parsed = urllib.parse.urlsplit("//" + host)
            name = (parsed.hostname or "").strip().lower().rstrip(".")
            _ = parsed.port
            return name
        except ValueError:
            return ""

    def _host_allowed(self) -> bool:
        """Block DNS-rebinding hosts: only localhost names and IP literals."""
        name = self._host_name()
        if not name:
            return False
        if name == "localhost" or name.endswith(".localhost"):
            return True
        try:
            ipaddress.ip_address(name)
            return True
        except ValueError:
            return False

    def _origin_allowed(self) -> bool:
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        host = (self.headers.get("Host") or "").strip()
        try:
            o = urllib.parse.urlsplit(origin)
            h = urllib.parse.urlsplit("//" + host)
            o_host = (o.hostname or "").lower().rstrip(".")
            h_host = (h.hostname or "").lower().rstrip(".")
            o_port = o.port or (443 if o.scheme == "https" else 80)
            h_port = h.port or 80
        except ValueError:
            return False
        return bool(
            o.scheme == "http" and o_host and h_host
            and o_host == h_host and o_port == h_port
        )

    def _token_ok(self) -> bool:
        supplied = (self.headers.get("X-LinkPick-Token") or "").strip()
        expected = getattr(self.state, "csrf_token", "")
        return bool(supplied and expected and hmac.compare_digest(supplied, expected))

    def _guard_request(self, parts: list[str]) -> None:
        if not self._host_allowed():
            raise AppError("FORBIDDEN", "请求来源无效", "请通过 http://127.0.0.1:17890 或本机 IP 访问拾取。")
        if (self.headers.get("Sec-Fetch-Site") or "").strip().lower() == "cross-site":
            raise AppError("FORBIDDEN", "不接受跨站请求")
        if not self._origin_allowed():
            raise AppError("FORBIDDEN", "不接受跨站请求")
        if not (parts and parts[0] == "api"):
            return
        # Plain browser requests (<video src>, <img src>, download links) cannot
        # attach custom headers; those routes are protected by Host/Origin checks
        # and (for images) signed URLs instead of the CSRF token.
        public_api = (
            (len(parts) == 2 and parts[1] in ("health", "image"))
            or (len(parts) >= 4 and parts[1] == "jobs" and parts[3] in ("files", "zip"))
        )
        if not public_api and not self._token_ok():
            raise AppError(
                "FORBIDDEN", "请求缺少有效的安全令牌",
                "请刷新页面后重试；如果仍失败，请重新启动拾取。",
            )

    def _path_parts(self) -> list[str]:
        p = urllib.parse.urlparse(self.path).path
        return [urllib.parse.unquote(x) for x in p.strip("/").split("/") if x]

    def _send_bytes(self, status: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _serve_file(self, path: Path, ctype: str, download_name: str, inline: bool = True) -> None:
        if not path.is_file():
            raise AppError("NOT_FOUND", "文件不存在或已被清理")
        size = path.stat().st_size
        rng = None
        range_header = self.headers.get("Range")
        if range_header:
            rng = _parse_range(range_header, size)
            if rng is None:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        start, end = rng if rng else (0, size - 1)
        length = end - start + 1 if size > 0 else 0
        status = 206 if rng else 200
        self.send_response(status)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        if rng:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        disp = "inline" if inline else "attachment"
        self.send_header("Content-Disposition", _content_disposition(disp, download_name))
        self.send_header("Cache-Control", "private, max-age=600")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with open(path, "rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(128 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    def _settings_payload(self) -> dict:
        s = config.load_settings()
        engines = config.get_engines()
        return {
            "proxy": s.get("proxy") or "",
            "cookies": config.cookie_info(),
            "engines": engines,
            "paths": {
                "root": str(config.ROOT),
                "data_dir": str(config.DATA_DIR),
                "jobs_dir": str(config.JOBS_DIR),
                "cookie_path": str(config.COOKIE_PATH),
            },
            "version": config.APP_VERSION,
        }

    # -- routing -----------------------------------------------------------
    def do_GET(self):  # noqa: N802
        self._dispatch("GET")

    def do_HEAD(self):  # noqa: N802
        self._dispatch("HEAD")

    def do_POST(self):  # noqa: N802
        self._dispatch("POST")

    def do_PUT(self):  # noqa: N802
        self._dispatch("PUT")

    def do_DELETE(self):  # noqa: N802
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        try:
            self._route(method)
        except AppError as exc:
            self.close_connection = True
            if exc.code == "NOT_FOUND":
                self._send_error(404, exc.code, exc.message, exc.hint, exc.detail)
            else:
                self._send_error(_status_for(exc.code), exc.code, exc.message, exc.hint, exc.detail)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except Exception as exc:
            self.close_connection = True
            tb = traceback.format_exc()
            try:
                sys.stderr.write(tb + "\n")
                sys.stderr.flush()
            except Exception:
                pass
            try:
                self._send_error(500, "INTERNAL", "服务内部错误", detail=str(exc))
            except Exception:
                pass

    def _route(self, method: str) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        parts = self._path_parts()
        head = method == "HEAD"
        self._guard_request(parts)

        # Static frontend
        if method in ("GET", "HEAD") and path in (
            "/", "/index.html", "/app.css", "/app.js", "/favicon.svg", "/manifest.webmanifest",
        ):
            self._serve_static(path)
            return
        if method in ("GET", "HEAD") and path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if not parts:
            raise AppError("NOT_FOUND", "页面不存在")

        # API: image proxy
        if len(parts) == 2 and parts[0] == "api" and parts[1] == "image" and method in ("GET", "HEAD"):
            q = self._query()
            url = q.get("url") or ""
            ref = q.get("ref") or ""
            sig = q.get("sig") or ""
            if not url:
                raise AppError("BAD_URL", "缺少图片地址")
            if not config.verify_image_signature(url, ref, sig):
                raise AppError("FORBIDDEN", "图片链接无效或已过期", "请重新解析作品后再试。")
            data, ctype = httpkit.fetch_remote_image(url, ref)
            self._send_bytes(200, data, ctype, {"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})
            return

        if parts[0] != "api":
            raise AppError("NOT_FOUND", "页面不存在")

        if len(parts) == 2 and parts[1] == "health" and method in ("GET", "HEAD"):
            engines = config.get_engines(refresh="refresh" in self._query())
            if not engines.get("ready"):
                missing = [k for k in ("yt-dlp", "ffmpeg", "ffprobe") if not engines.get(k, {}).get("available")]
                self._send_json(200, {
                    "ok": False, "ready": False, "missing": missing, "version": config.APP_VERSION,
                    "engines": engines, "message": "缺少运行引擎：" + "、".join(missing),
                })
                return
            self._send_json(200, {"ok": True, "ready": True, "version": config.APP_VERSION, "engines": engines})
            return

        if len(parts) == 2 and parts[1] == "settings":
            if method in ("GET", "HEAD"):
                self._send_json(200, self._settings_payload())
                return
            if method == "PUT":
                body = self._read_json()
                try:
                    proxy = config.validate_proxy(str(body.get("proxy") or ""))
                except ValueError as exc:
                    raise AppError("BAD_PROXY", str(exc))
                s = config.load_settings()
                s["proxy"] = proxy
                config.save_settings(s)
                payload = self._settings_payload()
                payload["ok"] = True
                self._send_json(200, payload)
                return

        if len(parts) == 2 and parts[1] == "cookies":
            if method == "POST":
                body = self._read_json()
                try:
                    config.save_cookie_text(str(body.get("content") or ""))
                except ValueError as exc:
                    raise AppError("BAD_COOKIES", str(exc))
                info = config.cookie_info()
                self._send_json(200, {"ok": True, "cookies": info})
                return
            if method == "DELETE":
                config.delete_cookies()
                self._send_json(200, {"ok": True, "cookies": config.cookie_info()})
                return

        if len(parts) == 2 and parts[1] == "parse" and method == "POST":
            self._handle_parse()
            return

        if len(parts) == 2 and parts[1] == "jobs":
            if method in ("GET", "HEAD"):
                jobs = [public_job(j) for j in self.state.store.list_jobs(limit=40)]
                self._send_json(200, {"jobs": jobs})
                return
            if method == "POST":
                self._handle_create_job()
                return

        if len(parts) >= 3 and parts[1] == "jobs":
            job_id = parts[2]
            if not valid_id(job_id):
                raise AppError("NOT_FOUND", "任务不存在")
            job = self.state.store.get_job(job_id)
            if not job:
                raise AppError("NOT_FOUND", "任务不存在或已被清理")
            if len(parts) == 3 and method in ("GET", "HEAD"):
                self._send_json(200, public_job(job))
                return
            if len(parts) == 3 and method == "DELETE":
                if self.state.manager.is_active(job_id):
                    raise AppError("BUSY", "任务仍在运行，请先取消再删除")
                self.state.store.delete_job(job_id)
                self._send_json(200, {"ok": True})
                return
            if len(parts) == 4 and parts[3] == "cancel" and method == "POST":
                self.state.manager.cancel(job_id)
                fresh = self.state.store.get_job(job_id) or job
                self._send_json(200, public_job(fresh))
                return
            if len(parts) == 4 and parts[3] == "retry" and method == "POST":
                self._handle_retry(job)
                return
            if len(parts) == 4 and parts[3] == "open-folder" and method == "POST":
                folder = self.state.store.job_dir(job_id)
                folder.mkdir(parents=True, exist_ok=True)
                try:
                    if config.IS_WINDOWS:
                        os.startfile(str(folder))  # type: ignore[attr-defined]
                    elif sys.platform == "darwin":
                        subprocess.Popen(["open", str(folder)])
                    else:
                        subprocess.Popen(["xdg-open", str(folder)])
                except Exception as exc:
                    raise AppError("OPEN_FOLDER", "无法打开文件夹", detail=str(exc))
                self._send_json(200, {"ok": True, "path": str(folder)})
                return
            if len(parts) == 4 and parts[3] == "zip" and method in ("GET", "HEAD"):
                bundle = _build_zip(self.state.store, job)
                name = f"拾取 - {extract.safe_filename(job.get('title') or '作品', 36)}.zip"
                self._serve_file(bundle, "application/zip", name, inline=False)
                return
            if len(parts) == 5 and parts[3] == "files" and method in ("GET", "HEAD"):
                try:
                    idx = int(parts[4])
                except ValueError:
                    raise AppError("NOT_FOUND", "文件不存在")
                results = job.get("results") or []
                if idx < 0 or idx >= len(results):
                    raise AppError("NOT_FOUND", "文件不存在")
                item = results[idx]
                job_dir = self.state.store.job_dir(job_id)
                target = _resolve_result_path(job_dir, item.get("relpath") or "")
                q = self._query()
                inline = q.get("inline") == "1" and q.get("download") != "1"
                self._serve_file(target, item.get("mime") or "application/octet-stream", item.get("name") or target.name, inline=inline)
                return

        raise AppError("NOT_FOUND", "接口不存在")

    # -- static files ------------------------------------------------------
    def _serve_static(self, path: str) -> None:
        name = "index.html" if path in ("/", "/index.html") else path.lstrip("/")
        if name not in ("index.html", "app.css", "app.js", "favicon.svg", "manifest.webmanifest"):
            raise AppError("NOT_FOUND", "页面不存在")
        target = config.WEB_DIR / name
        if not target.is_file():
            raise AppError("NOT_FOUND", "页面文件不存在")
        ctype = {
            ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8", ".svg": "image/svg+xml",
            ".webmanifest": "application/manifest+json",
        }.get(target.suffix.lower(), "application/octet-stream")
        data = target.read_bytes()
        if name == "index.html":
            data = data.replace(b"__STATIC_VERSION__", config.static_version().encode("ascii"))
            token = str(getattr(self.state, "csrf_token", "")).encode("ascii", "ignore")
            data = data.replace(b"__CSRF_TOKEN__", token)
        self._send_bytes(200, data, ctype, {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})

    # -- API handlers ------------------------------------------------------
    def _handle_parse(self) -> None:
        body = self._read_json()
        raw = str(body.get("input") or "").strip()
        if not raw:
            raise AppError("NO_URL", "先粘贴一条分享链接或整段分享文案", "例如：https://v.douyin.com/xxxxx/")
        urls = extract.extract_urls(raw)
        if not urls:
            raise AppError(
                "NO_URL", "没有在输入里找到链接",
                "把 App 里「复制链接 / 分享」得到的整段文字粘贴进来，确保里面有 http(s) 链接。",
            )
        engines = config.get_engines()
        if not engines.get("ready"):
            missing = [k for k in ("yt-dlp", "ffmpeg", "ffprobe") if not engines.get(k, {}).get("available")]
            raise AppError(
                "ENGINE_MISSING", "运行引擎不完整，缺少：" + "、".join(missing),
                "请使用完整发布包，或运行项目里的 安装依赖.bat 后重试。",
            )
        url = urls[0]
        probe = extract.probe_url(url, config.load_settings())
        probe["input_url"] = url
        probe["extra_urls"] = len(urls) - 1
        probe["created_at"] = time.time()
        self.state.store.save_probe(probe)
        self._send_json(200, extract.build_public_probe(probe))

    def _validate_options(self, probe: dict, body: dict) -> dict:
        raw_types = body.get("types")
        if not isinstance(raw_types, list):
            raw_types = []
        caps = probe.get("capabilities") or {}
        types = [t for t in ("video", "cover", "photos", "audio", "caption") if t in raw_types]
        has_cover = bool(
            caps.get("cover")
            or (caps.get("video") and (probe.get("_cover_candidates") or probe.get("_cover_remote")))
        )
        if "cover" in types and not has_cover:
            types.remove("cover")
        # Cover extraction is a companion option of video: selecting video
        # automatically includes the cover step whenever one is available.
        if "video" in types and has_cover and "cover" not in types:
            types.insert(types.index("video") + 1, "cover")
        if not types:
            raise AppError("BAD_OPTIONS", "至少选择一种要提取的内容")
        for t in types:
            if t == "cover":
                if not has_cover:
                    raise AppError("UNSUPPORTED_TYPE", "这个作品不支持提取「封面」", "请取消该项，或换一个作品链接。")
            elif not caps.get(t):
                raise AppError("UNSUPPORTED_TYPE", f"这个作品不支持提取「{STEP_LABELS.get(t, t)}」", "请取消该项，或换一个作品链接。")
        quality = str(body.get("quality") or "best")
        if quality != "best":
            if not re.fullmatch(r"\d{3,4}", quality):
                quality = "best"
        audio_format = str(body.get("audio_format") or "mp3").lower()
        if audio_format not in ("mp3", "m4a"):
            audio_format = "mp3"
        return {"types": types, "quality": quality, "audio_format": audio_format}

    def _handle_create_job(self) -> None:
        body = self._read_json()
        probe_id = str(body.get("probe_id") or "")
        probe = self.state.store.load_probe(probe_id)
        if not probe:
            raise AppError("PROBE_EXPIRED", "解析结果已过期", "请重新解析这个链接，然后再点击开始提取。")
        options = self._validate_options(probe, body)
        public = extract.build_public_probe(probe)
        public["probe_id"] = probe["probe_id"]
        job = self.state.store.create_job(public, options)
        self.state.manager.start(job["id"])
        self._send_json(200, public_job(job))

    def _handle_retry(self, old_job: dict) -> None:
        if self.state.manager.is_active(old_job["id"]):
            raise AppError("BUSY", "任务仍在运行，无需重试")
        settings = config.load_settings()
        probe = self.state.store.load_probe(old_job.get("probe_id") or "")
        if not probe or (old_job.get("source") or "") in ("douyin-ssr", "xhs-ssr", "doubao-ssr", "bugpk", "page-meta"):
            probe = extract.probe_url(old_job.get("url") or old_job.get("resolved_url") or "", settings)
            probe["input_url"] = old_job.get("url") or ""
            probe["extra_urls"] = 0
            probe["created_at"] = time.time()
            self.state.store.save_probe(probe)
        options = self._validate_options(probe, old_job.get("options") or {})
        public = extract.build_public_probe(probe)
        public["probe_id"] = probe["probe_id"]
        job = self.state.store.create_job(public, options)
        self.state.manager.start(job["id"])
        self._send_json(200, public_job(job))


def _local_ip() -> str:
    return "127.0.0.1"


class _LinkPickServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR allows two processes to bind the same port. That
    # makes requests (settings, cookies, jobs) randomly hit different data
    # folders, so refuse a second instance instead and open the existing app.
    allow_reuse_address = os.name != "nt"
    daemon_threads = True


def create_server(host: str = "127.0.0.1", port: int = 17890) -> ThreadingHTTPServer:
    config.ensure_dirs()
    httpd = _LinkPickServer((host, port), Handler)
    httpd.daemon_threads = True
    httpd.state = State()  # type: ignore[attr-defined]
    return httpd


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="拾取 LinkPick — 本地社媒内容提取台")
    parser.add_argument("--host", default=os.environ.get("LINKPICK_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("LINKPICK_PORT", "17890")))
    parser.add_argument("--no-open", action="store_true", help="do not open the browser automatically")
    parser.add_argument("--data", default="", help="override data directory")
    args = parser.parse_args(argv)

    if os.name == "nt":
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if args.data:
        config.DATA_DIR = Path(args.data).resolve()
        config.JOBS_DIR = config.DATA_DIR / "jobs"
        config.CACHE_DIR = config.DATA_DIR / "cache"
        config.PROBE_DIR = config.CACHE_DIR / "probes"
        config.IMAGE_CACHE_DIR = config.CACHE_DIR / "images"
        config.TMP_DIR = config.DATA_DIR / "tmp"
        config.SETTINGS_PATH = config.DATA_DIR / "settings.json"
        config.COOKIE_PATH = config.DATA_DIR / "cookies.txt"
        config.refresh_child_env()
    config.ensure_dirs()

    url = f"http://{_local_ip()}:{args.port}"
    engines = config.get_engines()
    print("")
    print("  拾取 LinkPick  ·  一个链接，取回视频、图片、文案与音频")
    print("  ------------------------------------------------------------")
    print(f"  打开地址   {url}")
    print(f"  数据目录   {config.DATA_DIR}")
    print(f"  yt-dlp     {engines.get('yt-dlp', {}).get('version') or '未找到'}")
    print(f"  ffmpeg     {engines.get('ffmpeg', {}).get('version') or '未找到'}")
    print(f"  gallery-dl {engines.get('gallery-dl', {}).get('version') or '未找到'}")
    if not engines.get("ready"):
        print("  [!] 运行引擎不完整，页面会显示缺少的组件。")
    print("  关闭这个窗口即可停止软件。")
    print("")
    sys.stdout.flush()

    try:
        httpd = create_server(args.host, args.port)
    except OSError as exc:
        if getattr(exc, "errno", None) in (98, 10048) or "address already in use" in str(exc).lower() or "每个套接字地址" in str(exc):
            print(f"端口 {args.port} 已被占用。如果是拾取已经在运行，直接打开 {url} 即可。")
            if not args.no_open:
                try:
                    webbrowser.open(url)
                except Exception:
                    pass
            return 0
        raise
    if not args.no_open:
        threading.Timer(0.8, lambda: _safe_open(url)).start()
    try:
        httpd.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\n正在关闭拾取…")
    finally:
        httpd.server_close()
    return 0


def _safe_open(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:
        pass
