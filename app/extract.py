from __future__ import annotations

import html as html_lib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

import requests

from . import config
from .httpkit import (
    AppError,
    UA_DESKTOP,
    UA_MOBILE,
    UA_WECHAT,
    _detect_image_magic,
    fetch_html,
    fetch_json,
)
from .platforms import decorators, detect_platform, platform_info, referer_for

IMAGE_EXTS = {"jpg", "jpeg", "png", "webp", "gif", "bmp", "avif", "heic", "heif"}
VIDEO_EXTS = {"mp4", "mkv", "webm", "mov", "m4v", "flv", "ts"}
AUDIO_EXTS = {"mp3", "m4a", "opus", "aac", "flac", "wav", "ogg"}
SUB_EXTS = {"srt", "vtt", "ass", "ssa"}
PHOTO_GDL_PLATFORMS = {"instagram", "x", "weibo", "tiktok"}


class StepSkipped(Exception):
    """Raised when a requested asset type does not exist for this work."""


# ---------------------------------------------------------------------------
# URL / text helpers
# ---------------------------------------------------------------------------

_URL_RE = re.compile(r"https?://[^\s<>\"'\u3000，。；、！？）】》」』]+", re.I)
_BARE_SHORT_RE = re.compile(
    r"(?<![\w.])((?:v\.douyin\.com|b23\.tv|xhslink\.(?:com|cn)|vm\.tiktok\.com|vt\.tiktok\.com)/[A-Za-z0-9_\-/?=&%.]+)",
    re.I,
)
_TRAIL_PUNCT = ".,;:!?)]}'\"，。；：！？）】》」』"


def extract_urls(text: str) -> list[str]:
    """Find URLs in arbitrary share text; keeps the first occurrence order."""
    text = text or ""
    found: list[str] = []
    for m in _URL_RE.finditer(text):
        u = m.group(0)
        while u and u[-1] in _TRAIL_PUNCT:
            # Keep a closing ')' if it has a matching '(' inside the URL.
            if u[-1] == ")" and u.count("(") >= u.count(")"):
                break
            u = u[:-1]
        if u.startswith("http://") or u.startswith("https://"):
            found.append(u)
    if not found:
        for m in _BARE_SHORT_RE.finditer(text):
            u = m.group(1).rstrip(_TRAIL_PUNCT)
            found.append("https://" + u)
    out: list[str] = []
    seen: set[str] = set()
    for u in found:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def clean_text(value) -> str:
    if value is None:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", str(value), flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html_lib.unescape(text).replace("\r\n", "\n").replace("\r", "\n")
    return text.strip()


def one_line(value: str, limit: int = 0) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if limit and len(text) > limit:
        return text[: max(1, limit - 1)].rstrip() + "…"
    return text


def safe_filename(name: str, maxlen: int = 70, fallback: str = "作品") -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", str(name or ""))
    text = re.sub(r"\s+", " ", text).strip(" .")
    if len(text) > maxlen:
        text = text[:maxlen].rstrip(" .")
    return text or fallback


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    n = 2
    while True:
        cand = path.with_name(f"{path.stem}-{n}{path.suffix}")
        if not cand.exists():
            return cand
        n += 1


def title_from_text(text: str, fallback: str = "未命名作品") -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t:
        return fallback
    before_hash = re.split(r"\s*#", t)[0].strip()
    if len(before_hash) >= 6:
        t = before_hash
    if len(t) > 64:
        t = t[:62].rstrip() + "…"
    return t or fallback


