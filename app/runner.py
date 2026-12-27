from __future__ import annotations

import codecs
import os
import re
import shutil
import subprocess
import threading
import time
import traceback
from collections import deque
from pathlib import Path

from . import config, extract
from .extract import PHOTO_GDL_PLATFORMS, StepSkipped
from .httpkit import AppError, JobCancelled, UA_DESKTOP, UA_MOBILE, UA_WECHAT, scrub_text

STEP_LABELS = {"video": "视频", "cover": "封面", "photos": "图片", "audio": "音频", "caption": "文案"}
STEP_ORDER = ["video", "cover", "photos", "audio", "caption"]
BASE_WEIGHTS = {"video": 50, "cover": 7, "photos": 24, "audio": 14, "caption": 5}

MIME_BY_EXT = {
    "mp4": "video/mp4", "webm": "video/webm", "mov": "video/quicktime", "mkv": "video/x-matroska",
    "mp3": "audio/mpeg", "m4a": "audio/mp4", "aac": "audio/aac", "opus": "audio/ogg",
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp",
    "gif": "image/gif", "bmp": "image/bmp", "avif": "image/avif", "heic": "image/heic",
    "srt": "application/x-subrip", "vtt": "text/vtt", "ass": "text/plain", "txt": "text/plain; charset=utf-8",
}


class JobContext:
    """Per-job execution context. One instance is shared by the worker and the cancel API."""

    def __init__(self, job_id: str, cancel_event: threading.Event, settings: dict):
        self.job_id = job_id
        self.cancel_event = cancel_event
        self.settings = settings
        self._proc = None
        self._proc_lock = threading.Lock()
        self.on_report = None
        self.on_log = None

    # -- cancellation / process tracking ---------------------------------
    def check_cancel(self) -> None:
        if self.cancel_event.is_set():
            raise JobCancelled()

    def _register_proc(self, proc) -> None:
        with self._proc_lock:
            self._proc = proc

    def kill_proc(self) -> None:
        with self._proc_lock:
            proc = self._proc
        if proc is None:
            return
        try:
            if proc.poll() is None:
                if config.IS_WINDOWS:
                    subprocess.run(
                        ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                        capture_output=True, timeout=12, creationflags=config.CREATE_NO_WINDOW,
                    )
                else:
                    proc.kill()
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def cancel(self) -> None:
        self.cancel_event.set()
        self.kill_proc()

    # -- reporting --------------------------------------------------------
    def report(self, fraction: float | None, detail: str = "") -> None:
        if self.on_report:
            self.on_report(fraction, detail)

    def log(self, text: str) -> None:
        if self.on_log:
            self.on_log(text)

    def _merge_logs(self) -> None:
        return None

    # -- downloads / child processes --------------------------------------
    def download(self, url: str, dest: Path, headers: dict | None = None, on_progress=None, **kwargs) -> dict:
        self.check_cancel()
        from .httpkit import download_file

        return download_file(
            url, dest, headers=headers, ua=UA_DESKTOP,
            cookies_path=config.cookies_path(), proxy=self.settings.get("proxy") or "",
            on_progress=on_progress, cancel_event=self.cancel_event, **kwargs,
        )

    def run_stream(self, cmd: list[str], on_line=None) -> tuple[int, str]:
        self.check_cancel()
        cmd = [str(x) for x in cmd]
        try:
            proc = subprocess.Popen(
                cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                env=config.CHILD_ENV, creationflags=config.CREATE_NO_WINDOW, bufsize=0,
            )
        except OSError as exc:
            raise AppError("ENGINE", "无法启动提取引擎", hint="请检查程序目录是否完整。", detail=str(exc)) from exc
        self._register_proc(proc)
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        buf = ""
        tail: deque[str] = deque(maxlen=80)

        def emit(text: str) -> None:
            for line in re.split(r"[\r\n]+", text):
                line = line.strip()
                if not line:
                    continue
                tail.append(line)
                if on_line:
                    try:
                        on_line(line)
                    except JobCancelled:
                        raise
                    except Exception:
                        pass

        try:
            while True:
                if self.cancel_event.is_set():
                    self.kill_proc()
                    break
                chunk = proc.stdout.read(4096) if proc.stdout else b""
                if not chunk:
                    break
                buf += decoder.decode(chunk)
                parts = re.split(r"[\r\n]+", buf)
                buf = parts.pop()
                for line in parts:
                    line = line.strip()
                    if line:
                        tail.append(line)
                        if on_line:
                            on_line(line)
            rest = buf + decoder.decode(b"", final=True)
            if rest.strip():
                tail.append(rest.strip())
                if on_line:
                    on_line(rest.strip())
            rc = proc.wait()
        except BaseException:
            self.kill_proc()
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
            raise
        finally:
            self._register_proc(None)
            try:
                if proc.stdout:
                    proc.stdout.close()
            except Exception:
                pass
        if self.cancel_event.is_set():
            raise JobCancelled()
        return rc, "\n".join(tail)