def parse_count(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return max(0, int(value))
    s = str(value).strip().replace(",", "").replace(" ", "")
    if not s:
        return None
    multiplier = 1.0
    if s.endswith(("万", "w", "W")):
        multiplier = 10000.0
        s = s[:-1]
    elif s.endswith(("亿",)):
        multiplier = 100000000.0
        s = s[:-1]
    elif s.lower().endswith("k"):
        multiplier = 1000.0
        s = s[:-1]
    elif s.lower().endswith("m"):
        multiplier = 1000000.0
        s = s[:-1]
    try:
        return max(0, int(float(s) * multiplier))
    except ValueError:
        return None


def _clean_stats(raw: dict) -> dict:
    out = {}
    for key in ("views", "likes", "comments", "shares", "collects"):
        v = parse_count(raw.get(key))
        if v is not None and v > 0:
            out[key] = v
    return out


def _res_label(height: int) -> str:
    if height >= 4320:
        return "8K"
    if height >= 2160:
        return "4K"
    if height >= 1440:
        return "2K"
    if height >= 1080:
        return "1080P"
    if height >= 720:
        return "720P"
    if height >= 540:
        return "540P"
    if height >= 480:
        return "480P"
    if height >= 360:
        return "360P"
    return f"{height}P"


def _qualities(max_height: int) -> list[dict]:
    if not max_height:
        return [{"value": "best", "label": "最佳画质"}]
    out = [{"value": "best", "label": f"最佳画质 · {_res_label(max_height)}"}]
    for h in (2160, 1440, 1080, 720, 480, 360):
        if h <= max_height:
            out.append({"value": str(h), "label": _res_label(h)})
    if len(out) == 1 and max_height:
        out.append({"value": str(max_height), "label": _res_label(max_height)})
    return out


def _quality_height(options: dict) -> int | None:
    v = str(options.get("quality") or "best")
    if v == "best":
        return None
    try:
        return max(144, int(v))
    except ValueError:
        return None


def _video_format_selector(max_height: int | None) -> str:
    """Build a yt-dlp format selector that prefers H.264/AAC MP4.

    Sites such as Bilibili often publish AV1 or HEVC as the "best" stream.
    Those streams are valid media but many Windows players cannot open them.
    Prefer AVC video + AAC audio in MP4 whenever the site offers it; only fall
    back to other codecs when no AVC stream exists for the requested ceiling.
    """
    if max_height:
        cap = f"[height<={int(max_height)}]"
        return "/".join([
            f"bv*{cap}[ext=mp4][vcodec^=avc1]+ba[ext=m4a]",
            f"bv*{cap}[vcodec^=avc1]+ba",
            f"b{cap}[vcodec^=avc1]",
            f"bv*{cap}[ext=mp4]+ba[ext=m4a]",
            f"bv*{cap}+ba",
            f"b{cap}",
        ])
    return "/".join([
        "bv*[ext=mp4][vcodec^=avc1]+ba[ext=m4a]",
        "bv*[vcodec^=avc1]+ba",
        "b[vcodec^=avc1]",
        "bv*[ext=mp4]+ba[ext=m4a]",
        "bv*+ba",
        "b",
    ])


def _image_proxy_url(url: str, referer: str = "") -> str:
    if not url:
        return ""
    out = "/api/image?url=" + quote(url, safe="")
    if referer:
        out += "&ref=" + quote(referer, safe="")
    return out


def _image_magic(head: bytes) -> str:
    return _detect_image_magic(head)


def _image_ext_from_ctype(ctype: str) -> str:
    ctype = (ctype or "").lower()
    return {
        "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png",
        "image/webp": ".webp", "image/gif": ".gif", "image/bmp": ".bmp",
        "image/avif": ".avif", "image/heic": ".heic", "image/heif": ".heif",
    }.get(ctype, "")


def _image_ext_from_url(url: str) -> str:
    path = (urlparse(url).path or "").lower()
    m = re.search(r"\.(jpe?g|png|webp|gif|bmp|avif|heic|heif)(?:$|[/~!@])", path)
    if m:
        return "." + m.group(1).replace("jpeg", "jpg")
    return ""


def _video_ext_from_ctype(ctype: str) -> str:
    ctype = (ctype or "").lower()
    return {
        "video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov",
        "video/x-matroska": ".mkv", "video/x-flv": ".flv",
    }.get(ctype, "")


def _ext_lower(path: str | Path) -> str:
    return Path(path).suffix.lower().lstrip(".")


# ---------------------------------------------------------------------------
# Engine command building & error classification
# ---------------------------------------------------------------------------

def _run_simple(cmd: list[str], timeout: int = 75) -> tuple[int, str, str]:
    try:
        r = subprocess.run(
            cmd, capture_output=True, timeout=timeout, env=config.CHILD_ENV,
            creationflags=config.CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s"
    except OSError as exc:
        return 127, "", str(exc)
    return (
        r.returncode,
        (r.stdout or b"").decode("utf-8", "replace"),
        (r.stderr or b"").decode("utf-8", "replace"),
    )


def _ytdlp_base(settings: dict) -> list[str]:
    yt = config.ytdlp_path()
    if not yt:
        raise AppError(
            "ENGINE", "缺少 yt-dlp 引擎",
            hint="请使用完整发布包，或运行项目里的 安装依赖.bat。",
        )
    cmd = [
        str(yt), "--ignore-config", "--no-warnings", "--no-colors",
        "--socket-timeout", "25", "--retries", "3", "--fragment-retries", "3",
    ]
    cp = config.cookies_path()
    if cp:
        cmd += ["--cookies", cp]
    proxy = (settings or {}).get("proxy") or ""
    if proxy:
        cmd += ["--proxy", proxy]
    return cmd


YOUTUBE_FALLBACK_CLIENTS = ("android_vr", "ios", "web_creator")
_YOUTUBE_HOST_RE = re.compile(
    r"^https?://([^/]+\.)?(youtube\.com|youtube-nocookie\.com|youtu\.be)(:\d+)?([/?#]|$)",
    re.I,
)


def _is_youtube_url(url: str) -> bool:
    return bool(_YOUTUBE_HOST_RE.match((url or "").strip()))


def _looks_like_bot_check(text: str) -> bool:
    low = (text or "").lower()
    return any(k in low for k in (
        "sign in to confirm", "not a bot", "confirm you're not a bot",
        "confirm you’re not a bot", "verify you are human", "captcha",
    ))


def _parse_ytdlp_json(text: str) -> dict | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            data = json.loads(line)
            if isinstance(data, dict):
                return data
        except Exception:
            continue
    return None


def _ytdlp_info_has_media(info: dict) -> bool:
    """True when a YouTube fallback response contains real audio/video, not storyboards."""
    if not isinstance(info, dict):
        return False
    entries = [e for e in info.get("entries") or [] if isinstance(e, dict)] if isinstance(info.get("entries"), list) else []
    eff = entries[0] if entries else info
    formats = eff.get("formats") or info.get("formats") or []
    if not isinstance(formats, list):
        return False
    for f in formats:
        if not isinstance(f, dict):
            continue
        vcodec = f.get("vcodec")
        acodec = f.get("acodec")
        v_ext = str(f.get("video_ext") or "").lower()
        a_ext = str(f.get("audio_ext") or "").lower()
        if vcodec not in (None, "none") or acodec not in (None, "none"):
            return True
        if v_ext not in ("", "none") or a_ext not in ("", "none"):
            return True
        if not any(k in f for k in ("vcodec", "acodec", "video_ext", "audio_ext")):
            if str(f.get("ext") or "").lower() in VIDEO_EXTS or str(f.get("ext") or "").lower() in AUDIO_EXTS:
                return True
    return False


def _ytdlp_probe_extra(probe: dict) -> list[str]:
    """Reuse the YouTube client that succeeded during probing for later downloads."""
    if probe.get("platform") != "youtube":
        return []
    client = str(probe.get("_ytdlp_client") or "")
    if re.fullmatch(r"[a-z0-9_]+", client):
        return ["--extractor-args", f"youtube:player_client={client}"]
    return []


def _gallery_base(settings: dict) -> list[str]:
    if not config.gallery_version():
        raise AppError(
            "ENGINE", "缺少 gallery-dl 图片引擎",
            hint="请使用完整发布包，或运行项目里的 安装依赖.bat。",
        )
    cmd = [
        sys.executable, "-m", "gallery_dl", "--config-ignore",
        "--no-mtime", "--no-part", "-R", "2", "--http-timeout", "25",
    ]
    cp = config.cookies_path()
    if cp:
        cmd += ["-C", cp]
    proxy = (settings or {}).get("proxy") or ""
    if proxy:
        cmd += ["--proxy", proxy]
    return cmd


def classify_engine_error(text: str, platform: str | None = None, engine: str = "yt-dlp") -> AppError:
    t = (text or "").lower()
    detail = re.sub(r"\s+", " ", text or "").strip()[-600:]

    def has(*keys: str) -> bool:
        return any(k in t for k in keys)

    if has("widevine", "playready", "drm"):
        return AppError("DRM", "该内容受 DRM 版权保护，无法提取", "请选择公开、未加密的作品。", detail)
    if has("sign in to confirm", "not a bot", "captcha", "verify you are human", "人机验证", "confirm you’re not a bot"):
        if platform == "youtube":
            return AppError(
                "VERIFY", "YouTube 要求登录确认，当前网络出口被判定需要额外验证",
                "视频本身通常仍然公开，但 YouTube 限制了当前网络出口的免登录访问。软件已自动尝试多个播放客户端；仍失败时，请在设置里导入已登录 YouTube 的 cookies.txt（含 youtube.com），或切换可用的代理节点 / 网络后重试。",
                detail,
            )
        return AppError(
            "VERIFY", "平台要求人机验证，当前网络被判定为需要额外验证",
            "在设置里配置可用的代理后重试；如果仍失败，导入浏览器导出的 cookies.txt。", detail,
        )
    if has(
        "fresh cookies", "login required", "login_required", "please log in", "please login",
        "sign in to view", "not logged in", "checkpoint", "challenge_required", "unauthorized",
        "authentication", "requires authentication", "account is protected", "tweets are protected",
        "需要登录", "登录后查看", "请先登录",
    ):
        return AppError(
            "NEED_LOGIN", "该内容需要登录态或新的分享链接",
            "在设置里导入含对应平台域名的 cookies.txt，或重新从 App 复制最新分享链接后再试。", detail,
        )
    if has("http error 429", "too many requests", "rate limit", "rate-limit", "请求过于频繁"):
        return AppError("RATE", "请求过于频繁，被平台暂时限流", "等待几分钟再试，或在设置里配置代理。", detail)
    if has("unsupported url", "no suitable extractor", "unsupported site"):
        return AppError(
            "UNSUPPORTED", "暂时无法识别这个链接",
            "确认复制的是单个作品链接，而不是主页或搜索页；也可以尝试其他公开可访问的链接。", detail,
        )
    if has(
        "video unavailable", "this video is unavailable", "has been removed", "private video",
        "not available in your country", "does not exist", "404 not found", "page not found",
        "稿件不可见", "视频去哪了", "啥都木有", "内容不存在", "作品已删除", "已被删除",
        "item not found", "no such", "status code 404",
    ):
        return AppError(
            "UNAVAILABLE", "作品不可见、已删除或受地区限制",
            "确认作品仍公开可见；地区限制内容需要配置对应地区的代理。", detail,
        )
    if has(
        "unable to download webpage", "failed to resolve", "timed out", "timeout",
        "connection refused", "max retries exceeded", "name or service not known",
        "name resolution", "network is unreachable", "proxyerror", "getaddrinfo failed",
        "connectionerror", "connection reset", "eof occurred", "ssl", "remote end closed",
    ):
        return AppError(
            "NETWORK", "无法连接目标平台，可能是当前网络无法访问",
            "在设置里填写可用代理（例如 http://127.0.0.1:7890），或检查网络后重试。", detail,
        )
    if has("no video formats found", "there is no video", "no video could be found", "no results", "no media found"):
        return AppError(
            "NO_MEDIA", "这个链接里没有找到可下载的媒体",
            "它可能是纯文字作品，或需要登录后才能查看。", detail,
        )
    return AppError(
        "ENGINE", "解析引擎未能读取这个链接",
        "链接可能已失效，或平台刚刚改版。重新复制分享链接再试，必要时在设置里配置代理或 cookies。", detail,
    )


def _probe_ytdlp_raw(url: str, settings: dict) -> tuple[dict | None, str, int]:
    def run(extra: list[str] | None = None, timeout: int = 30):
        cmd = _ytdlp_base(settings) + (extra or []) + [
            "-J", "--no-playlist", "--playlist-items", "1",
            "--socket-timeout", "10", "--retries", "1", "--extractor-retries", "1", url,
        ]
        return _run_simple(cmd, timeout=timeout)

    rc, out, err = run()
    if rc == 0 and out.strip():
        data = _parse_ytdlp_json(out)
        if isinstance(data, dict):
            return data, err, rc

    primary_err = err or out
    # YouTube increasingly rejects anonymous requests on some videos/exit IPs with
    # "Sign in to confirm you're not a bot". The default player clients can fail
    # while another public client still returns real formats, so retry those
    # before surfacing the verification error. Storyboard-only responses are not
    # accepted as a successful probe.
    if _is_youtube_url(url) and _looks_like_bot_check(primary_err):
        for client in YOUTUBE_FALLBACK_CLIENTS:
            rc2, out2, err2 = run(
                ["--ignore-no-formats-error", "--extractor-args", f"youtube:player_client={client}"],
                timeout=22,
            )
            data = _parse_ytdlp_json(out2)
            if isinstance(data, dict) and _ytdlp_info_has_media(data):
                data["_ytdlp_client"] = client
                return data, err2, rc2
    return None, primary_err, rc


def _gallery_dump_raw(url: str, settings: dict, timeout: int = 75) -> tuple[list[dict], str, int]:
    try:
        cmd = _gallery_base(settings) + ["-R", "1", "--http-timeout", "10", "-j", url]
    except AppError as exc:
        return [], exc.message, 127
    rc, out, err = _run_simple(cmd, timeout=min(timeout, 30))
    items: list[dict] = []

    def collect(obj) -> None:
        if isinstance(obj, dict):
            # gallery-dl emits per-file metadata as {category, filename, extension, ...}.
            # Some extractors (notably Twitter/X) fill in the direct URL only when
            # downloading, so do not require a "url" field here.
            if isinstance(obj.get("extension"), str) and obj.get("extension") and (
                obj.get("category") or obj.get("filename")
            ) and ("filename" in obj or "url" in obj):
                items.append(obj)
                return
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    collect(v)
        elif isinstance(obj, list):
            for v in obj:
                if isinstance(v, (dict, list)):
                    collect(v)

    text = (out or "").strip()
    if text:
        try:
            collect(json.loads(text))
        except Exception:
            for line in text.splitlines():
                line = line.strip()
                if not line.startswith(("{", "[")):
                    continue
                try:
                    collect(json.loads(line))
                except Exception:
                    continue
    err_text = err.strip() or (out[-2000:].strip() if rc != 0 else "")
    return items, err_text, rc


# ---------------------------------------------------------------------------
# JS/JSON extraction helpers for SSR pages
# ---------------------------------------------------------------------------

def _json_after(html: str, marker: str, replace_undefined: bool = False):
    idx = html.find(marker)
    if idx < 0:
        return None
    start = html.find("{", idx + len(marker))
    if start < 0:
        return None
    raw = html[start:]
    if replace_undefined:
        raw = re.sub(r"(?<=[:\[,])undefined(?=[,\}\]])", "null", raw)
        raw = re.sub(r"(?<=[:\[,])NaN(?=[,\}\]])", "null", raw)
    try:
        obj, _ = json.JSONDecoder().raw_decode(raw)
        return obj
    except Exception:
        return None


def _find_router_item(obj) -> dict | None:
    if isinstance(obj, dict):
        items = obj.get("item_list")
        if isinstance(items, list) and items and isinstance(items[0], dict):
            first = items[0]
            if any(k in first for k in ("aweme_id", "desc", "video", "images", "author")):
                return first
        for v in obj.values():
            found = _find_router_item(v)
            if found:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_router_item(v)
            if found:
                return found
    return None


def _find_xhs_note(state) -> dict | None:
    if not isinstance(state, dict):
        return None
    try:
        detail_map = (state.get("note") or {}).get("noteDetailMap") or {}
        if isinstance(detail_map, dict):
            for v in detail_map.values():
                if isinstance(v, dict) and isinstance(v.get("note"), dict):
                    n = v["note"]
                    if any(k in n for k in ("imageList", "desc", "title", "video")):
                        return n
    except Exception:
        pass
    best: dict | None = None
    best_score = -1

    def walk(o, depth: int = 0) -> None:
        nonlocal best, best_score
        if depth > 14:
            return
        if isinstance(o, dict):
            score = 0
            if isinstance(o.get("imageList"), list):
                score += 2
            if isinstance(o.get("interactInfo"), dict):
                score += 4
            if "noteId" in o:
                score += 3
            if o.get("type") in ("normal", "video"):
                score += 2
            if isinstance(o.get("desc"), str) or isinstance(o.get("title"), str):
                score += 1
            if isinstance(o.get("user"), dict) and score >= 4:
                score += 1
            if score >= 7 and score > best_score:
                best, best_score = o, score
            for v in o.values():
                walk(v, depth + 1)
        elif isinstance(o, list):
            for v in o[:60]:
                walk(v, depth + 1)

    walk(state)
    return best


def _first_url_from_obj(obj, require_mp4: bool = False) -> list[str]:
    urls: list[str] = []

    def walk(o) -> None:
        if isinstance(o, str):
            low = o.lower()
            if o.startswith("http://") or o.startswith("https://"):
                if require_mp4 and not (".mp4" in low or "video/tos" in low):
                    return
                if o not in urls:
                    urls.append(o)
        elif isinstance(o, dict):
            for k, v in o.items():
                if isinstance(v, str) and "master" in str(k).lower() and v.startswith("http"):
                    if v not in urls:
                        urls.insert(0, v)
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(obj)
    return urls


# ---------------------------------------------------------------------------
# Probe builders
# ---------------------------------------------------------------------------

def _finalize_probe(probe: dict, platform: str) -> dict:
    dec = decorators(platform)
    probe.setdefault("platform", platform)
    for k, v in dec.items():
        probe.setdefault(k, v)
    has_video = bool(probe.get("has_video"))
    has_photos = bool(probe.get("has_photos"))
    has_audio = bool(probe.get("has_audio"))
    photo_supported = bool(probe.get("photo_supported"))
    probe["photo_supported"] = photo_supported
    cover_candidates: list[str] = []
    for u in list(probe.get("_cover_candidates") or []) + [probe.get("_cover_remote") or ""]:
        if isinstance(u, str) and u.startswith(("http://", "https://")) and u not in cover_candidates:
            cover_candidates.append(u)
    probe["_cover_candidates"] = cover_candidates
    if not probe.get("_cover_remote") and cover_candidates:
        probe["_cover_remote"] = cover_candidates[0]
    has_cover = bool(has_video and cover_candidates)
    probe["has_cover"] = has_cover
    if has_video and has_photos:
        probe["kind"] = "mixed"
    elif has_video:
        probe["kind"] = "video"
    elif has_photos:
        probe["kind"] = "images"
    else:
        probe["kind"] = "text"
    caps = {
        "video": has_video,
        "cover": has_cover,
        "photos": bool(photo_supported or has_photos),
        "audio": has_audio,
        "caption": True,
        "subtitles": bool(probe.get("has_subtitles")),
    }
    probe["capabilities"] = caps
    probe.setdefault("stats", {})
    probe.setdefault("tags", [])
    probe.setdefault("description", "")
    probe.setdefault("author_name", "")
    probe.setdefault("author_handle", "")
    probe.setdefault("duration", 0)
    probe.setdefault("timestamp", 0)
    probe.setdefault("image_count", None)
    probe.setdefault("qualities", _qualities(0) if not has_video else [])
    probe.setdefault("warning", "")
    probe.setdefault("_ref", platform_info(platform).get("referer") or probe.get("url") or "")
    return probe


def build_public_probe(probe: dict) -> dict:
    pub = {k: v for k, v in probe.items() if not k.startswith("_") and k != "cover_remote"}
    pub["cover"] = _image_proxy_url(probe.get("_cover_remote") or "", probe.get("_ref") or "")
    pub["has_subtitles"] = bool(pub.get("capabilities", {}).get("subtitles"))
    return pub


def _build_from_ytdlp(info: dict, url: str, platform: str, settings: dict) -> dict:
    raw_info = info
    warning = ""
    eff = info
    entries = [e for e in (info.get("entries") or []) if isinstance(e, dict)] if isinstance(info.get("entries"), list) else []
    if info.get("_type") in ("playlist", "multi_video") or entries:
        if entries:
            eff = entries[0]
            if len(entries) > 1:
                warning = "检测到合集 / 多 P / 多图作品，视频仅提取第一项；图片会提取整个作品中的图片。"
        elif info.get("_type") in ("playlist", "multi_video") and not info.get("formats"):
            warning = "这个链接指向合集或播放列表，当前版本只处理单条作品。"

    formats = eff.get("formats") or info.get("formats") or []
    if not isinstance(formats, list):
        formats = []

    heights: set[int] = set()
    avc_heights: set[int] = set()
    has_video = False
    has_audio_fmt = False
    has_audio_meta = False
    for f in formats:
        if not isinstance(f, dict):
            continue
        vcodec = f.get("vcodec")
        acodec = f.get("acodec")
        v_ext = str(f.get("video_ext") or "").lower()
        a_ext = str(f.get("audio_ext") or "").lower()
        ext = str(f.get("ext") or "").lower()
        has_codec_meta = ("vcodec" in f) or ("acodec" in f)
        has_ext_meta = ("video_ext" in f) or ("audio_ext" in f)
        if "audio_ext" in f or "acodec" in f:
            has_audio_meta = True
        # Direct-format extractors (for example X animated GIFs) return only an
        # mp4 URL plus video_ext/audio_ext, without vcodec/acodec.
        video_like = (vcodec not in (None, "none")) or (v_ext not in ("", "none"))
        if not has_codec_meta and not has_ext_meta:
            video_like = ext in VIDEO_EXTS
        audio_like = (acodec not in (None, "none")) or (a_ext not in ("", "none"))
        if video_like:
            has_video = True
            is_avc = str(vcodec or "").lower().startswith(("avc", "h264"))
            h = 0
            try:
                h = int(f.get("height") or 0)
                if h > 0:
                    heights.add(h)
                    if is_avc:
                        avc_heights.add(h)
            except (TypeError, ValueError):
                pass
            if not h:
                m = re.search(r"[x×](\d{3,4})", str(f.get("resolution") or ""))
                if m:
                    hh = int(m.group(1))
                    heights.add(hh)
                    if is_avc:
                        avc_heights.add(hh)
        if audio_like:
            has_audio_fmt = True
    # Some extractors omit audio metadata entirely. In that case a video stream is
    # assumed to carry audio; explicit audio_ext/audio codec metadata wins when present.
    if has_audio_meta:
        has_audio = bool(has_audio_fmt)
    else:
        has_audio = bool(has_video or has_audio_fmt)

    # The UI/download selector prefers H.264 (AVC) for maximum player
    # compatibility, so report the highest resolution that policy can reach.
    # If a site has no AVC at all, fall back to all available codecs.
    max_height = max(avc_heights) if avc_heights else (max(heights) if heights else 0)
    title_src = eff.get("title") or raw_info.get("title") or eff.get("fulltitle") or raw_info.get("fulltitle") or ""
    title = one_line(title_src, 90) or "未命名作品"
    desc = clean_text(eff.get("description") or raw_info.get("description") or eff.get("caption") or "")
    if not desc and eff.get("title") and platform in ("x", "twitter", "instagram"):
        desc = clean_text(eff.get("title"))
    author = (
        eff.get("uploader") or eff.get("channel") or eff.get("creator")
        or raw_info.get("uploader") or raw_info.get("channel") or raw_info.get("creator")
        or eff.get("artist") or ""
    )
    handle = eff.get("uploader_id") or raw_info.get("uploader_id") or eff.get("channel_id") or raw_info.get("channel_id") or ""
    handle = str(handle or "")
    if author and handle and str(author).strip() == handle.strip():
        # keep both but avoid clutter in UI; handle is shown only when different
        pass
    tags = eff.get("tags") or raw_info.get("tags") or []
    tags = [str(t).lstrip("#").strip() for t in tags if str(t).strip()][:12] if isinstance(tags, list) else []

    thumb = eff.get("thumbnail") or raw_info.get("thumbnail") or ""
    ranked_thumbs: list[tuple[tuple[int, int], str]] = []
    if not thumb:
        thumbs = raw_info.get("thumbnails") or eff.get("thumbnails") or []
        if isinstance(thumbs, list):
            for th in reversed(thumbs):
                if isinstance(th, dict) and th.get("url"):
                    thumb = th["url"]
                    break
    for source_info in (eff, raw_info):
        for th in source_info.get("thumbnails") or []:
            if isinstance(th, dict) and isinstance(th.get("url"), str) and th["url"].startswith(("http://", "https://")):
                try:
                    score = (int(th.get("preference") or 0), int(th.get("width") or 0) * int(th.get("height") or 0))
                except (TypeError, ValueError):
                    score = (0, 0)
                ranked_thumbs.append((score, th["url"]))
    ranked_thumbs.sort(key=lambda x: x[0], reverse=True)
    cover_candidates: list[str] = []
    for u in [thumb] + [u for _, u in ranked_thumbs]:
        if isinstance(u, str) and u.startswith(("http://", "https://")) and u not in cover_candidates:
            cover_candidates.append(u)
    thumb = cover_candidates[0] if cover_candidates else ""
    stats = _clean_stats({
        "views": eff.get("view_count", raw_info.get("view_count")),
        "likes": eff.get("like_count", raw_info.get("like_count")),
        "comments": eff.get("comment_count", raw_info.get("comment_count")),
        "shares": eff.get("repost_count", raw_info.get("repost_count")),
        "collects": eff.get("collect_count", raw_info.get("collect_count")),
    })
    subtitle_keys = [k for k in (raw_info.get("subtitles") or {}) if k != "live_chat"]
    auto_keys = [k for k in (raw_info.get("automatic_captions") or {}) if k != "live_chat"]
    if eff is not raw_info:
        subtitle_keys = list(dict.fromkeys(subtitle_keys + [k for k in (eff.get("subtitles") or {}) if k != "live_chat"]))
        auto_keys = list(dict.fromkeys(auto_keys + [k for k in (eff.get("automatic_captions") or {}) if k != "live_chat"]))

    photo_supported = platform in PHOTO_GDL_PLATFORMS
    # A few platforms expose image galleries besides video.
    if platform == "bilibili" and re.search(r"/(opus|read)/", url):
        photo_supported = True

    ts = eff.get("timestamp") or raw_info.get("timestamp") or eff.get("release_timestamp") or 0
    duration = eff.get("duration") or raw_info.get("duration") or eff.get("duration_seconds") or 0
    try:
        duration = round(float(duration), 2)
    except (TypeError, ValueError):
        duration = 0

    probe = {
        "url": url,
        "resolved_url": raw_info.get("webpage_url") or eff.get("webpage_url") or url,
        "title": title,
        "description": desc,
        "author_name": str(author or ""),
        "author_handle": handle,
        "cover_remote": thumb,
        "_cover_remote": thumb,
        "_cover_candidates": cover_candidates,
        "duration": duration,
        "timestamp": ts if isinstance(ts, (int, float)) else 0,
        "stats": stats,
        "tags": tags,
        "has_video": has_video,
        "has_photos": False,
        "has_audio": has_audio,
        "photo_supported": photo_supported,
        "image_count": None,
        "qualities": _qualities(max_height) if has_video else _qualities(0),
        "has_subtitles": bool(subtitle_keys or auto_keys),
        "manual_subtitle_count": len(subtitle_keys),
        "auto_subtitle_count": len(auto_keys),
        "source": "yt-dlp",
        "warning": warning,
        "extractor": raw_info.get("extractor_key") or raw_info.get("extractor") or "",
        "webpage_url": raw_info.get("webpage_url") or url,
        "_media": {"max_height": max_height},
    }
    if info.get("_ytdlp_client"):
        probe["_ytdlp_client"] = str(info["_ytdlp_client"])
    return _finalize_probe(probe, platform)


def _gallery_username(item: dict):
    author = item.get("author")
    if isinstance(author, dict):
        name = author.get("name") or author.get("nick") or author.get("nickname") or author.get("username")
        handle = author.get("nick") or author.get("username") or author.get("screen_name") or ""
        if name:
            return str(name), str(handle or "")
    user = item.get("user")
    if isinstance(user, dict):
        name = user.get("name") or user.get("nickname") or user.get("username")
        if name:
            return str(name), str(user.get("username") or user.get("nick") or "")
    for key in ("username", "uploader", "artist", "user_name", "nickname"):
        if item.get(key):
            return str(item[key]), ""
    return "", ""


def _build_from_gallery(items: list[dict], url: str, platform: str) -> dict | None:
    if not items:
        return None
    image_items = []
    video_items = []
    for it in items:
        if not isinstance(it, dict):
            continue
        ext = str(it.get("extension") or _ext_lower(it.get("url") or "")).lower().lstrip(".")
        if ext in IMAGE_EXTS:
            image_items.append(it)
        elif ext in VIDEO_EXTS:
            video_items.append(it)
        elif it.get("url") and "video" in str(it.get("type") or "").lower():
            video_items.append(it)
    if not image_items and not video_items:
        return None
    if not image_items:
        # Video-only gallery results are handled by yt-dlp; a gallery probe is only
        # useful when the post actually contains photos.
        return None
    first = image_items[0] if image_items else items[0]

    def as_text(val) -> str:
        if isinstance(val, list):
            return "\n".join(clean_text(x) for x in val if isinstance(x, (str, int, float)))
        if isinstance(val, dict):
            return ""
        return clean_text(val)

    text = ""
    for key in ("content", "description", "caption", "title", "text", "body"):
        val = first.get(key) or next((it.get(key) for it in items if isinstance(it, dict) and it.get(key)), "")
        val_text = as_text(val)
        if val_text.strip():
            text = val_text
            if key in ("content", "description", "caption", "text", "body"):
                break
    title_raw = first.get("title") if isinstance(first.get("title"), str) and first.get("title") else ""
    desc = text or as_text(title_raw)
    title_clean = re.sub(r"\s*https?://t\.co/\S+", "", desc).strip()
    title = one_line(title_raw, 90) if title_raw else title_from_text(title_clean, fallback="图片作品")
    author, handle = _gallery_username(first)
    if not author:
        for it in items:
            author, handle = _gallery_username(it)
            if author:
                break
    tags: list[str] = []
    raw_tags = first.get("tags") or []
    if isinstance(raw_tags, list):
        for t in raw_tags:
            if isinstance(t, dict):
                t = t.get("name") or t.get("tag") or ""
            t = str(t).lstrip("#").strip()
            if t and t not in tags:
                tags.append(t)
    tags = tags[:12]
    if not tags and desc:
        tags = list(dict.fromkeys(re.findall(r"#([^#\s@]+)", desc)))[:12]
    stats = _clean_stats({
        "likes": first.get("likes", first.get("favorite_count", first.get("favorites"))),
        "comments": first.get("replies", first.get("reply_count")),
        "shares": first.get("reblogs", first.get("retweet_count", first.get("reposts"))),
        "views": first.get("views", first.get("view_count")),
    })
    cover = ""
    if image_items:
        cover = str(image_items[0].get("url") or "")
    if not cover:
        for it in items:
            if isinstance(it, dict) and it.get("url"):
                cover = str(it["url"])
                break
    ts = first.get("date") or first.get("datetime") or 0
    if not isinstance(ts, (int, float)):
        ts = 0
    image_count = len(image_items)
    has_photos = image_count > 0
    warning = ""
    if video_items and not image_items:
        warning = "这个作品看起来包含视频，当前链接先按图片模式解析；可以改用视频平台链接或重新解析。"
    probe = {
        "url": url,
        "resolved_url": first.get("post_url") or url,
        "title": title,
        "description": desc or title,
        "author_name": author,
        "author_handle": handle,
        "cover_remote": cover,
        "_cover_remote": cover,
        "duration": 0,
        "timestamp": ts,
        "stats": stats,
        "tags": tags,
        "has_video": False,
        "has_photos": has_photos,
        "has_audio": False,
        "photo_supported": True,
        "image_count": image_count,
        "qualities": _qualities(0),
        "has_subtitles": False,
        "source": "gallery-dl",
        "warning": warning,
        "_media": {"gallery": True},
    }
    return _finalize_probe(probe, platform)


# ---------------------------------------------------------------------------
# Platform-specific probes
# ---------------------------------------------------------------------------

def _probe_douyin(url: str, settings: dict) -> dict:
    cp = config.cookies_path()
    proxy = settings.get("proxy") or ""
    resp = fetch_html(url, ua=UA_MOBILE, cookies_path=cp, proxy=proxy, timeout=25, headers={"Referer": "https://www.douyin.com/"})
    final = resp.get("url") or url
    text = resp.get("text") or ""
    probe_text = final + "\n" + text[:350000]
    m = re.search(r"(?:/video/|/note/|/slides/|modal_id=)(\d{15,25})", probe_text)
    vid = m.group(1) if m else ""
    if not vid:
        # Last attempt: let yt-dlp resolve it (works if cookies are available).
        info, err, _ = _probe_ytdlp_raw(url, settings)
        if info:
            p = _build_from_ytdlp(info, url, "douyin", settings)
            if p.get("has_video"):
                return p
        raise AppError(
            "UNAVAILABLE", "没有从抖音链接里找到作品 ID",
            "确认复制的是单条视频或图集作品链接；短链过期时，请在 App 里重新分享一次。", err[-400:],
        )
    note_hint = bool(re.search(r"/(note|slides)/", final + " " + url))
    kinds = ["note", "slides", "video"] if note_hint else ["video", "note", "slides"]
    item = None
    detail = ""
    for kind in kinds:
        share_url = f"https://www.iesdouyin.com/share/{kind}/{vid}/"
        try:
            sh = fetch_html(share_url, ua=UA_MOBILE, cookies_path=cp, proxy=proxy, timeout=25, headers={"Referer": final})
        except AppError as exc:
            detail = exc.detail or exc.message
            continue
        st = _json_after(sh.get("text") or "", "window._ROUTER_DATA")
        if st is not None:
            item = _find_router_item(st)
            if item:
                break
    if not item:
        info, err, _ = _probe_ytdlp_raw(url, settings)
        if info:
            p = _build_from_ytdlp(info, url, "douyin", settings)
            if p.get("has_video"):
                return p
        raise AppError(
            "UNAVAILABLE", "抖音作品不可见、已删除，或分享链接已过期",
            "重新从抖音 App 复制最新分享链接；如需访问受限内容，请在设置里导入抖音 cookies.txt。",
            detail,
        )

    desc = clean_text(item.get("desc") or "")
    video = item.get("video") if isinstance(item.get("video"), dict) else {}
    play_addr = video.get("play_addr") if isinstance(video.get("play_addr"), dict) else {}
    uri = str(play_addr.get("uri") or "")
    play_list = [u for u in (play_addr.get("url_list") or []) if isinstance(u, str) and u.startswith("http")]
    images: list[list[str]] = []
    for im in item.get("images") or []:
        if not isinstance(im, dict):
            continue
        urls: list[str] = []
        for key in ("url_list", "download_url_list"):
            for u in im.get(key) or []:
                if isinstance(u, str) and u.startswith("http") and u not in urls:
                    urls.append(u)
        if urls:
            images.append(urls)
    has_photos = bool(images)
    valid_uri = bool(uri) and not uri.startswith("http") and not has_photos
    has_video = valid_uri or (not has_photos and any("video_id=" in u for u in play_list))
    if not has_video and not has_photos:
        raise AppError(
            "UNAVAILABLE", "这个抖音作品里没有公开的视频或图片",
            "确认作品是公开的；图文或视频作品可以重新分享后再试。",
        )
    author = item.get("author") if isinstance(item.get("author"), dict) else {}
    author_name = str(author.get("nickname") or "")
    handle = str(author.get("unique_id") or author.get("short_id") or "")
    if handle and not handle.startswith("@"):
        handle = "@" + handle
    cover_candidates: list[str] = []
    if images:
        cover_candidates = list(images[0])
    else:
        for key in ("origin_cover", "cover", "dynamic_cover"):
            cov = video.get(key)
            if not isinstance(cov, dict):
                continue
            for u in cov.get("url_list") or []:
                if isinstance(u, str) and u.startswith(("http://", "https://")) and u not in cover_candidates:
                    cover_candidates.append(u)
        for bt in video.get("big_thumbs") or []:
            if not isinstance(bt, dict):
                continue
            for u in bt.get("url_list") or []:
                if isinstance(u, str) and u.startswith(("http://", "https://")) and u not in cover_candidates:
                    cover_candidates.append(u)
        if not cover_candidates:
            # Some older/partial SSR payloads use a plain thumb field.
            cov = video.get("thumb") if isinstance(video.get("thumb"), dict) else {}
            for u in cov.get("url_list") or []:
                if isinstance(u, str) and u.startswith(("http://", "https://")) and u not in cover_candidates:
                    cover_candidates.append(u)
    cover = cover_candidates[0] if cover_candidates else ""
    try:
        dur_raw = float(video.get("duration") or item.get("duration") or 0)
    except (TypeError, ValueError):
        dur_raw = 0
    duration = round(dur_raw / 1000.0 if dur_raw > 1000 else dur_raw, 2)
    stats = _clean_stats({
        "views": (item.get("statistics") or {}).get("play_count"),
        "likes": (item.get("statistics") or {}).get("digg_count"),
        "comments": (item.get("statistics") or {}).get("comment_count"),
        "shares": (item.get("statistics") or {}).get("share_count"),
        "collects": (item.get("statistics") or {}).get("collect_count"),
    })
    tags: list[str] = []
    for tx in item.get("text_extra") or []:
        if isinstance(tx, dict):
            tag = str(tx.get("hashtag_name") or "").strip()
            if tag and tag not in tags:
                tags.append(tag)
    if not tags and desc:
        tags = list(dict.fromkeys(re.findall(r"#([^#\s@]+)", desc)))[:12]
    try:
        width = int(video.get("width") or 0)
        height = int(video.get("height") or 0)
    except (TypeError, ValueError):
        width = height = 0
    max_height = height if has_video else 0
    aweme_id = str(item.get("aweme_id") or vid)
    title = title_from_text(desc, fallback=("抖音图集" if has_photos else "抖音视频") + f" {aweme_id[-6:]}")
    probe = {
        "url": url,
        "resolved_url": final if final.startswith("http") else url,
        "title": title,
        "description": desc or title,
        "author_name": author_name,
        "author_handle": handle,
        "cover_remote": cover,
        "_cover_remote": cover,
        "_cover_candidates": cover_candidates,
        "duration": duration if has_video else 0,
        "timestamp": item.get("create_time") or 0,
        "stats": stats,
        "tags": tags[:12],
        "has_video": has_video,
        "has_photos": has_photos,
        "has_audio": has_video,
        "photo_supported": has_photos,
        "image_count": len(images) if has_photos else None,
        # Douyin's SSR video.width/height describes the source canvas and often
        # overstates what the no-cookie play endpoint actually serves, so keep
        # the public quality menu at 1080P "up to" instead of promising 2K/4K.
        "qualities": _qualities(1080) if has_video else _qualities(0),
        "has_subtitles": False,
        "source": "douyin-ssr",
        "warning": "",
        "extractor": "Douyin SSR",
        "_ref": "https://www.douyin.com/",
        "_media": {
            "douyin": {
                "id": aweme_id,
                "kind": "images" if has_photos else "video",
                "video_uri": uri if not has_photos else "",
                "play_urls": play_list if not has_photos else [],
                "images": images,
                "width": width,
                "height": height,
            }
        },
    }
    return _finalize_probe(probe, "douyin")


def _xhs_fetch_note(url: str, settings: dict, ua: str, original_url: str | None = None):
    cp = config.cookies_path()
    proxy = settings.get("proxy") or ""
    resp = fetch_html(url, ua=ua, cookies_path=cp, proxy=proxy, timeout=25, headers={"Referer": "https://www.xiaohongshu.com/"})
    state = _json_after(resp.get("text") or "", "window.__INITIAL_STATE__", replace_undefined=True)
    note = _find_xhs_note(state)
    return resp, state, note


def _probe_xhs(url: str, settings: dict) -> dict:
    try:
        resp, state, note = _xhs_fetch_note(url, settings, UA_DESKTOP)
    except AppError:
        raise
    final = resp.get("url") or url
    if not note:
        # Mobile pages use a different state shape; retry once with the original link.
        try:
            resp2, state2, note2 = _xhs_fetch_note(url, settings, UA_MOBILE)
            if note2:
                resp, state, note = resp2, state2, note2
                final = resp.get("url") or final
            else:
                note = None
        except AppError:
            note = None
    if not note:
        if "/login" in final or "/404" in final:
            if "/login" in final:
                raise AppError(
                    "NEED_LOGIN", "小红书要求登录后才能查看这条笔记",
                    "重新从 App 复制最新的分享链接（需带 xsec_token）；仍失败时，在设置里导入含 xiaohongshu.com 的 cookies.txt。",
                )
            raise AppError(
                "UNAVAILABLE", "小红书笔记不可见或已删除",
                "重新从 App 复制最新分享链接后再试；带 xsec_token 的完整链接成功率更高。",
            )
        raise AppError(
            "NEED_LOGIN", "小红书没有返回笔记内容，通常需要登录态",
            "重新复制最新分享链接（保留 xsec_token）；或导入含 xiaohongshu.com 的 cookies.txt。",
        )
    image_urls: list[list[str]] = []
    for im in note.get("imageList") or []:
        if not isinstance(im, dict):
            continue
        urls: list[str] = []
        for key in ("urlDefault", "url", "urlPre", "url_default"):
            u = im.get(key)
            if isinstance(u, str) and u.startswith("http") and u not in urls:
                urls.append(u)
        for info_item in im.get("infoList") or []:
            if isinstance(info_item, dict):
                u = info_item.get("url")
                if isinstance(u, str) and u.startswith("http") and u not in urls:
                    urls.append(u)
        if urls:
            image_urls.append(urls)
    video = note.get("video") if isinstance(note.get("video"), dict) else {}
    video_urls = _first_url_from_obj(video, require_mp4=True)
    note_type = str(note.get("type") or "").lower()
    has_video = note_type == "video" or (bool(video_urls) and not note.get("imageList"))
    has_photos = bool(image_urls) and not has_video
    if not has_video and not has_photos:
        raise AppError(
            "UNAVAILABLE", "这条小红书笔记里没有可提取的图片或视频",
            "确认笔记仍然公开可见，并重新复制分享链接。",
        )
    desc = clean_text(note.get("desc") or "")
    title_raw = clean_text(note.get("title") or "")
    title = one_line(title_raw, 90) if title_raw else title_from_text(desc, fallback="小红书笔记")
    user = note.get("user") if isinstance(note.get("user"), dict) else {}
    author_name = str(user.get("nickname") or user.get("nickName") or user.get("name") or "")
    handle = str(user.get("redId") or user.get("red_id") or "")
    if handle and not handle.startswith("@"):
        handle = "@" + handle
    interact = note.get("interactInfo") if isinstance(note.get("interactInfo"), dict) else {}
    stats = _clean_stats({
        "likes": interact.get("likedCount", interact.get("liked_count")),
        "collects": interact.get("collectedCount", interact.get("collected_count")),
        "comments": interact.get("commentCount", interact.get("comment_count")),
        "shares": interact.get("shareCount", interact.get("share_count")),
    })
    tags = []
    for tg in note.get("tagList") or []:
        if isinstance(tg, dict) and tg.get("name"):
            name = str(tg["name"]).lstrip("#").strip()
            if name and name not in tags:
                tags.append(name)
    if not tags and desc:
        tags = list(dict.fromkeys(re.findall(r"#([^#\s@]+)", desc)))[:12]
    if not tags and title_raw:
        tags = list(dict.fromkeys(re.findall(r"#([^#\s@]+)", title_raw)))[:12]
    cover_candidates: list[str] = []
    if image_urls:
        cover_candidates.extend(image_urls[0])
    if video:
        for vobj in (video.get("image"), video.get("cover")):
            if not isinstance(vobj, dict):
                continue
            for u in _first_url_from_obj(vobj, require_mp4=False):
                path_low = (urlparse(u).path or "").lower()
                if any(x in path_low for x in (".mp4", ".m3u8", ".mov", ".flv", ".webm")):
                    continue
                if u.startswith(("http://", "https://")) and u not in cover_candidates:
                    cover_candidates.append(u)
    cover = cover_candidates[0] if cover_candidates else ""
    note_id = str(note.get("noteId") or note.get("id") or note.get("note_id") or "")
    if not note_id:
        m = re.search(r"/(?:explore|discovery/item|item)/([0-9a-fA-F]{24})", final + " " + url)
        note_id = m.group(1) if m else ""
    ts_value = note.get("time") or note.get("lastUpdateTime") or 0
    if isinstance(ts_value, (int, float)) and ts_value > 1_000_000_000_000:
        ts_value = ts_value / 1000.0
    probe = {
        "url": url,
        "resolved_url": final if final.startswith("http") else url,
        "title": title,
        "description": desc or title,
        "author_name": author_name,
        "author_handle": handle,
        "cover_remote": cover,
        "_cover_remote": cover,
        "_cover_candidates": cover_candidates,
        "duration": 0,
        "timestamp": ts_value,
        "stats": stats,
        "tags": tags[:12],
        "has_video": has_video,
        "has_photos": has_photos,
        "has_audio": has_video,
        "photo_supported": has_photos,
        "image_count": len(image_urls) if has_photos else None,
        "qualities": _qualities(1080) if has_video else _qualities(0),
        "has_subtitles": False,
        "source": "xhs-ssr",
        "warning": "",
        "extractor": "Xiaohongshu SSR",
        "_ref": "https://www.xiaohongshu.com/",
        "_media": {
            "xhs": {
                "note_id": note_id,
                "kind": "video" if has_video else "images",
                "video_urls": video_urls,
                "images": image_urls,
            }
        },
    }
    return _finalize_probe(probe, "xiaohongshu")


_DOUBAO_IMAGE_FIELDS = (
    "image_ori_raw", "image_ori", "image_preview", "image_preview_resize",
    "image_thumb_ori", "image_thumb",
)


def _find_doubao_share_payload(obj):
    """Find Doubao's shareInfo payload (data.share_info + message_snapshot)."""
    if isinstance(obj, dict):
        data = obj.get("data")
        if isinstance(data, dict):
            si = data.get("share_info")
            snap = data.get("message_snapshot")
            if isinstance(si, dict) and si and isinstance(snap, dict):
                return obj
        for v in obj.values():
            found = _find_doubao_share_payload(v)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_doubao_share_payload(v)
            if found is not None:
                return found
    return None


def _extract_doubao_share_payload(html_text: str):
    """Extract shareInfo from the SSR script attributes or _ROUTER_DATA.

    Doubao's Modern.js page embeds the share snapshot as an HTML-escaped JSON
    array in a <script data-fn-name="r" data-fn-args='...'> attribute, while
    window._ROUTER_DATA.loaderData only carries the empty shell on current pages.
    """
    for m in re.finditer(r"<script\b((?:\"[^\"]*\"|'[^']*'|[^'\">])*)>", html_text or "", re.S):
        args_raw = ""
        for am in re.finditer(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", m.group(1), re.S):
            if am.group(1).lower() == "data-fn-args":
                args_raw = html_lib.unescape(am.group(2) or am.group(3) or am.group(4) or "")
                break
        if not args_raw or "shareInfo" not in args_raw:
            continue
        try:
            parsed = json.loads(args_raw)
        except Exception:
            continue
        found = _find_doubao_share_payload(parsed)
        if found is not None:
            return found
    rd = _json_after(html_text or "", "window._ROUTER_DATA")
    if rd is not None:
        return _find_doubao_share_payload(rd)
    return None


def _doubao_maybe_json(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return value
    return value


def _doubao_collect_creations(obj, out: list[dict], depth: int = 0) -> None:
    """Collect creation_block.creations (type 2074) from message blocks."""
    if depth > 6:
        return
    if isinstance(obj, dict):
        cb = obj.get("creation_block")
        if isinstance(cb, dict):
            creations = cb.get("creations")
            if isinstance(creations, list):
                for c in creations:
                    if isinstance(c, dict):
                        out.append(c)
        for k, v in obj.items():
            if k == "creation_block":
                continue
            if isinstance(v, (dict, list)):
                _doubao_collect_creations(v, out, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, (dict, list)):
                _doubao_collect_creations(v, out, depth + 1)


def _doubao_collect_texts(obj, out: list[str], depth: int = 0) -> None:
    if depth > 6:
        return
    if isinstance(obj, dict):
        tb = obj.get("text_block")
        if isinstance(tb, dict):
            t = tb.get("text")
            if isinstance(t, str) and t.strip():
                out.append(t.strip())
        elif isinstance(obj.get("text"), str) and obj.get("text").strip():
            out.append(obj["text"].strip())
        for k, v in obj.items():
            if k == "text_block":
                continue
            if isinstance(v, (dict, list)):
                _doubao_collect_texts(v, out, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, (dict, list)):
                _doubao_collect_texts(v, out, depth + 1)


def _doubao_collect_messages(snapshot, out: list[dict], depth: int = 0) -> None:
    """Collect message-like objects from message_list / thread_message_list trees."""
    if depth > 9:
        return
    if isinstance(snapshot, dict):
        if (
            snapshot.get("message_id") is not None
            and ("content" in snapshot or "content_block" in snapshot)
            and ("user_type" in snapshot or "message_type" in snapshot)
        ):
            out.append(snapshot)
        for k, v in snapshot.items():
            if k in ("content", "content_block", "ext"):
                continue
            if isinstance(v, (dict, list)):
                _doubao_collect_messages(v, out, depth + 1)
    elif isinstance(snapshot, list):
        for v in snapshot:
            if isinstance(v, (dict, list)):
                _doubao_collect_messages(v, out, depth + 1)


def _doubao_collect_images_and_text(payload: dict) -> tuple[list[dict], list[str], list[str]]:
    """Return (generated images, creation prompts, fallback conversation text)."""
    data = payload.get("data") or {}
    snapshot = data.get("message_snapshot") or {}
    messages: list[dict] = []
    _doubao_collect_messages(snapshot, messages)
    images: list[dict] = []
    seen_keys: set[str] = set()
    prompts: list[str] = []
    user_texts: list[str] = []
    assistant_texts: list[str] = []
    for msg in messages:
        blocks = msg.get("content_block")
        if not isinstance(blocks, list) or not blocks:
            blocks = _doubao_maybe_json(msg.get("content"))
        if not isinstance(blocks, list):
            continue
        is_user = msg.get("user_type") == 1
        text_bucket = user_texts if is_user else assistant_texts
        for block in blocks:
            if not isinstance(block, dict):
                continue
            content = _doubao_maybe_json(block.get("content"))
            if content is None:
                content = _doubao_maybe_json(block.get("content_v2"))
            # Walk both the raw block and its decoded content: different SSR
            # versions store creation_block as a dict or as a JSON string.
            _doubao_collect_texts(content, text_bucket)
            creations: list[dict] = []
            _doubao_collect_creations(content, creations)
            if not creations:
                _doubao_collect_creations(block, creations)
            for c in creations:
                img = c.get("image")
                if not isinstance(img, dict):
                    continue
                urls: list[str] = []
                for field in _DOUBAO_IMAGE_FIELDS:
                    node = img.get(field)
                    node_url = node.get("url") if isinstance(node, dict) else (node if isinstance(node, str) else "")
                    if isinstance(node_url, str):
                        node_url = html_lib.unescape(node_url)
                        if node_url.startswith(("http://", "https://")) and node_url not in urls:
                            urls.append(node_url)
                if not urls:
                    continue
                key = str(img.get("key") or c.get("id") or urls[0].split("?", 1)[0])
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                gp = c.get("gen_params") if isinstance(c.get("gen_params"), dict) else img.get("gen_params")
                prompt = clean_text(gp.get("prompt") or "") if isinstance(gp, dict) else ""
                if prompt and prompt not in prompts:
                    prompts.append(prompt)
                node = img.get("image_ori_raw")
                if not isinstance(node, dict):
                    node = img.get("image_ori") if isinstance(img.get("image_ori"), dict) else (img.get("image_preview") if isinstance(img.get("image_preview"), dict) else {})
                try:
                    iw, ih = int(node.get("width") or 0), int(node.get("height") or 0)
                except (TypeError, ValueError):
                    iw = ih = 0
                thumb = ""
                for field in ("image_thumb", "image_thumb_ori", "image_preview"):
                    tnode = img.get(field)
                    if isinstance(tnode, dict) and isinstance(tnode.get("url"), str):
                        thumb = html_lib.unescape(tnode["url"])
                        break
                images.append({
                    "key": key, "urls": urls, "width": iw, "height": ih,
                    "thumb": thumb, "prompt": prompt,
                })
    fallback_texts: list[str] = []
    for t in user_texts + assistant_texts:
        if t and t not in fallback_texts:
            fallback_texts.append(t)
    return images, prompts, fallback_texts


def _build_doubao_probe(payload: dict, url: str, resolved_url: str = "") -> dict:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise AppError("UNAVAILABLE", "没有读到这个豆包分享页的内容", hint="请重新从豆包分享对话后复制新的链接。")
    data = payload["data"]
    si = data.get("share_info") or {}
    if not isinstance(si, dict):
        si = {}
    images, prompts, texts = _doubao_collect_images_and_text(payload)
    if not images:
        raise AppError(
            "NO_MEDIA", "这个豆包分享里没有找到生成的图片",
            hint="目前支持豆包对话中生成的图片；纯文字对话或只有用户上传的参考图暂不支持。",
        )
    share_name = clean_text(si.get("share_name") or "")
    title_src = one_line(share_name or (prompts[0] if prompts else "") or "豆包 AI 生图", 90)
    desc_parts = prompts[:4] if prompts else texts[:6]
    desc = "\n\n".join(desc_parts)[:2000] if desc_parts else title_src
    user = si.get("user") if isinstance(si.get("user"), dict) else {}
    author_name = clean_text(user.get("nick_name") or "")
    timestamp = 0.0
    try:
        raw_ts = float(si.get("share_time") or 0)
        timestamp = raw_ts / 1000.0 if raw_ts > 10_000_000_000 else raw_ts
    except (TypeError, ValueError):
        timestamp = 0.0
    first_thumb = images[0].get("thumb") or images[0]["urls"][0]
    probe = {
        "url": url,
        "resolved_url": resolved_url or url,
        "title": title_src,
        "description": desc,
        "author_name": author_name or "豆包用户",
        "author_handle": "",
        "cover_remote": first_thumb,
        "_cover_remote": first_thumb,
        "duration": 0,
        "timestamp": timestamp,
        "stats": {},
        "tags": [],
        "has_video": False,
        "has_photos": True,
        "has_audio": False,
        "photo_supported": True,
        "image_count": len(images),
        "qualities": _qualities(0),
        "has_subtitles": False,
        "source": "doubao-ssr",
        "warning": "",
        "extractor": "Doubao share SSR",
        "_ref": "https://www.doubao.com/",
        "_media": {
            "doubao": {
                "images": [im["urls"] for im in images],
                "keys": [im["key"] for im in images],
                "width": images[0].get("width") or 0,
                "height": images[0].get("height") or 0,
                "prompts": prompts,
            }
        },
    }
    return _finalize_probe(probe, "doubao")


def _probe_doubao(url: str, settings: dict) -> dict:
    path = urlparse(url).path or ""
    if not re.search(r"/thread/[A-Za-z0-9_-]+", path):
        raise AppError(
            "UNAVAILABLE", "这不像一条豆包分享链接",
            hint="请在豆包对话里点「分享 → 复制链接」，使用包含 /thread/ 的公开链接。",
        )
    cp = config.cookies_path()
    proxy = settings.get("proxy") or ""
    user_cookie = config.cookie_header_for(url, cp) if cp else ""
    # Doubao's SSR serves an empty shell on the first anonymous hit and only
    # embeds shareInfo after the `ttwid` cookie from that response is sent back.
    # Keep one temporary Session for this probe so ttwid survives the retries;
    # the shared httpkit sessions intentionally clear cookies between requests.
    sess = requests.Session()
    headers = {
        "User-Agent": UA_DESKTOP,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
        "Referer": "https://www.doubao.com/",
    }
    resp_url = url
    payload = None
    last_exc: AppError | None = None
    last_status = 0
    try:
        for attempt in range(5):
            jar_pairs: list[str] = []
            seen_names: set[str] = set()
            for c in sess.cookies:
                if c.name not in seen_names:
                    seen_names.add(c.name)
                    jar_pairs.append(f"{c.name}={c.value}")
            h = dict(headers)
            merged_cookie = "; ".join(x for x in (user_cookie, "; ".join(jar_pairs)) if x)
            if merged_cookie:
                h["Cookie"] = merged_cookie
            try:
                r = sess.get(
                    url, headers=h, timeout=(min(10, 25), 25), allow_redirects=True,
                    proxies=config.proxy_for_requests(proxy),
                )
            except requests.RequestException as exc:
                last_exc = AppError(
                    "NETWORK", "无法连接豆包，可能是网络受限或需要代理",
                    hint="检查网络后重试；必要时在右上角「设置」里配置代理。",
                    detail=str(exc),
                )
                break
            resp_url = str(r.url)
            last_status = r.status_code
            text = r.content.decode("utf-8", "replace")
            payload = _extract_doubao_share_payload(text)
            if payload is not None:
                break
            # Empty SSR shell: retry once the Set-Cookie (ttwid) is in the jar.
            time.sleep(0.65)
    finally:
        try:
            sess.close()
        except Exception:
            pass
    if payload is None:
        if last_exc:
            raise last_exc
        if last_status and last_status >= 400:
            raise AppError(
                "UNAVAILABLE", f"豆包分享页返回了 HTTP {last_status}",
                hint="请确认分享链接仍然有效；如果页面要求登录，请在设置里导入豆包站点的 cookies.txt 后再试。",
            )
        raise AppError(
            "UNAVAILABLE", "没有读到这个豆包分享页的内容",
            hint="请确认这是一条公开分享的豆包对话，在豆包中重新「分享 → 复制链接」后再试；页面失效或需要登录时无法读取。",
        )
    return _build_doubao_probe(payload, url, resp_url)


def _probe_bugpk(url: str, platform: str, settings: dict) -> dict | None:
    q = quote(url, safe="")
    eps: list[str] = []
    if platform == "wechat_channels":
        eps.append(f"https://api.bugpk.com/api/wxsph?url={q}")
    eps.append(f"https://api.bugpk.com/api/short_videos?url={q}&platform={platform}")
    if platform in ("douyin", "kuaishou", "weibo", "xiaohongshu"):
        eps.append(f"https://api.bugpk.com/api/{platform}?url={q}")
    cp = config.cookies_path()
    proxy = settings.get("proxy") or ""
    for api in eps:
        try:
            data, _text, _status = fetch_json(api, ua=UA_MOBILE, cookies_path=cp, proxy=proxy, timeout=35)
        except AppError:
            continue
        if not isinstance(data, dict) or data.get("code") != 200:
            continue
        d = data.get("data")
        if isinstance(d, list):
            d = d[0] if d and isinstance(d[0], dict) else None
        if not isinstance(d, dict):
            continue
        urls: list[str] = []
        for key in ("url", "play_url", "video_url", "video"):
            v = d.get(key)
            if isinstance(v, str) and v.startswith("http") and v not in urls:
                urls.append(v)
        for b in d.get("video_backup") or []:
            if isinstance(b, dict) and isinstance(b.get("url"), str) and b["url"].startswith("http"):
                if b["url"] not in urls:
                    urls.append(b["url"])
            elif isinstance(b, str) and b.startswith("http") and b not in urls:
                urls.append(b)
        images: list[list[str]] = []
        raw_imgs = d.get("images") or d.get("image_list") or d.get("pics") or []
        if isinstance(raw_imgs, list):
            for im in raw_imgs:
                if isinstance(im, str) and im.startswith("http"):
                    images.append([im])
                elif isinstance(im, dict):
                    cand = [u for u in (im.get("urls") or im.get("url_list") or [im.get("url")]) if isinstance(u, str) and u.startswith("http")]
                    if cand:
                        images.append(cand)
        if not urls and not images:
            continue
        author = d.get("author")
        if isinstance(author, dict):
            author_name = str(author.get("name") or author.get("nickname") or "")
            handle = str(author.get("id") or author.get("unique_id") or "")
        else:
            author_name = str(author or "")
            handle = ""
        if handle and not handle.startswith("@"):
            handle = "@" + handle
        title = one_line(d.get("title") or d.get("desc") or "未命名作品", 90)
        desc = clean_text(d.get("desc") or d.get("description") or d.get("title") or "")
        cover_candidates: list[str] = []
        for key in ("cover", "pic", "thumbnail", "cover_url"):
            v = d.get(key)
            if isinstance(v, str) and v.startswith("http"):
                if v not in cover_candidates:
                    cover_candidates.append(v)
            if isinstance(v, list):
                for u in v:
                    if isinstance(u, str) and u.startswith("http") and u not in cover_candidates:
                        cover_candidates.append(u)
        if not cover_candidates and images:
            cover_candidates.extend(images[0])
        cover = cover_candidates[0] if cover_candidates else ""
        has_video = bool(urls)
        has_photos = bool(images)
        probe = {
            "url": url,
            "resolved_url": url,
            "title": title,
            "description": desc or title,
            "author_name": author_name,
            "author_handle": handle,
            "cover_remote": cover,
            "_cover_remote": cover,
            "_cover_candidates": cover_candidates,
            "duration": 0,
            "timestamp": 0,
            "stats": {},
            "tags": [],
            "has_video": has_video,
            "has_photos": has_photos,
            "has_audio": has_video,
            "photo_supported": has_photos,
            "image_count": len(images) if images else None,
            "qualities": _qualities(1080) if has_video else _qualities(0),
            "has_subtitles": False,
            "source": "bugpk",
            "warning": "当前使用公开解析接口获取直链，清晰度以源站提供为准。",
            "extractor": "BugPk fallback",
            "_media": {"bugpk": {"urls": urls, "images": images}},
        }
        return _finalize_probe(probe, platform)
    return None


def _parse_meta_tags(html_text: str) -> dict:
    out: dict[str, str] = {}
    for tag in re.findall(r"<meta\b[^>]*>", html_text or "", flags=re.I):
        attrs = {}
        for m in re.finditer(r'([\w:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', tag):
            attrs[m.group(1).lower()] = html_lib.unescape(m.group(2) or m.group(3) or m.group(4) or "")
        key = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or "").lower()
        content = attrs.get("content") or ""
        if key and content and key not in out:
            out[key] = content.strip()
    m = re.search(r"<title[^>]*>(.*?)</title>", html_text or "", flags=re.I | re.S)
    if m:
        out.setdefault("title", html_lib.unescape(re.sub(r"\s+", " ", m.group(1))).strip())
    return out


def _probe_meta(url: str, settings: dict, platform: str) -> dict | None:
    try:
        resp = fetch_html(url, ua=UA_DESKTOP, cookies_path=config.cookies_path(), proxy=settings.get("proxy") or "", timeout=10)
    except AppError:
        return None
    html_text = resp.get("text") or ""
    meta = _parse_meta_tags(html_text)
    title = meta.get("og:title") or meta.get("twitter:title") or meta.get("title") or ""
    desc = meta.get("og:description") or meta.get("twitter:description") or meta.get("description") or ""
    images: list[str] = []
    for key in ("og:image", "og:image:secure_url", "twitter:image", "twitter:image:src"):
        v = meta.get(key)
        if v and v.startswith("http") and v not in images:
            images.append(v)
    videos: list[str] = []
    for key in ("og:video", "og:video:url", "og:video:secure_url", "twitter:player:stream"):
        v = meta.get(key)
        if v and v.startswith("http") and v not in videos:
            videos.append(v)
    if not (title or desc or images or videos):
        return None
    has_video = bool(videos)
    image_count = len(images) if images else None
    has_photos = bool(images)
    probe = {
        "url": url,
        "resolved_url": resp.get("url") or url,
        "title": one_line(title, 90) or title_from_text(desc, fallback="网页作品"),
        "description": clean_text(desc) or clean_text(title),
        "author_name": meta.get("author") or meta.get("og:site_name") or "",
        "author_handle": "",
        "cover_remote": images[0] if images else "",
        "_cover_remote": images[0] if images else "",
        "_cover_candidates": list(images),
        "duration": 0,
        "timestamp": 0,
        "stats": {},
        "tags": [],
        "has_video": has_video,
        "has_photos": has_photos,
        "has_audio": has_video,
        "photo_supported": has_photos or platform in PHOTO_GDL_PLATFORMS,
        "image_count": image_count,
        "qualities": _qualities(1080) if has_video else _qualities(0),
        "has_subtitles": False,
        "source": "page-meta",
        "warning": "通用页面模式：只读取页面公开的标题、简介与媒体直链，成功率取决于站点。",
        "extractor": "page meta",
        "_media": {"meta": {"images": images, "videos": videos}},
    }
    return _finalize_probe(probe, platform)


def probe_url(url: str, settings: dict) -> dict:
    """Probe one URL and return an internal probe dict (contains _media)."""
    url = (url or "").strip()
    if not url:
        raise AppError("NO_URL", "没有可解析的链接")
    platform = detect_platform(url)
    if platform == "douyin":
        return _probe_douyin(url, settings)
    if platform == "xiaohongshu":
        return _probe_xhs(url, settings)
    if platform == "doubao":
        return _probe_doubao(url, settings)
    if platform == "wechat_channels":
        p = _probe_bugpk(url, platform, settings)
        if p:
            return p
        raise AppError(
            "ENGINE", "视频号解析服务暂时没有返回结果",
            "免费解析接口可能临时不可用，请稍后再试，或改用公开的视频号分享链接。",
        )

    is_opus = platform == "bilibili" and bool(re.search(r"/(opus|read)/", url))
    gerr = ""
    if is_opus:
        items, gerr, grc = _gallery_dump_raw(url, settings)
        gp = _build_from_gallery(items, url, platform)
        if gp:
            return gp

    info, yerr, yrc = _probe_ytdlp_raw(url, settings)
    yt_probe = _build_from_ytdlp(info, url, platform, settings) if info else None
    if yt_probe and (yt_probe.get("has_video") or yt_probe.get("has_audio")):
        return yt_probe

    photo_platform = platform in PHOTO_GDL_PLATFORMS
    if (photo_platform or is_opus or (yt_probe and not yt_probe.get("has_video"))) and not is_opus:
        items, gerr, grc = _gallery_dump_raw(url, settings)
        gp = _build_from_gallery(items, url, platform)
        if gp:
            return gp

    if platform in ("kuaishou", "weibo"):
        bp = _probe_bugpk(url, platform, settings)
        if bp:
            return bp

    # If every primary engine failed because the network cannot reach the site,
    # a separate page fetch will just time out again. Skip it for known platforms.
    y_code = classify_engine_error(yerr).code if yerr and not info else ""
    g_code = classify_engine_error(gerr).code if gerr else ""
    network_dead = y_code == "NETWORK" and (not gerr or g_code == "NETWORK")
    known_video_site = platform in ("x", "instagram", "youtube", "tiktok")
    mp = None if (network_dead and known_video_site) else _probe_meta(url, settings, platform)
    if mp:
        if mp.get("has_video") or mp.get("has_photos"):
            return mp
        # A metadata-only fallback is useful for ordinary article pages, but not for
        # known video/social platforms or for error/captcha pages.
        probe_title = (mp.get("title") or "") + " " + (mp.get("description") or "")
        errorish = bool(re.search(
            r"出错啦|页面不存在|页面走丢|not found|page not found|error 404|captcha|验证码|安全验证|访问受限|just a moment",
            probe_title, re.I,
        ))
        if platform == "generic" and not errorish and (len(mp.get("description") or "") >= 12 or len(mp.get("title") or "") >= 8):
            return mp
    if yt_probe:
        if platform in ("x", "instagram", "youtube", "tiktok") and not (yt_probe.get("has_video") or yt_probe.get("has_audio")):
            # Don't return a metadata-only probe for known video-first sites when extraction failed.
            pass
        else:
            return yt_probe
    if info:
        # A metadata-only answer from yt-dlp for a photo post is better than nothing.
        if yt_probe and (yt_probe.get("has_photos") or yt_probe.get("has_video") or yt_probe.get("has_audio")):
            return yt_probe
    err = yerr or gerr or "no extractor returned media"
    err_obj = classify_engine_error(err, platform, "yt-dlp")
    if platform in ("x", "instagram") and err_obj.code == "NO_MEDIA":
        raise AppError(
            "NEED_LOGIN",
            f"没有读到 {platform_info(platform)['name']} 的图片或视频，通常需要登录态",
            "在设置里导入含对应平台域名的 cookies.txt 后再试；如果是纯文字帖，则没有可提取的媒体。",
            err_obj.detail,
        )
    raise err_obj


# ---------------------------------------------------------------------------
# ffprobe, direct downloads and media operations (used by the runner)
# ---------------------------------------------------------------------------

def ffprobe_info(path: str | Path) -> dict:
    fp = config.ffprobe_path()
    if not fp:
        raise AppError("ENGINE", "缺少 ffprobe，无法校验媒体文件", hint="请使用完整发布包。")
    rc, out, err = _run_simple(
        [str(fp), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        timeout=45,
    )
    if rc != 0:
        raise AppError("INVALID_MEDIA", "下载到的文件不是有效的媒体文件", hint="链接可能已过期，重新解析后再试。", detail=err)
    try:
        data = json.loads(out)
    except Exception as exc:
        raise AppError("INVALID_MEDIA", "媒体校验失败", detail=str(exc)) from exc
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    v = next((s for s in streams if s.get("codec_type") == "video" and int(s.get("width") or 0) > 0), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    try:
        duration = float(fmt.get("duration") or (v or a or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    try:
        size = int(fmt.get("size") or os.path.getsize(path))
    except (TypeError, ValueError, OSError):
        size = 0
    return {
        "width": int(v.get("width") or 0) if v else 0,
        "height": int(v.get("height") or 0) if v else 0,
        "duration": round(duration, 2),
        "size": size,
        "vcodec": (v or {}).get("codec_name") or "",
        "acodec": (a or {}).get("codec_name") or "",
        "has_video": bool(v),
        "has_audio": bool(a),
    }


def ensure_h264_compatible(path: Path, info: dict, ctx) -> tuple[Path, dict]:
    """Transcode non-H.264 output to a broadly playable H.264/AAC MP4.

    The primary format selector already prefers AVC. This is the safety net for
    sites that only publish AV1 / HEVC / VP9 (or direct URLs in those codecs):
    instead of handing the user a file many players cannot open, transcode it
    locally with FFmpeg. If FFmpeg fails we keep the original valid file and log
    the problem rather than losing the completed download.
    """
    if (info.get("vcodec") or "").lower() in ("h264", "avc1"):
        return path, info
    ff = config.ffmpeg_path()
    if not ff:
        try:
            ctx.log("视频不是 H.264，且未找到 FFmpeg，无法自动转码")
        except Exception:
            pass
        return path, info
    old_codec = info.get("vcodec") or "未知编码"
    try:
        ctx.log(f"源视频编码为 {old_codec}，正在转码为 H.264 以提高播放器兼容性")
        ctx.report(0.9, "正在转码为兼容性更好的 H.264 MP4…")
    except Exception:
        pass
    out = unique_path(path.with_name(f"{path.stem} [H.264].mp4"))
    cmd = [
        str(ff), "-y", "-hide_banner", "-loglevel", "error", "-i", str(path),
        "-map", "0:v:0", "-map", "0:a:0?", "-sn", "-dn",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", "-max_muxing_queue_size", "2048", str(out),
    ]
    try:
        rc, tail = ctx.run_stream(cmd)
    except Exception as exc:
        rc, tail = 1, str(exc)
    if rc != 0 or not out.is_file() or out.stat().st_size < 1000:
        try:
            out.unlink(missing_ok=True)
        except OSError:
            pass
        try:
            ctx.log(f"H.264 转码失败，已保留原始下载文件：{tail[-240:]}")
        except Exception:
            pass
        return path, info
    try:
        new_info = ffprobe_info(out)
    except AppError:
        try:
            out.unlink(missing_ok=True)
        except OSError:
            pass
        return path, info
    if not new_info.get("has_video") or (new_info.get("vcodec") or "").lower() != "h264":
        try:
            out.unlink(missing_ok=True)
        except OSError:
            pass
        return path, info
    new_info["transcoded"] = True
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    try:
        ctx.log(f"转码完成：{old_codec} → H.264")
    except Exception:
        pass
    return out, new_info


def _direct_video(
    urls: list[str],
    dest_dir: Path,
    title: str,
    ctx,
    headers: dict,
) -> tuple[Path, dict]:
    if not urls:
        raise AppError("DOWNLOAD", "没有可用的视频直链", hint="重新解析链接后再试。")
    dest_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    for i, u in enumerate(urls[:8]):
        ctx.check_cancel()
        ctx.report(0.03 + i * 0.01, "正在连接视频直链…")
        cand = dest_dir / f"_candidate_{i}.mp4"

        def on_progress(downloaded: int, total: int | None, attempt=i) -> None:
            base = 0.04 + attempt * 0.01
            if total:
                frac = base + min(0.84, 0.82 * downloaded / total)
                ctx.report(frac, f"正在下载视频… {min(100, int(downloaded * 100 / total))}%")
            else:
                ctx.report(min(0.85, base + 0.25), "正在下载视频…")

        try:
            res = ctx.download(u, cand, headers=headers, on_progress=on_progress)
        except AppError as exc:
            errors.append(exc.message)
            try:
                cand.unlink(missing_ok=True)
            except OSError:
                pass
            continue
        try:
            info = ffprobe_info(cand)
        except AppError:
            info = {}
        if not info.get("has_video"):
            errors.append("返回内容不是视频")
            try:
                cand.unlink(missing_ok=True)
            except OSError:
                pass
            continue
        ext = _video_ext_from_ctype(res.get("content_type") or "") or ".mp4"
        final = unique_path(dest_dir / f"{safe_filename(title, 62)}{ext}")
        os.replace(cand, final)
        return ensure_h264_compatible(final, info, ctx)
    raise AppError(
        "DOWNLOAD", "视频直链下载失败",
        hint="直链可能已过期，重新复制分享链接解析后再试。",
        detail="; ".join(errors[-3:]),
    )


def download_douyin_video(probe: dict, options: dict, dest_dir: Path, ctx) -> tuple[Path, dict]:
    media = ((probe.get("_media") or {}).get("douyin") or {})
    if media.get("kind") != "video":
        raise StepSkipped("这个作品没有视频")
    uri = media.get("video_uri") or ""
    req_h = _quality_height(options)
    max_h = int(media.get("height") or 0) or 1080
    target = req_h or max_h
    if req_h and req_h > max_h:
        target = max_h
    if target >= 1080:
        ratios = ["1080p", "720p"]
    elif target >= 720:
        ratios = ["720p", "1080p"]
    elif target >= 540:
        ratios = ["540p", "720p"]
    else:
        ratios = ["360p", "540p"]
    urls: list[str] = []
    if uri and not uri.startswith("http"):
        for ratio in ratios:
            for host in ("https://aweme.snssdk.com/aweme/v1/play/", "https://www.iesdouyin.com/aweme/v1/play/"):
                u = f"{host}?video_id={quote(uri, safe='')}&ratio={ratio}&line=0"
                if u not in urls:
                    urls.append(u)
        for u in media.get("play_urls") or []:
            if u not in urls:
                urls.append(u)
    headers = {"User-Agent": UA_MOBILE, "Referer": "https://www.douyin.com/"}
    return _direct_video(urls, dest_dir, probe.get("title") or "抖音视频", ctx, headers)


def download_xhs_video(probe: dict, options: dict, dest_dir: Path, ctx) -> tuple[Path, dict]:
    media = ((probe.get("_media") or {}).get("xhs") or {})
    if media.get("kind") != "video":
        raise StepSkipped("这条笔记没有视频")
    headers = {"User-Agent": UA_DESKTOP, "Referer": "https://www.xiaohongshu.com/"}
    urls = list(media.get("video_urls") or [])
    if not urls:
        raise AppError(
            "NEED_LOGIN", "没有读取到小红书视频直链",
            "重新复制最新的分享链接；如果仍失败，在设置里导入含 xiaohongshu.com 的 cookies.txt。",
        )
    return _direct_video(urls, dest_dir, probe.get("title") or "小红书视频", ctx, headers)


def download_bugpk_video(probe: dict, options: dict, dest_dir: Path, ctx) -> tuple[Path, dict]:
    urls = list((((probe.get("_media") or {}).get("bugpk") or {}).get("urls")) or [])
    headers = {
        "User-Agent": UA_WECHAT if probe.get("platform") == "wechat_channels" else UA_MOBILE,
        "Referer": referer_for(probe.get("url") or ""),
    }
    return _direct_video(urls, dest_dir, probe.get("title") or "视频", ctx, headers)


def download_meta_video(probe: dict, options: dict, dest_dir: Path, ctx) -> tuple[Path, dict]:
    urls = list((((probe.get("_media") or {}).get("meta") or {}).get("videos")) or [])
    headers = {"User-Agent": UA_DESKTOP, "Referer": probe.get("resolved_url") or probe.get("url") or ""}
    return _direct_video(urls, dest_dir, probe.get("title") or "视频", ctx, headers)


def download_video_ytdlp(probe: dict, options: dict, dest_dir: Path, ctx) -> tuple[Path, dict]:
    settings = ctx.settings
    base = _ytdlp_base(settings)
    dest_dir.mkdir(parents=True, exist_ok=True)
    h = _quality_height(options)
    selector = _video_format_selector(h)
    ff = config.ffmpeg_path()
    cmd = base + [
        "--newline", "--no-playlist", "--playlist-items", "1",
        "--retries", "8", "--fragment-retries", "8",
        "-f", selector, "--merge-output-format", "mp4",
        "-P", str(dest_dir), "-o", "%(title).65B [%(id)s].%(ext)s",
        "--print", "after_move:@@FILE@@%(filepath)s",
        "--progress-template",
        "download:@@PROGRESS@@%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
    ]
    if ff:
        cmd += ["--ffmpeg-location", str(ff.parent)]
    cmd += _ytdlp_probe_extra(probe)
    url = probe.get("resolved_url") or probe.get("url")
    # resolved_url may carry expired tokens for some sites; prefer the original URL when it is
    # not a canonical redirect supplied by the platform.
    url = probe.get("url") if probe.get("platform") in ("douyin", "xiaohongshu") and probe.get("url") else url
    cmd.append(url)
    printed: list[str] = []

    def on_line(line: str) -> None:
        if line.startswith("@@PROGRESS@@"):
            parts = line[len("@@PROGRESS@@"):].split("|")
            pct = 0.0
            if parts:
                m = re.search(r"[\d.]+", parts[0])
                if m:
                    pct = max(0.0, min(100.0, float(m.group(0))))
            speed = parts[1].strip() if len(parts) > 1 else ""
            eta = parts[2].strip() if len(parts) > 2 and parts[2].strip() not in ("NA", "N/A") else ""
            detail = " · ".join(x for x in (speed, (f"剩余 {eta}" if eta else "")) if x and x != "Unknown")
            ctx.report(pct / 100.0, detail or "正在下载视频…")
        elif line.startswith("@@FILE@@"):
            printed.append(line[len("@@FILE@@"):].strip())

    rc, tail = ctx.run_stream(cmd, on_line=on_line)
    files: list[Path] = []
    for p in printed:
        pp = Path(p)
        if pp.is_file() and pp.stat().st_size > 0:
            files.append(pp)
    if not files:
        media = [p for p in dest_dir.iterdir() if p.is_file() and _ext_lower(p) in VIDEO_EXTS and p.stat().st_size > 0]
        media.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        files = media[:1]
    if not files:
        raise classify_engine_error(tail, probe.get("platform"), "yt-dlp")
    path = files[0]
    info = ffprobe_info(path)
    if not info.get("has_video"):
        raise AppError("INVALID_MEDIA", "下载到的文件里没有视频画面", hint="可能选到了仅音频格式，请重试。")
    return ensure_h264_compatible(path, info, ctx)


def download_audio_ytdlp(probe: dict, audio_format: str, dest_dir: Path, ctx) -> Path:
    settings = ctx.settings
    base = _ytdlp_base(settings)
    fmt = "m4a" if str(audio_format).lower() == "m4a" else "mp3"
    dest_dir.mkdir(parents=True, exist_ok=True)
    ff = config.ffmpeg_path()
    cmd = base + [
        "--newline", "--no-playlist", "--playlist-items", "1",
        "--retries", "8", "--fragment-retries", "8",
        "-f", "ba/b", "-x", "--audio-format", fmt, "--audio-quality", "0",
        "-P", str(dest_dir), "-o", "音频 - %(title).55B [%(id)s].%(ext)s",
        "--print", "after_move:@@FILE@@%(filepath)s",
        "--progress-template",
        "download:@@PROGRESS@@%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
    ]
    if ff:
        cmd += ["--ffmpeg-location", str(ff.parent)]
    cmd += _ytdlp_probe_extra(probe)
    cmd.append(probe.get("resolved_url") or probe.get("url"))
    printed: list[str] = []

    def on_line(line: str) -> None:
        if line.startswith("@@PROGRESS@@"):
            parts = line[len("@@PROGRESS@@"):].split("|")
            pct = 0.0
            if parts:
                m = re.search(r"[\d.]+", parts[0])
                if m:
                    pct = max(0.0, min(100.0, float(m.group(0))))
            speed = parts[1].strip() if len(parts) > 1 else ""
            detail = speed if speed and speed != "Unknown" else "正在下载并转换音频…"
            ctx.report(pct / 100.0, detail)
        elif line.startswith("@@FILE@@"):
            printed.append(line[len("@@FILE@@"):].strip())

    rc, tail = ctx.run_stream(cmd, on_line=on_line)
    files: list[Path] = []
    for p in printed:
        pp = Path(p)
        if pp.is_file() and pp.stat().st_size > 0:
            files.append(pp)
    if not files:
        media = [p for p in dest_dir.iterdir() if p.is_file() and _ext_lower(p) in AUDIO_EXTS and p.stat().st_size > 0]
        media.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        files = media[:1]
    if not files:
        raise classify_engine_error(tail, probe.get("platform"), "yt-dlp")
    return files[0]


def _image_content_ok(path: Path, ctype: str, url: str) -> bool:
    try:
        size = path.stat().st_size
        if size < 400:
            return False
        head = path.read_bytes()[:24]
    except OSError:
        return False
    magic = _image_magic(head)
    if magic:
        return True
    ctype = (ctype or "").lower()
    if ctype.startswith("text/") or "json" in ctype or "html" in ctype:
        return False
    if ctype.startswith("image/"):
        return True
    if ctype in ("application/octet-stream", "") and _image_ext_from_url(url):
        return True
    return False


def cover_urls_for(probe: dict) -> list[str]:
    """Return ordered candidate URLs for the video cover image."""
    raw = list(probe.get("_cover_candidates") or [])
    if probe.get("_cover_remote"):
        raw.append(probe.get("_cover_remote"))
    out: list[str] = []
    for u in raw:
        if not isinstance(u, str):
            continue
        u = u.strip()
        if u.startswith("//"):
            u = "https:" + u
        if u.startswith(("http://", "https://")) and u not in out:
            out.append(u)
    return out[:8]


def download_cover(probe: dict, dest_dir: Path, ctx) -> Path:
    """Download the original video cover (with candidate-URL fallback)."""
    urls = cover_urls_for(probe)
    if not urls:
        raise StepSkipped("这个作品没有可提取的封面")
    dest_dir.mkdir(parents=True, exist_ok=True)
    source = probe.get("source") or ""
    ref = probe.get("_ref") or referer_for(probe.get("url") or "") or ""
    ua = UA_DESKTOP
    if source == "douyin-ssr":
        ua = UA_MOBILE
        ref = "https://www.douyin.com/"
    elif source == "xhs-ssr":
        ua = UA_DESKTOP
        ref = "https://www.xiaohongshu.com/"
    elif source == "bugpk":
        ua = UA_WECHAT
        ref = probe.get("resolved_url") or ref
    elif source == "page-meta":
        ua = UA_DESKTOP
        ref = probe.get("resolved_url") or ref
    headers = {"User-Agent": ua}
    if ref:
        headers["Referer"] = ref
    errors: list[str] = []
    ctx.report(0.05, "正在下载视频封面…")
    for i, u in enumerate(urls):
        ctx.check_cancel()
        cand = dest_dir / f"_cover_{i}.part"

        def on_prog(downloaded: int, total_bytes: int | None) -> None:
            if total_bytes:
                ctx.report(0.08 + 0.82 * min(1.0, downloaded / total_bytes), "正在下载视频封面…")
            else:
                ctx.report(0.35, "正在下载视频封面…")

        try:
            res = ctx.download(u, cand, headers=headers, on_progress=on_prog)
        except AppError as exc:
            errors.append(exc.message)
            try:
                cand.unlink(missing_ok=True)
            except OSError:
                pass
            continue
        ctype = res.get("content_type") or ""
        if not _image_content_ok(cand, ctype, u):
            errors.append("返回内容不是图片")
            try:
                cand.unlink(missing_ok=True)
            except OSError:
                pass
            continue
        ext = _image_ext_from_ctype(ctype) or _image_ext_from_url(u) or ".jpg"
        final = unique_path(dest_dir / f"video_cover{ext}")
        try:
            os.replace(cand, final)
            return final
        except OSError:
            errors.append("保存封面失败")
    raise AppError(
        "COVER", "视频封面下载失败",
        hint="封面地址可能已过期，重新解析链接后再试。",
        detail="; ".join(errors[-3:]),
    )


def download_images_direct(
    image_lists: list[list[str]],
    dest_dir: Path,
    ctx,
    *,
    headers: dict,
    prefix: str = "photo",
    start_fraction: float = 0.0,
    end_fraction: float = 1.0,
    label: str = "正在下载图片",
) -> list[Path]:
    if not image_lists:
        return []
    dest_dir.mkdir(parents=True, exist_ok=True)
    total = len(image_lists)
    saved: list[Path] = []
    errors: list[str] = []
    for idx, urls in enumerate(image_lists, 1):
        ctx.check_cancel()
        ok = False
        for j, u in enumerate(list(urls)[:4]):
            cand = dest_dir / f"_{prefix}_{idx:02d}_{j}.part"
            frac_base = start_fraction + (end_fraction - start_fraction) * (idx - 1) / total
            frac_span = (end_fraction - start_fraction) / total

            def on_prog(downloaded: int, total_bytes: int | None, fb=frac_base, fs=frac_span, ix=idx) -> None:
                if total_bytes:
                    ctx.report(fb + fs * min(1.0, downloaded / total_bytes), f"{label} {ix}/{total}")
                else:
                    ctx.report(fb + fs * 0.5, f"{label} {ix}/{total}")

            try:
                res = ctx.download(u, cand, headers=headers, on_progress=on_prog)
            except AppError as exc:
                errors.append(exc.message)
                try:
                    cand.unlink(missing_ok=True)
                except OSError:
                    pass
                continue
            ctype = res.get("content_type") or ""
            if not _image_content_ok(cand, ctype, u):
                errors.append("返回内容不是图片")
                try:
                    cand.unlink(missing_ok=True)
                except OSError:
                    pass
                continue
            ext = _image_ext_from_ctype(ctype) or _image_ext_from_url(u) or ".jpg"
            final = dest_dir / f"{prefix}_{idx:02d}{ext}"
            try:
                os.replace(cand, final)
                saved.append(final)
                ok = True
            except OSError:
                errors.append("保存图片失败")
            if ok:
                break
        if not ok:
            ctx.log(f"图片 {idx}/{total} 下载失败：{errors[-1] if errors else '未知原因'}")
    if not saved:
        raise AppError(
            "PHOTOS", "图片下载失败",
            hint="图片直链可能已过期，重新复制分享链接解析后再试。",
            detail="; ".join(errors[-3:]),
        )
    return saved


def download_photos_gallery(probe: dict, dest_dir: Path, ctx) -> list[Path]:
    base = _gallery_base(ctx.settings)
    dest_dir.mkdir(parents=True, exist_ok=True)
    url = probe.get("url") or probe.get("resolved_url")
    cmd = base + [
        "-D", str(dest_dir), "-f", "{num:03d}_{filename}.{extension}",
        "--filter", "extension.lower() in ('jpg','jpeg','png','webp','gif','bmp','avif','heic','heif')",
        url,
    ]

    def on_line(line: str) -> None:
        low = line.lower()
        if "[download]" in low or "downloading" in low:
            ctx.report(0.65, "正在下载图片…")
        elif "http error" in low or "error" in low:
            ctx.report(0.3, "图片引擎正在处理…")

    rc, tail = ctx.run_stream(cmd, on_line=on_line)
    files = [
        p for p in dest_dir.iterdir()
        if p.is_file() and _ext_lower(p) in IMAGE_EXTS and p.stat().st_size > 0
    ]
    files.sort(key=lambda p: p.name.lower())
    if files:
        return files
    if rc != 0:
        raise classify_engine_error(tail, probe.get("platform"), "gallery-dl")
    return []


def extract_audio_ffmpeg(video_path: Path, out_path: Path, fmt: str, ctx) -> Path:
    ff = config.ffmpeg_path()
    if not ff:
        raise AppError("ENGINE", "缺少 ffmpeg，无法分离音频")
    fmt = "m4a" if str(fmt).lower() == "m4a" else "mp3"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(ff), "-y", "-hide_banner", "-loglevel", "error", "-i", str(video_path), "-vn", "-map", "0:a:0"]
    if fmt == "mp3":
        cmd += ["-c:a", "libmp3lame", "-b:a", "192k"]
    else:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
    cmd.append(str(out_path))
    rc, tail = ctx.run_stream(cmd)
    if rc != 0 or not out_path.is_file() or out_path.stat().st_size < 800:
        raise AppError(
            "AUDIO", "音频分离失败",
            hint="视频可能没有音轨；可以尝试取消勾选视频，只勾选音频后重新提取。",
            detail=tail,
        )
    return out_path


def download_subtitles(probe: dict, dest_dir: Path, ctx) -> list[Path]:
    base = _ytdlp_base(ctx.settings)
    dest_dir.mkdir(parents=True, exist_ok=True)
    ff = config.ffmpeg_path()
    cmd = base + [
        "--skip-download", "--write-subs", "--write-auto-subs",
        "--sub-langs", "zh-Hans,zh-Hant,zh-CN,zh-TW,zh,en,en-US,en-GB,en-orig",
        "--sub-format", "srt/vtt/best", "--convert-subs", "srt",
        "-P", str(dest_dir), "-o", "字幕 [%(id)s].%(ext)s",
    ]
    if ff:
        cmd += ["--ffmpeg-location", str(ff.parent)]
    cmd += _ytdlp_probe_extra(probe)
    cmd.append(probe.get("url") or probe.get("resolved_url"))
    rc, tail = ctx.run_stream(cmd)
    files = [
        p for p in dest_dir.iterdir()
        if p.is_file() and _ext_lower(p) in SUB_EXTS and p.stat().st_size > 0
    ]
    files.sort(key=lambda p: p.name.lower())
    if not files and rc != 0:
        raise classify_engine_error(tail, probe.get("platform"), "yt-dlp")
    return files


def _fmt_stat(stats: dict) -> str:
    labels = [("views", "播放"), ("likes", "点赞"), ("comments", "评论"), ("collects", "收藏"), ("shares", "分享")]
    parts = [f"{label} {stats[key]}" for key, label in labels if key in stats and stats[key]]
    return " · ".join(parts)


def write_caption(probe: dict, dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / "文案.txt"
    ts = probe.get("timestamp")
    pub = ""
    if isinstance(ts, (int, float)) and ts > 0:
        try:
            pub = datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
        except (OverflowError, OSError, ValueError):
            pub = ""
    author = probe.get("author_name") or "未知作者"
    handle = probe.get("author_handle") or ""
    if handle and str(handle).lower().lstrip("@") not in str(author).lower():
        author_line = f"{author}（{handle}）"
    else:
        author_line = str(author)
    tags = probe.get("tags") or []
    desc = probe.get("description") or "（作品未提供文字简介）"
    lines = [
        "【标题】",
        str(probe.get("title") or "未命名作品"),
        "",
        "【作者】",
        author_line,
        "",
        "【平台】",
        str(probe.get("platform_name") or probe.get("platform") or ""),
        "",
        "【原链接】",
        str(probe.get("url") or ""),
        "",
    ]
    if pub:
        lines += ["【发布时间】", pub, ""]
    lines += ["【作品文案】", str(desc), ""]
    if tags:
        lines += ["【话题标签】", " ".join("#" + str(t).lstrip("#") for t in tags), ""]
    stat_line = _fmt_stat(probe.get("stats") or {})
    if stat_line:
        lines += ["【数据】", stat_line, ""]
    lines += ["——", "由「拾取 LinkPick」在本机提取"]
    with open(path, "w", encoding="utf-8-sig", newline="\n") as fh:
        fh.write("\n".join(lines))
    return path


def build_audio_output(audio_dir: Path, title: str, fmt: str) -> Path:
    audio_dir.mkdir(parents=True, exist_ok=True)
    return unique_path(audio_dir / f"音频 - {safe_filename(title, 52)}.{fmt}")