class JobManager:
    def __init__(self, store):
        self.store = store
        self._lock = threading.RLock()
        self._active: dict[str, JobContext] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._recover_stale()

    def _recover_stale(self) -> None:
        for job in self.store.list_jobs(limit=200):
            if job.get("status") in ("queued", "running"):
                job["status"] = "error"
                job["error"] = {
                    "code": "INTERRUPTED",
                    "message": "上次提取被中断（应用重启或异常退出）",
                    "hint": "点击「重试」重新开始提取。",
                }
                job["progress"] = {"percent": 0, "stage": "任务已中断", "detail": ""}
                for st in job.get("steps") or []:
                    if st.get("status") == "running":
                        st["status"] = "failed"
                self.store.save_job(job)

    def start(self, job_id: str) -> None:
        with self._lock:
            if job_id in self._active:
                return
            ctx = JobContext(job_id, threading.Event(), config.load_settings())
            self._active[job_id] = ctx
            t = threading.Thread(target=self._run, args=(job_id, ctx), daemon=True, name=f"linkpick-{job_id}")
            self._threads[job_id] = t
            t.start()

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            ctx = self._active.get(job_id)
        if ctx is not None:
            ctx.cancel()
            return True
        job = self.store.get_job(job_id)
        if job and job.get("status") == "queued":
            job["status"] = "cancelled"
            job["progress"] = {"percent": job.get("progress", {}).get("percent", 0), "stage": "已取消", "detail": ""}
            job["error"] = {
                "code": "CANCELLED", "message": "任务已取消",
                "hint": "点击「重新提取」可以再来一次。",
            }
            job["finished_at"] = time.time()
            self.store.save_job(job)
            return True
        return False

    def is_active(self, job_id: str) -> bool:
        with self._lock:
            return job_id in self._active

    def _run(self, job_id: str, ctx: JobContext) -> None:
        try:
            run_job(self.store, job_id, ctx)
        except JobCancelled:
            job = self.store.get_job(job_id)
            if job:
                job["status"] = "cancelled"
                has_results = bool(job.get("results"))
                job["progress"] = {
                    "percent": job.get("progress", {}).get("percent", 0),
                    "stage": "已取消",
                    "detail": "已完成的内容仍保留在下方。" if has_results else "可以点击「重新提取」再来一次。",
                }
                job["error"] = {
                    "code": "CANCELLED", "message": "任务已取消",
                    "hint": "已完成的内容仍保留在下方；点击「重新提取」可以再来一次。" if has_results else "点击「重新提取」可以再来一次。",
                }
                job["finished_at"] = time.time()
                for st in job.get("steps") or []:
                    if st.get("status") == "running":
                        st["status"] = "skipped"
                        st["message"] = "任务已取消"
                self.store.save_job(job)
        except AppError as exc:
            job = self.store.get_job(job_id)
            if job:
                job["status"] = "error"
                job["error"] = exc.to_dict()
                job["progress"] = {"percent": job.get("progress", {}).get("percent", 0), "stage": "提取失败", "detail": exc.message}
                job["finished_at"] = time.time()
                self.store.save_job(job)
        except Exception as exc:  # pragma: no cover - defensive last resort
            job = self.store.get_job(job_id)
            detail = traceback.format_exc()[-1500:]
            if job:
                job["status"] = "error"
                job["error"] = {
                    "code": "INTERNAL",
                    "message": "提取时发生内部错误，请重试",
                    "hint": "如果反复出现，请查看程序目录下的日志或把链接反馈给开发者。",
                    "detail": scrub_text(detail, 600),
                }
                job["progress"] = {"percent": job.get("progress", {}).get("percent", 0), "stage": "提取失败", "detail": ""}
                job["finished_at"] = time.time()
                self.store.save_job(job)
        finally:
            with self._lock:
                self._active.pop(job_id, None)
                self._threads.pop(job_id, None)


def _run_job(store, job_id: str, ctx: JobContext) -> None:
    job = store.get_job(job_id)
    if not job:
        return
    ctx.check_cancel()
    job_dir = store.job_dir(job_id).resolve()
    settings = dict(ctx.settings)
    now = time.time()
    job["status"] = "running"
    job["started_at"] = now
    job["finished_at"] = 0
    job["results"] = []
    job["error"] = None
    job["logs"] = []
    options = job.get("options") or {}
    types = [t for t in STEP_ORDER if t in (options.get("types") or [])]
    if not types:
        types = ["caption"]
        options["types"] = types
        job["options"] = options
    total_w = sum(BASE_WEIGHTS[t] for t in types) or 1
    weights = {t: round(BASE_WEIGHTS[t] * 100.0 / total_w, 2) for t in types}
    job["steps"] = [
        {
            "key": t, "label": STEP_LABELS[t], "status": "pending", "message": "",
            "fraction": 0.0, "weight": weights[t],
        }
        for t in types
    ]
    job["progress"] = {"percent": 0.0, "stage": "正在读取作品信息…", "detail": ""}
    last_save = [0.0]
    current = {"key": None}
    first_error: list[AppError] = []

    def step_by_key(key: str) -> dict | None:
        return next((s for s in job["steps"] if s["key"] == key), None)

    def recalc() -> float:
        pct = 0.0
        for s in job["steps"]:
            if s["status"] in ("done", "skipped", "failed"):
                pct += s["weight"]
            elif s["status"] == "running":
                pct += s["weight"] * max(0.0, min(1.0, float(s.get("fraction") or 0)))
        return round(min(100.0, pct), 1)

    def save(force: bool = False) -> None:
        t = time.time()
        if not force and t - last_save[0] < 0.28:
            return
        last_save[0] = t
        job["progress"]["percent"] = recalc()
        job["updated_at"] = t
        try:
            store.save_job(job)
        except OSError:
            pass

    def add_log(text: str) -> None:
        line = scrub_text(str(text), 500).replace("\n", " ").strip()
        if not line:
            return
        logs = job.setdefault("logs", [])
        logs.append(f"{time.strftime('%H:%M:%S')} {line}")
        if len(logs) > 80:
            del logs[:-80]

    ctx.on_log = add_log

    def on_report(fraction, detail: str = "") -> None:
        key = current["key"]
        if key:
            s = step_by_key(key)
            if s and s["status"] == "running":
                if fraction is not None:
                    s["fraction"] = max(float(s.get("fraction") or 0), max(0.0, min(1.0, float(fraction))))
        if detail:
            job["progress"]["detail"] = str(detail)[:160]
        save(False)

    ctx.on_report = on_report

    def begin(key: str) -> dict | None:
        s = step_by_key(key)
        if s is None:
            return None
        ctx.check_cancel()
        s["status"] = "running"
        s["fraction"] = 0.02
        s["message"] = ""
        current["key"] = key
        job["progress"]["stage"] = f"正在处理{STEP_LABELS[key]}…"
        job["progress"]["detail"] = ""
        save(True)
        return s

    def finish(key: str, status: str, message: str = "") -> None:
        s = step_by_key(key)
        if s is None:
            return
        s["status"] = status
        s["fraction"] = 1.0 if status in ("done", "failed") else float(s.get("fraction") or 0)
        s["message"] = message
        current["key"] = None
        job["progress"]["stage"] = f"正在处理{STEP_LABELS.get(key, '')}…" if status == "running" else job["progress"]["stage"]
        save(True)

    def add_result(category: str, path: Path, **extra) -> dict:
        resolved = Path(path).resolve()
        if job_dir not in resolved.parents:
            raise AppError("INTERNAL", "结果文件路径异常")
        if not resolved.is_file():
            raise AppError("INTERNAL", "结果文件没有成功写入")
        ext = resolved.suffix.lower().lstrip(".")
        import mimetypes

        mime = MIME_BY_EXT.get(ext) or mimetypes.guess_type(resolved.name)[0] or "application/octet-stream"
        item = {
            "category": category,
            "name": resolved.name,
            "relpath": resolved.relative_to(job_dir).as_posix(),
            "size": resolved.stat().st_size,
            "ext": ext,
            "mime": mime,
        }
        item.update({k: v for k, v in extra.items() if v is not None})
        job["results"].append(item)
        save(True)
        return item

    def skip(key: str, message: str) -> None:
        s = begin(key)
        if s is None:
            return
        finish(key, "skipped", message)

    try:
        # 1. Refresh the probe. Direct-URL platforms must be re-read because signed links expire.
        source = job.get("source") or ""
        probe = store.load_probe(job.get("probe_id") or "")
        needs_refresh = (
            probe is None
            or source in ("douyin-ssr", "xhs-ssr", "doubao-ssr", "bugpk", "page-meta")
            or not probe.get("_media")
        )
        if needs_refresh:
            probe = extract.probe_url(job.get("url") or job.get("resolved_url") or "", settings)
            if probe.get("probe_id"):
                store.save_probe(probe)
            job["capabilities"] = probe.get("capabilities") or job.get("capabilities") or {}
            if probe.get("title"):
                job["title"] = probe.get("title")
            if probe.get("_cover_remote"):
                job["cover"] = extract._image_proxy_url(probe["_cover_remote"], probe.get("_ref") or "")
            job["source"] = probe.get("source") or source
        ctx.check_cancel()
        caps = probe.get("capabilities") or {}
        job["capabilities"] = caps
        job["source"] = probe.get("source") or job.get("source") or ""
        source = job["source"]
        platform = job.get("platform") or probe.get("platform") or "generic"
        shared: dict[str, dict | None] = {"video": None}

        # 2. Video
        if step_by_key("video"):
            if not caps.get("video"):
                skip("video", "这个作品不包含可提取的视频" if not probe.get("has_photos") else "图文作品没有视频")
            else:
                begin("video")
                try:
                    dest_dir = job_dir / "video"
                    ctx.report(0.02, "正在准备视频下载…")
                    if source == "douyin-ssr":
                        path, info = extract.download_douyin_video(probe, options, dest_dir, ctx)
                    elif source == "xhs-ssr":
                        try:
                            path, info = extract.download_xhs_video(probe, options, dest_dir, ctx)
                        except AppError as direct_exc:
                            ctx.log(f"小红书直链下载失败，尝试备用引擎：{direct_exc.message}")
                            try:
                                path, info = extract.download_video_ytdlp(probe, options, dest_dir, ctx)
                            except AppError:
                                raise direct_exc
                    elif source == "bugpk":
                        path, info = extract.download_bugpk_video(probe, options, dest_dir, ctx)
                    elif source == "page-meta":
                        try:
                            path, info = extract.download_meta_video(probe, options, dest_dir, ctx)
                        except AppError as direct_exc:
                            ctx.log(f"通用页面直链失败，尝试 yt-dlp：{direct_exc.message}")
                            path, info = extract.download_video_ytdlp(probe, options, dest_dir, ctx)
                    else:
                        path, info = extract.download_video_ytdlp(probe, options, dest_dir, ctx)
                    shared["video"] = {"path": path, "info": info}
                    add_result(
                        "video", path, width=info.get("width") or 0, height=info.get("height") or 0,
                        duration=info.get("duration") or 0, vcodec=info.get("vcodec") or "", acodec=info.get("acodec") or "",
                    )
                    dims = f"{info.get('width') or '?'}×{info.get('height') or '?'}"
                    vmsg = f"{dims} · {float(info.get('duration') or 0):.1f} 秒"
                    if info.get("transcoded"):
                        vmsg += " · 已转 H.264"
                    finish("video", "done", vmsg)
                except StepSkipped as exc:
                    finish("video", "skipped", str(exc))
                except AppError as exc:
                    add_log(f"视频步骤失败：{exc.message} {exc.detail}".strip())
                    first_error.append(exc)
                    finish("video", "failed", exc.message)

        ctx.check_cancel()

        # 3. Video cover (automatic companion when video is selected)
        if step_by_key("cover"):
            if not caps.get("cover"):
                skip("cover", "这个作品没有可提取的视频封面")
            else:
                begin("cover")
                try:
                    cover_path = extract.download_cover(probe, job_dir / "cover", ctx)
                    add_result("cover", cover_path)
                    finish("cover", "done", f"已保存视频封面 · {cover_path.name}")
                except StepSkipped as exc:
                    finish("cover", "skipped", str(exc))
                except AppError as exc:
                    add_log(f"封面步骤失败：{exc.message} {exc.detail}".strip())
                    first_error.append(exc)
                    finish("cover", "failed", exc.message)

        ctx.check_cancel()

        # 3. Photos
        if step_by_key("photos"):
            if not caps.get("photos"):
                skip("photos", "这个作品不包含可提取的图片")
            else:
                begin("photos")
                try:
                    dest_dir = job_dir / "photos"
                    ctx.report(0.03, "正在准备图片下载…")
                    files: list[Path] = []
                    if source == "douyin-ssr":
                        lists = [list(x) for x in (((probe.get("_media") or {}).get("douyin") or {}).get("images") or []) if x]
                        if not lists:
                            raise StepSkipped("这个作品没有图片")
                        files = extract.download_images_direct(
                            lists, dest_dir, ctx, prefix="photo",
                            headers={"User-Agent": UA_MOBILE, "Referer": "https://www.douyin.com/"},
                            label="正在下载图片",
                        )
                    elif source == "doubao-ssr":
                        lists = [list(x) for x in (((probe.get("_media") or {}).get("doubao") or {}).get("images") or []) if x]
                        if not lists:
                            raise StepSkipped("这个豆包分享里没有生成图片")
                        files = extract.download_images_direct(
                            lists, dest_dir, ctx, prefix="doubao",
                            headers={"User-Agent": UA_DESKTOP, "Referer": "https://www.doubao.com/"},
                            label="正在下载豆包原图",
                        )
                    elif source == "xhs-ssr":
                        lists = [list(x) for x in (((probe.get("_media") or {}).get("xhs") or {}).get("images") or []) if x]
                        if not lists:
                            raise StepSkipped("这条笔记没有图片")
                        files = extract.download_images_direct(
                            lists, dest_dir, ctx, prefix="photo",
                            headers={"User-Agent": UA_DESKTOP, "Referer": "https://www.xiaohongshu.com/"},
                            label="正在下载图片",
                        )
                    elif source == "bugpk":
                        lists = [list(x) for x in (((probe.get("_media") or {}).get("bugpk") or {}).get("images") or []) if x]
                        if not lists:
                            raise StepSkipped("这个作品没有图片")
                        files = extract.download_images_direct(
                            lists, dest_dir, ctx, prefix="photo",
                            headers={"User-Agent": UA_WECHAT, "Referer": probe.get("resolved_url") or ""},
                            label="正在下载图片",
                        )
                    elif source == "page-meta":
                        meta_imgs = (((probe.get("_media") or {}).get("meta") or {}).get("images") or [])
                        lists = [[u] for u in meta_imgs if isinstance(u, str) and u]
                        if lists:
                            files = extract.download_images_direct(
                                lists, dest_dir, ctx, prefix="photo",
                                headers={"User-Agent": UA_DESKTOP, "Referer": probe.get("resolved_url") or ""},
                                label="正在下载图片",
                            )
                        elif platform in PHOTO_GDL_PLATFORMS or source == "gallery-dl":
                            files = extract.download_photos_gallery(probe, dest_dir, ctx)
                        if not files:
                            raise StepSkipped("没有发现图片（可能是纯视频作品）")
                    elif source == "gallery-dl" or platform in PHOTO_GDL_PLATFORMS:
                        files = extract.download_photos_gallery(probe, dest_dir, ctx)
                        if not files:
                            raise StepSkipped("没有发现图片（可能是纯视频作品）")
                    else:
                        raise StepSkipped("该平台没有可用的图片提取通道")
                    for i, p in enumerate(files, 1):
                        add_result("photos", p, index=i)
                    finish("photos", "done", f"已提取 {len(files)} 张图片")
                except StepSkipped as exc:
                    finish("photos", "skipped", str(exc))
                except AppError as exc:
                    add_log(f"图片步骤失败：{exc.message} {exc.detail}".strip())
                    first_error.append(exc)
                    finish("photos", "failed", exc.message)

        ctx.check_cancel()

        # 4. Audio
        if step_by_key("audio"):
            if not caps.get("audio"):
                skip("audio", "这个作品没有音频轨")
            else:
                begin("audio")
                try:
                    audio_dir = job_dir / "audio"
                    fmt = "m4a" if str(options.get("audio_format") or "").lower() == "m4a" else "mp3"
                    out_path = extract.build_audio_output(audio_dir, probe.get("title") or "音频", fmt)
                    audio_path: Path | None = None
                    last_audio_err: AppError | None = None
                    vres = shared.get("video")
                    if vres:
                        ctx.report(0.08, "正在从视频中分离音频轨…")
                        try:
                            audio_path = extract.extract_audio_ffmpeg(vres["path"], out_path, fmt, ctx)
                            ctx.report(0.9, "正在校验音频文件…")
                        except AppError as exc:
                            last_audio_err = exc
                            ctx.log(f"从视频分离音频失败，尝试独立下载：{exc.message}")
                            if source in ("douyin-ssr", "xhs-ssr", "bugpk"):
                                raise
                    if audio_path is None:
                        if source == "douyin-ssr":
                            tmp_dir = audio_dir / "_tmp_video"
                            tmp_video, _ = extract.download_douyin_video(probe, options, tmp_dir, ctx)
                            ctx.report(0.82, "视频已就绪，正在分离音频轨…")
                            audio_path = extract.extract_audio_ffmpeg(tmp_video, out_path, fmt, ctx)
                            shutil.rmtree(tmp_dir, ignore_errors=True)
                        elif source == "xhs-ssr":
                            tmp_dir = audio_dir / "_tmp_video"
                            tmp_video, _ = extract.download_xhs_video(probe, options, tmp_dir, ctx)
                            ctx.report(0.82, "视频已就绪，正在分离音频轨…")
                            audio_path = extract.extract_audio_ffmpeg(tmp_video, out_path, fmt, ctx)
                            shutil.rmtree(tmp_dir, ignore_errors=True)
                        elif source == "bugpk":
                            tmp_dir = audio_dir / "_tmp_video"
                            tmp_video, _ = extract.download_bugpk_video(probe, options, tmp_dir, ctx)
                            ctx.report(0.82, "视频已就绪，正在分离音频轨…")
                            audio_path = extract.extract_audio_ffmpeg(tmp_video, out_path, fmt, ctx)
                            shutil.rmtree(tmp_dir, ignore_errors=True)
                        elif source == "page-meta":
                            try:
                                tmp_dir = audio_dir / "_tmp_video"
                                tmp_video, _ = extract.download_meta_video(probe, options, tmp_dir, ctx)
                                ctx.report(0.82, "视频已就绪，正在分离音频轨…")
                                audio_path = extract.extract_audio_ffmpeg(tmp_video, out_path, fmt, ctx)
                                shutil.rmtree(tmp_dir, ignore_errors=True)
                            except AppError as direct_exc:
                                ctx.log(f"音频直链路线失败，尝试 yt-dlp：{direct_exc.message}")
                                audio_path = extract.download_audio_ytdlp(probe, fmt, audio_dir, ctx)
                        else:
                            ctx.report(0.05, "正在下载并转换音频…")
                            audio_path = extract.download_audio_ytdlp(probe, fmt, audio_dir, ctx)
                            ctx.report(0.92, "正在校验音频文件…")
                    info = extract.ffprobe_info(audio_path)
                    if not info.get("has_audio"):
                        raise AppError(
                            "AUDIO", "生成的文件里没有音频轨",
                            hint="该视频可能没有声音；可以取消勾选视频后重试。",
                        )
                    add_result(
                        "audio", audio_path, duration=info.get("duration") or 0,
                        acodec=info.get("acodec") or "", bitrate="192 kbps" if audio_path.suffix.lower() in (".mp3", ".m4a") else "",
                    )
                    dur_min = int(float(info.get("duration") or 0) // 60)
                    dur_sec = int(float(info.get("duration") or 0) % 60)
                    finish("audio", "done", f"{fmt.upper()} · {dur_min}:{dur_sec:02d}")
                except StepSkipped as exc:
                    finish("audio", "skipped", str(exc))
                except AppError as exc:
                    add_log(f"音频步骤失败：{exc.message} {exc.detail}".strip())
                    first_error.append(exc)
                    finish("audio", "failed", exc.message)

        ctx.check_cancel()

        # 5. Caption + subtitles
        if step_by_key("caption"):
            begin("caption")
            try:
                dest_dir = job_dir / "text"
                cap_path = extract.write_caption(probe, dest_dir)
                add_result("caption", cap_path)
                ctx.report(0.55, "文案已生成，正在检查平台字幕…")
                sub_files: list[Path] = []
                if caps.get("subtitles"):
                    try:
                        sub_files = extract.download_subtitles(probe, dest_dir, ctx)
                    except AppError as exc:
                        add_log(f"字幕下载失败（不影响文案）：{exc.message} {exc.detail[:180]}".strip())
                    except Exception as exc:
                        add_log(f"字幕下载异常（不影响文案）：{exc}")
                for sp in sub_files:
                    add_result("subtitle", sp)
                msg = "已生成文案"
                if caps.get("subtitles"):
                    msg += f" · 附带 {len(sub_files)} 份字幕" if sub_files else " · 未获取到字幕"
                finish("caption", "done", msg)
            except AppError as exc:
                add_log(f"文案步骤失败：{exc.message}")
                first_error.append(exc)
                finish("caption", "failed", exc.message)
            except Exception as exc:
                add_log(f"文案步骤异常：{exc}")
                err = AppError("CAPTION", "生成文案失败", hint="请重试；若仍失败，请重新解析链接。", detail=str(exc))
                first_error.append(err)
                finish("caption", "failed", err.message)

        # 6. Wrap up
        failed_steps = [s for s in job["steps"] if s["status"] == "failed"]
        job["finished_at"] = time.time()
        if not job["results"]:
            err = first_error[0] if first_error else AppError(
                "NO_RESULTS", "没有提取到任何内容",
                hint="换一条更完整的分享链接，或在设置里配置代理 / cookies 后重试。",
            )
            job["status"] = "error"
            job["error"] = err.to_dict()
            job["progress"] = {"percent": recalc(), "stage": "提取失败", "detail": err.message}
        elif failed_steps:
            err = first_error[0] if first_error else AppError("PARTIAL", "部分内容提取失败")
            job["status"] = "partial"
            job["error"] = {
                "code": err.code,
                "message": f"部分完成：{'、'.join(s['label'] for s in failed_steps)}没有提取成功",
                "hint": err.hint,
            }
            job["progress"] = {
                "percent": 100.0, "stage": "部分完成",
                "detail": job["progress"].get("detail") or "其余内容已保存，可以下载已完成的部分。",
            }
        else:
            job["status"] = "done"
            job["error"] = None
            job["progress"] = {"percent": 100.0, "stage": "提取完成", "detail": ""}
        save(True)
    finally:
        ctx.on_report = None


def run_job(store, job_id: str, ctx: JobContext) -> None:
    _run_job(store, job_id, ctx)
