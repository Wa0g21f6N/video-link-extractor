(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const escMap = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => escMap[c]);
  const ico = (name, cls = "") => `<svg class="ico ${cls}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;

  // ---------------------------------------------------------------- theme
  const THEME_KEY = "linkpick-theme";
  const themeMedia = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

  function storedTheme() {
    try {
      const saved = localStorage.getItem(THEME_KEY);
      return saved === "dark" || saved === "light" ? saved : null;
    } catch {
      return null;
    }
  }

  function queryTheme() {
    try {
      const q = new URLSearchParams(location.search).get("theme");
      return q === "dark" || q === "light" ? q : null;
    } catch {
      return null;
    }
  }

  function preferredTheme() {
    const forced = queryTheme();
    if (forced) return forced;
    const saved = storedTheme();
    if (saved) return saved;
    return themeMedia && themeMedia.matches ? "dark" : "light";
  }

  function applyTheme(theme) {
    const dark = theme === "dark";
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", dark ? "#12110f" : "#f5f0e6");
    const btn = $("#themeToggle");
    if (btn) {
      btn.setAttribute("aria-pressed", dark ? "true" : "false");
      btn.setAttribute("aria-label", dark ? "切换到浅色模式" : "切换到深色模式");
      btn.title = dark ? "切换到浅色模式" : "切换到深色模式";
    }
    const use = $("#themeIconUse");
    if (use) use.setAttribute("href", dark ? "#i-sun" : "#i-moon");
    try {
      if (window.chrome && window.chrome.webview && window.chrome.webview.postMessage) {
        window.chrome.webview.postMessage("linkpick-theme:" + (dark ? "dark" : "light"));
      }
    } catch {}
  }

  function setTheme(theme, persist) {
    if (persist) {
      try {
        localStorage.setItem(THEME_KEY, theme);
      } catch {}
      try {
        // A ?theme= override applies to this visit only; a manual toggle makes
        // the choice persistent, so drop the query parameter.
        const url = new URL(location.href);
        if (url.searchParams.has("theme")) {
          url.searchParams.delete("theme");
          history.replaceState(null, "", url.pathname + url.search + url.hash);
        }
      } catch {}
    }
    applyTheme(theme);
  }

  function initTheme() {
    applyTheme(preferredTheme());
    $("#themeToggle")?.addEventListener("click", () => {
      setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark", true);
    });
    if (themeMedia) {
      const onSystemChange = () => {
        if (!storedTheme() && !queryTheme()) applyTheme(themeMedia.matches ? "dark" : "light");
      };
      if (themeMedia.addEventListener) themeMedia.addEventListener("change", onSystemChange);
      else if (themeMedia.addListener) themeMedia.addListener(onSystemChange);
    }
    window.addEventListener("storage", (event) => {
      if (event.key === THEME_KEY) applyTheme(preferredTheme());
    });
  }

  // ------------------------------------------ auto cookie capture (desktop shell)
  function hasDesktopBridge() {
    try {
      return !!(window.chrome && window.chrome.webview && window.chrome.webview.postMessage);
    } catch {
      return false;
    }
  }

  function initCookieAuto() {
    const box = $("#cookieAuto");
    if (!box) return;
    if (!hasDesktopBridge()) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    const foot = $("#cookieAutoFoot");
    if (foot) foot.hidden = false;
    const toggle = $("#autoCookieBtn");
    const panel = $("#autoCookiePanel");
    toggle?.addEventListener("click", () => {
      const opening = panel ? panel.hidden : false;
      if (panel) panel.hidden = !opening;
      toggle.setAttribute("aria-expanded", opening ? "true" : "false");
    });
    panel?.addEventListener("click", (event) => {
      const btn = event.target.closest("[data-platform]");
      if (!btn) return;
      const platform = btn.getAttribute("data-platform");
      if (!platform) return;
      try {
        window.chrome.webview.postMessage("linkpick-open-cookie-login:" + platform);
        toast("已打开登录窗口，登录后点击「保存 Cookies」");
      } catch {
        toast("无法打开登录窗口", "error");
      }
    });
    $("#clearCookieLogin")?.addEventListener("click", () => {
      try {
        window.chrome.webview.postMessage("linkpick-clear-cookie-login");
      } catch {
        toast("无法清除登录缓存", "error");
      }
    });
    try {
      window.chrome.webview.addEventListener("message", async (event) => {
        const data = event.data;
        if (data === "linkpick-cookies-updated") {
          const fresh = await refreshSettings();
          if (fresh) {
            renderCookieStatus();
            toast("Cookies 已自动保存，登录态生效");
          }
        } else if (data === "linkpick-cookie-login-cleared") {
          toast("已清除自动登录缓存（cookies.txt 仍保留，可在上方移除）");
        } else if (data === "linkpick-cookie-login-clear-failed") {
          toast("清除登录缓存失败，请关闭登录窗口后重试", "error");
        }
      });
    } catch {}
  }

  const TYPE_META = {
    video: { label: "视频", icon: "video" },
    cover: { label: "封面", icon: "photo" },
    photos: { label: "图片", icon: "photo" },
    caption: { label: "文案", icon: "text" },
    audio: { label: "音频", icon: "audio" },
  };
  const TYPE_ORDER = ["video", "cover", "photos", "audio", "caption"];
  const CATEGORY_ORDER = ["video", "cover", "photos", "audio", "caption", "subtitle"];
  const STATUS_LABEL = {
    queued: "排队中",
    running: "提取中",
    done: "已完成",
    partial: "部分完成",
    error: "失败",
    cancelled: "已取消",
  };
  const SOURCE_LABEL = {
    "yt-dlp": "yt-dlp 引擎",
    "gallery-dl": "gallery-dl 图库引擎",
    "douyin-ssr": "抖音公开页直采",
    "xhs-ssr": "小红书公开页直采",
    "doubao-ssr": "豆包分享页直采",
    "bugpk": "公开解析接口",
    "page-meta": "通用页面读取",
  };
  const FILTER_EMPTY = {
    all: ["取件台还是空的", "在上面粘贴一条作品链接，解析后就能选择要取回的内容。<br>视频、图片、文案和音频，一次取回。"],
    active: ["现在没有进行中的任务", "新任务开始后会出现在这里，进度会实时更新。"],
    done: ["还没有完成的作品", "提取完成后，视频、图片、文案和音频都会收在这里。"],
    error: ["没有失败的任务，一切顺利", "如果某次解析失败，这里会列出原因和下一步建议。"],
  };

  const state = {
    probe: null,
    selected: new Set(),
    quality: "best",
    audioFormat: "mp3",
    descExpanded: false,
    jobs: [],
    jobsSig: "",
    filter: "all",
    pollTimer: null,
    polling: false,
    parsing: false,
    submitting: false,
    health: null,
    settings: null,
    pendingCookies: null,
    settingsSaving: false,
    textCache: new Map(),
    textInflight: new Map(),
    captionExpanded: new Set(),
    lightbox: { jobId: null, photos: [], index: 0 },
  };

  // --------------------------------------------------------------------- utils

  function safeColor(value) {
    return /^#[0-9a-fA-F]{3,8}$/.test(String(value || "")) ? value : "#171715";
  }

  function platformMark(item) {
    const mark = esc(item.platform_mark || item.mark || "链");
    const color = safeColor(item.platform_color || item.color);
    return `<span class="pm" style="--pm:${color}" aria-hidden="true">${mark}</span>`;
  }

  function fmtSize(n) {
    n = Number(n) || 0;
    if (n < 1024) return `${n} B`;
    if (n < 1048576) return `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`;
    if (n < 1073741824) return `${(n / 1048576).toFixed(n < 10485760 ? 2 : 1)} MB`;
    return `${(n / 1073741824).toFixed(2)} GB`;
  }

  function fmtDurClock(sec) {
    sec = Math.max(0, Math.round(Number(sec) || 0));
    if (!sec) return "0:00";
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
  }

  function fmtDur(sec) {
    sec = Math.max(0, Math.round(Number(sec) || 0));
    if (!sec) return "";
    if (sec < 60) return `${sec} 秒`;
    if (sec < 3600) return `${Math.floor(sec / 60)} 分 ${sec % 60} 秒`;
    return `${Math.floor(sec / 3600)} 小时 ${Math.floor((sec % 3600) / 60)} 分`;
  }

  function fmtCount(n) {
    n = Number(n) || 0;
    if (n >= 1e8) return `${(n / 1e8).toFixed(n >= 1e9 ? 0 : 1).replace(/\.0$/, "")} 亿`;
    if (n >= 1e4) return `${(n / 1e4).toFixed(n >= 1e5 ? 0 : 1).replace(/\.0$/, "")} 万`;
    return n.toLocaleString("zh-CN");
  }

  function fmtDate(epoch) {
    const d = new Date(Number(epoch) * 1000);
    if (!epoch || Number.isNaN(d.getTime())) return "";
    const now = new Date();
    const sameDay = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
    const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    return sameDay ? `今天 ${hm}` : `${d.getMonth() + 1}-${d.getDate()} ${hm}`;
  }

  function shortTitle(title, max = 20) {
    const t = String(title || "未命名作品").replace(/\s+/g, " ").trim();
    return t.length > max ? `${t.slice(0, max - 1)}…` : t;
  }

  function sourceLabel(source) {
    return SOURCE_LABEL[source] || "解析引擎";
  }

  function optionsSummary(options) {
    const o = options || {};
    const types = (o.types || []).map((t) => TYPE_META[t]?.label || t);
    const parts = [];
    if (types.length) parts.push(types.join(" + "));
    if ((o.types || []).includes("video") && o.quality && o.quality !== "best") parts.push(`${o.quality}P`);
    if ((o.types || []).includes("audio")) parts.push(String(o.audio_format || "mp3").toUpperCase());
    return parts.join(" · ");
  }

  function csrfToken() {
    const meta = document.querySelector('meta[name="linkpick-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  async function api(path, options = {}) {
    const opts = { ...options, headers: { ...(options.headers || {}) } };
    const token = csrfToken();
    if (token && !opts.headers["X-LinkPick-Token"]) opts.headers["X-LinkPick-Token"] = token;
    if (opts.body !== undefined && typeof opts.body !== "string") {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }
    let res;
    try {
      res = await fetch(path, opts);
    } catch (err) {
      const e = new Error("无法连接本机服务，请确认拾取的启动窗口仍在运行");
      e.code = "LOCAL_SERVER";
      e.hint = "重新运行 启动拾取.bat，或刷新页面后再试。";
      throw e;
    }
    let data = null;
    try {
      data = await res.json();
    } catch (err) {
      data = null;
    }
    if (!res.ok) {
      const info = (data && data.error) || {};
      const e = new Error(info.message || `请求失败（HTTP ${res.status}）`);
      e.code = info.code || "HTTP";
      e.hint = info.hint || "";
      e.detail = info.detail || "";
      e.status = res.status;
      throw e;
    }
    return data;
  }

  function toast(message, type = "ok", duration = 2800) {
    const root = $("#toastRoot");
    if (!root) return;
    const el = document.createElement("div");
    el.className = `toast ${type === "error" ? "error" : ""}`;
    el.innerHTML = `${ico(type === "error" ? "alert" : "check")}<span>${esc(message)}</span>`;
    root.appendChild(el);
    while (root.children.length > 3) root.firstElementChild.remove();
    setTimeout(() => {
      el.classList.add("out");
      setTimeout(() => el.remove(), 240);
    }, duration);
  }

  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (err) {
        // fall through to the legacy path
      }
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    ta.style.top = "0";
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (err) {
      ok = false;
    }
    ta.remove();
    return ok;
  }

  // ------------------------------------------------------------------ health

  function applyHealth(health) {
    state.health = health;
    const pill = $("#localPill");
    if (!pill) return;
    const textEl = $(".local-text", pill);
    if (health && health.ready) {
      pill.classList.remove("offline");
      if (textEl) textEl.textContent = "本地运行 · 不上传内容";
      pill.title = "拾取在本机运行，内容不会上传到云端";
    } else {
      pill.classList.add("offline");
      const missing = (health && health.missing) || [];
      if (textEl) textEl.textContent = missing.length ? `缺少引擎：${missing.join(" / ")}` : "引擎未就绪";
      pill.title = (health && health.message) || "运行引擎不完整，请打开设置查看";
    }
  }

  async function loadInitial() {
    const tasks = [
      api("/api/health").then(applyHealth).catch((err) => {
        applyHealth({ ready: false, missing: [], message: err.message });
      }),
      api("/api/settings").then((data) => {
        state.settings = data;
        const label = $("#dataPathLabel");
        if (label && data.paths && data.paths.jobs_dir) label.textContent = data.paths.jobs_dir;
      }).catch(() => {}),
      api("/api/jobs").then((data) => {
        state.jobs = data.jobs || [];
        state.jobsSig = JSON.stringify(state.jobs);
        renderJobs();
        updateNavCount();
        schedulePoll();
      }).catch((err) => {
        toast(err.message || "读取取件记录失败", "error");
      }),
    ];
    await Promise.allSettled(tasks);
  }

  async function refreshSettings() {
    try {
      const data = await api("/api/settings");
      state.settings = data;
      const label = $("#dataPathLabel");
      if (label && data.paths && data.paths.jobs_dir) label.textContent = data.paths.jobs_dir;
      return data;
    } catch (err) {
      return null;
    }
  }

  // ------------------------------------------------------------ parse/preview

  function updateClearBtn() {
    const input = $("#linkInput");
    const btn = $("#clearBtn");
    if (input && btn) btn.hidden = !input.value;
  }

  function hideParseError() {
    const box = $("#parseError");
    if (!box) return;
    box.hidden = true;
    box.innerHTML = "";
    $(".input-card")?.classList.remove("has-error");
  }

  function showParseError(message, hint = "") {
    const box = $("#parseError");
    if (!box) return;
    box.innerHTML = `<strong>${esc(message || "解析没有成功")}</strong>${hint ? `<span>${esc(hint)}</span>` : ""}`;
    box.hidden = false;
    $(".input-card")?.classList.add("has-error");
  }

  function setParsing(loading) {
    state.parsing = loading;
    const btn = $("#parseBtn");
    if (!btn) return;
    btn.disabled = loading;
    btn.classList.toggle("loading", loading);
    const label = $(".btn-label", btn);
    const spinner = $(".btn-spinner", btn);
    if (label) label.textContent = loading ? "正在解析…" : "解析链接";
    if (spinner) spinner.hidden = !loading;
  }

  async function handleParse() {
    if (state.parsing) return;
    const input = $("#linkInput");
    const value = input.value.trim();
    hideParseError();
    if (!value) {
      showParseError("先粘贴一条分享链接或整段分享文案。", "例如在抖音点「分享 → 复制链接」，把整段文字粘进来即可。");
      input.focus();
      return;
    }
    setParsing(true);
    try {
      const probe = await api("/api/parse", { method: "POST", body: { input: value } });
      state.probe = probe;
      state.descExpanded = false;
      initProbeOptions(probe);
      renderPreview();
      $("#previewSection").hidden = false;
      input.value = "";
      updateClearBtn();
      if (probe.extra_urls > 0) {
        toast(`已识别第一条链接，其余 ${probe.extra_urls} 条没有处理`);
      }
      requestAnimationFrame(() => {
        $("#previewSection")?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    } catch (err) {
      state.probe = null;
      $("#previewSection").hidden = true;
      showParseError(err.message || "解析没有成功", err.hint || defaultHint(err));
    } finally {
      setParsing(false);
    }
  }

  function defaultHint(err) {
    if (err && err.code === "LOCAL_SERVER") return "确认拾取的启动窗口还在运行，然后刷新页面。";
    if (err && err.code === "NETWORK") return "检查网络，或在右上角「设置」里填写可用代理后重试。";
    return "确认复制的是单条公开作品链接，重新复制最新的分享链接后再试；必要时在设置里配置代理或 cookies.txt。";
  }

  function initProbeOptions(probe) {
    const caps = probe.capabilities || {};
    state.selected = new Set();
    for (const type of ["video", "photos", "audio", "caption"]) {
      if (caps[type]) state.selected.add(type);
    }
    if (!state.selected.size) state.selected.add("caption");
    const qualities = probe.qualities || [];
    state.quality = (qualities[0] && qualities[0].value) || "best";
    state.audioFormat = "mp3";
  }

  function resetPreview(focusInput = true) {
    state.probe = null;
    state.descExpanded = false;
    $("#previewSection").hidden = true;
    const card = $("#previewCard");
    if (card) card.innerHTML = "";
    if (focusInput) {
      $("#workbench")?.scrollIntoView({ behavior: "smooth", block: "start" });
      setTimeout(() => $("#linkInput")?.focus({ preventScroll: true }), 240);
    }
  }

  function typeCardHtml(type, probe) {
    const meta = TYPE_META[type];
    const caps = probe.capabilities || {};
    const enabled = !!caps[type];
    const selected = enabled && state.selected.has(type);
    let sub = "";
    if (type === "video") {
      sub = enabled ? `MP4 · 可选清晰度${caps.cover ? " · 含封面" : ""}` : (probe.has_photos ? "图文作品没有视频" : "该作品不含视频");
    } else if (type === "photos") {
      if (!enabled) sub = "该作品不含图片";
      else if (probe.image_count) sub = `原图 · ${probe.image_count} 张`;
      else sub = "原图 / 图集（如果作品含图）";
    } else if (type === "caption") {
      sub = caps.subtitles ? "标题、简介、话题 + 字幕" : "标题、简介、话题";
    } else if (type === "audio") {
      sub = enabled ? "MP3 / M4A · 自动分离" : "该作品没有音频轨";
    }
    return `
      <button type="button" class="type-card ${selected ? "selected" : ""}" data-type="${type}" aria-pressed="${selected}" ${enabled ? "" : "disabled"}>
        <span class="tc-ico">${ico(meta.icon)}</span>
        <span class="tc-text"><span class="tc-name">${meta.label}</span><span class="tc-sub">${esc(sub)}</span></span>
        <span class="tc-check">${ico("check")}</span>
      </button>`;
  }

  function renderPreview() {
    const probe = state.probe;
    if (!probe) return;
    const caps = probe.capabilities || {};
    const kindLabel = probe.kind === "video" ? "视频作品" : probe.kind === "images" ? (probe.image_count ? `${probe.image_count} 张图片` : "图文作品") : probe.kind === "mixed" ? "视频 + 图片" : "文本作品";
    const kindIcon = probe.kind === "images" ? "photo" : probe.kind === "text" ? "text" : "video";
    const desc = String(probe.description || "").trim();
    const titleText = String(probe.title || "未命名作品").trim();
    const hasDesc = !!desc && desc !== titleText;
    const descToggle = hasDesc && desc.length > 110;
    const clampedClass = hasDesc && descToggle && !state.descExpanded ? "clamped" : "";
    const author = probe.author_name || "";
    const handle = probe.author_handle || "";
    const showHandle = handle && !author.toLowerCase().includes(String(handle).toLowerCase().replace(/^@/, ""));
    const tags = (probe.tags || []).slice(0, 12);
    const stats = probe.stats || {};
    const statItems = [
      ["views", "播放"], ["likes", "点赞"], ["comments", "评论"], ["collects", "收藏"], ["shares", "分享"],
    ].filter(([key]) => stats[key]);
    const metaBits = [];
    metaBits.push(`<span>${esc(sourceLabel(probe.source))}</span>`);
    if (probe.timestamp) metaBits.push(`<span>${esc(fmtDate(probe.timestamp))}</span>`);
    if (probe.duration) metaBits.push(`<span>${esc(fmtDur(probe.duration))}</span>`);
    if (probe.kind === "images" && probe.image_count) metaBits.push(`<span>${probe.image_count} 张图片</span>`);
    const metaHtml = metaBits.map((x) => `${x}<i class="meta-sep"></i>`).join("");

    const qualities = (probe.qualities && probe.qualities.length) ? probe.qualities : [{ value: "best", label: "最佳画质" }];
    if (!qualities.some((q) => String(q.value) === String(state.quality))) state.quality = String(qualities[0].value);
    const showQuality = state.selected.has("video") && caps.video;
    const showAudioFormat = state.selected.has("audio") && caps.audio;
    const showCoverNote = showQuality && caps.cover;
    let note = "";
    if (showCoverNote) note = "会同时保存视频封面原图。";
    if (showQuality && showAudioFormat) note += `${note ? " " : ""}音频会直接从下载好的视频中分离，不会重复下载。`;
    else if (showAudioFormat) note = "只取音频时，会自动下载最佳音频流并转码。";
    else if (state.selected.size === 0) note = "请至少选择一种要取回的内容。";

    const qualityHtml = showQuality ? `
      <div class="opt-group">
        <label for="qualitySelect">视频清晰度</label>
        <div class="select-wrap">
          <select id="qualitySelect" aria-label="视频清晰度">
            ${qualities.map((q) => `<option value="${esc(String(q.value))}" ${String(q.value) === String(state.quality) ? "selected" : ""}>${esc(q.label || q.value)}</option>`).join("")}
          </select>
        </div>
      </div>` : "";
    const audioHtml = showAudioFormat ? `
      <div class="opt-group">
        <span class="opt-label">音频格式</span>
        <div class="seg" role="group" aria-label="音频格式">
          <button type="button" class="af-btn ${state.audioFormat === "mp3" ? "active" : ""}" data-fmt="mp3" aria-pressed="${state.audioFormat === "mp3"}">MP3</button>
          <button type="button" class="af-btn ${state.audioFormat === "m4a" ? "active" : ""}" data-fmt="m4a" aria-pressed="${state.audioFormat === "m4a"}">M4A</button>
        </div>
      </div>` : "";
    const advancedHtml = (qualityHtml || audioHtml) ? `<div class="opt-advanced">${qualityHtml}${audioHtml}${note ? `<div class="opt-note">${esc(note)}</div>` : ""}</div>` : "";

    const selectedLabels = TYPE_ORDER.filter((t) => state.selected.has(t) && caps[t]).map((t) => TYPE_META[t].label);
    if (showCoverNote && caps.cover && !selectedLabels.includes(TYPE_META.cover.label)) selectedLabels.splice(1, 0, TYPE_META.cover.label);
    const summary = selectedLabels.length ? `将取回：<b>${esc(selectedLabels.join("、"))}</b>` : "还没有选择要取回的内容";
    const coverHtml = probe.cover
      ? `<img src="${esc(probe.cover)}" alt="" loading="eager" onerror="this.style.display='none'">`
      : "";
    const descHtml = hasDesc ? `
      <p class="preview-desc ${clampedClass}" id="previewDesc">${esc(desc)}</p>
      ${descToggle ? `<button type="button" class="text-btn desc-toggle" id="descToggle">${state.descExpanded ? "收起简介" : "展开全部简介"}</button>` : ""}` : "";

    $("#previewCard").innerHTML = `
      <div class="preview-top">
        <div class="preview-cover">
          <div class="cover-fallback">${ico(kindIcon)}</div>
          ${coverHtml}
          <span class="cover-badge">${platformMark(probe)}<span>${esc(probe.platform_short || probe.platform_name || "链接")}</span></span>
          <span class="cover-kind">${esc(kindLabel)}</span>
        </div>
        <div class="preview-info">
          <div class="preview-meta-line"><span class="platform-tag">${platformMark(probe)}${esc(probe.platform_name || "通用站点")}</span>${metaHtml}</div>
          <h3 class="preview-title">${esc(titleText)}</h3>
          <div class="preview-author">${ico("shield", "sm")}<span>${esc(author || "未知作者")}</span>${showHandle ? `<span class="handle">${esc(handle)}</span>` : ""}</div>
          ${descHtml}
          ${tags.length ? `<div class="preview-tags">${tags.map((t) => `<span class="tag">#${esc(String(t).replace(/^#/, ""))}</span>`).join("")}</div>` : ""}
          ${statItems.length ? `<div class="preview-stats">${statItems.map(([key, label]) => `<span>${label} <b>${esc(fmtCount(stats[key]))}</b></span>`).join("")}</div>` : ""}
        </div>
      </div>
      ${probe.warning ? `<div class="preview-warning">${ico("info")}<span>${esc(probe.warning)}</span></div>` : ""}
      <div class="preview-options">
        <div class="opt-head"><h3>${ico("spark", "sm")} 选择要取回的内容</h3><span>可多选 · 没勾选的不会处理</span></div>
        <div class="type-grid">
          ${typeCardHtml("video", probe)}
          ${typeCardHtml("photos", probe)}
          ${typeCardHtml("caption", probe)}
          ${typeCardHtml("audio", probe)}
        </div>
        ${advancedHtml}
        <div class="preview-actions">
          <div class="preview-summary">${summary}</div>
          <button type="button" class="btn btn-primary btn-extract" id="extractBtn" ${state.submitting || selectedLabels.length === 0 ? "disabled" : ""}>
            <span class="btn-label">${state.submitting ? "正在创建任务…" : "开始提取"}</span>
            ${state.submitting ? `<span class="btn-spinner"></span>` : ico("arrow", "btn-ico")}
          </button>
        </div>
      </div>`;
  }

  function onPreviewClick(event) {
    const card = $("#previewCard");
    if (!card || !state.probe) return;
    const typeBtn = event.target.closest(".type-card");
    if (typeBtn) {
      const type = typeBtn.dataset.type;
      const caps = state.probe.capabilities || {};
      if (!type || !caps[type] || typeBtn.disabled) return;
      if (state.selected.has(type)) state.selected.delete(type);
      else state.selected.add(type);
      renderPreview();
      return;
    }
    const fmtBtn = event.target.closest(".af-btn");
    if (fmtBtn) {
      state.audioFormat = fmtBtn.dataset.fmt === "m4a" ? "m4a" : "mp3";
      renderPreview();
      return;
    }
    if (event.target.closest("#descToggle")) {
      state.descExpanded = !state.descExpanded;
      renderPreview();
      return;
    }
    if (event.target.closest("#extractBtn")) {
      handleExtract();
    }
  }

  function onPreviewChange(event) {
    if (event.target && event.target.id === "qualitySelect") {
      state.quality = event.target.value;
      const btn = $("#extractBtn");
      if (btn) btn.focus({ preventScroll: true });
    }
  }

  async function handleExtract() {
    if (state.submitting || !state.probe) return;
    const probe = state.probe;
    const caps = probe.capabilities || {};
    const types = TYPE_ORDER.filter((t) => state.selected.has(t) && caps[t]);
    if (!types.length) {
      toast("至少选择一种要提取的内容", "error");
      return;
    }
    state.submitting = true;
    renderPreview();
    try {
      const job = await api("/api/jobs", {
        method: "POST",
        body: {
          probe_id: probe.probe_id,
          types,
          quality: state.quality || "best",
          audio_format: state.audioFormat || "mp3",
        },
      });
      upsertJob(job, true);
      state.submitting = false;
      resetPreview(false);
      state.filter = "all";
      syncFilterTabs();
      renderJobs();
      updateNavCount();
      schedulePoll();
      toast("已加入取件队列");
      requestAnimationFrame(() => {
        const el = document.querySelector(`.job-card[data-job-id="${job.id}"]`);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
        else $("#queue")?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    } catch (err) {
      state.submitting = false;
      renderPreview();
      toast(`${err.message}${err.hint ? " · " + err.hint : ""}`, "error", 5000);
    }
  }

  // ------------------------------------------------------------------- jobs

  function updateNavCount() {
    const el = $("#navCount");
    if (el) el.textContent = String(Math.min(99, state.jobs.length));
  }

  function syncFilterTabs() {
    $$("#filterTabs button").forEach((btn) => {
      const active = btn.dataset.filter === state.filter;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
  }

  function filteredJobs() {
    const jobs = state.jobs;
    if (state.filter === "active") return jobs.filter((j) => j.active);
    if (state.filter === "done") return jobs.filter((j) => j.status === "done" || j.status === "partial");
    if (state.filter === "error") return jobs.filter((j) => j.status === "error" || j.status === "cancelled");
    return jobs;
  }

  function upsertJob(job, prepend = false) {
    const idx = state.jobs.findIndex((j) => j.id === job.id);
    if (idx >= 0) state.jobs[idx] = job;
    else if (prepend) state.jobs.unshift(job);
    else state.jobs.push(job);
  }

  function applyJobs(jobs, { silent = false } = {}) {
    const before = new Map(state.jobs.filter((j) => j.active).map((j) => [j.id, j]));
    if (!silent) {
      for (const job of jobs) {
        const old = before.get(job.id);
        if (old && !job.active) {
          if (job.status === "done") toast(`「${shortTitle(job.title)}」提取完成`);
          else if (job.status === "partial") toast(`「${shortTitle(job.title)}」部分完成，可查看已完成的内容`);
          else if (job.status === "error") toast(`「${shortTitle(job.title)}」提取失败`, "error", 3600);
        }
      }
    }
    state.jobs = jobs;
    state.jobsSig = JSON.stringify(jobs);
    renderJobs();
    updateNavCount();
    schedulePoll();
  }

  async function refreshJobs(force = false) {
    if (state.polling && !force) return;
    state.polling = true;
    try {
      const data = await api("/api/jobs");
      const jobs = data.jobs || [];
      const sig = JSON.stringify(jobs);
      if (force || sig !== state.jobsSig) {
        state.jobsSig = sig;
        applyJobs(jobs, { silent: force && !state.jobs.some((j) => j.active) });
      }
    } catch (err) {
      // Keep the previous list on transient local connection failures.
    } finally {
      state.polling = false;
      schedulePoll();
    }
  }

  function schedulePoll() {
    if (state.pollTimer) {
      clearTimeout(state.pollTimer);
      state.pollTimer = null;
    }
    if (state.jobs.some((j) => j.active)) {
      state.pollTimer = setTimeout(() => {
        state.pollTimer = null;
        refreshJobs();
      }, 800);
    }
  }

  function stepPillHtml(step) {
    const status = step.status || "pending";
    let inner = "";
    if (status === "done") inner = ico("check");
    else if (status === "failed") inner = ico("x");
    else if (status === "skipped") inner = `<span aria-hidden="true">–</span>`;
    const title = step.message ? ` title="${esc(step.message)}"` : "";
    return `<span class="step-pill ${esc(status)}"${title}><span class="sp-ico">${inner}</span>${esc(step.label || TYPE_META[step.key]?.label || step.key)}</span>`;
  }

  function statusPillHtml(status) {
    return `<span class="status-pill ${esc(status)}"><span class="sp-dot"></span>${esc(STATUS_LABEL[status] || status)}</span>`;
  }

  function captionTextFor(url) {
    return state.textCache.has(url) ? state.textCache.get(url) : "正在载入文案…";
  }

  function resultSectionHtml(job, results) {
    const groups = {};
    for (const r of results) (groups[r.category] = groups[r.category] || []).push(r);
    const parts = [];
    const photos = groups.photos || [];
    const covers = groups.cover || [];
    const gallery = [...covers, ...photos];
    const photoIndex = new Map(gallery.map((p, i) => [p, i]));

    if (groups.video && groups.video.length) {
      const videos = groups.video.map((r) => {
        const facts = [];
        if (r.width && r.height) facts.push(`<b>${r.width}×${r.height}</b>`);
        if (r.duration) facts.push(`<b>${fmtDurClock(r.duration)}</b>`);
        facts.push(`<b>${fmtSize(r.size)}</b>`);
        return `<div class="video-box">
          <video controls playsinline preload="metadata" ${job.cover ? `poster="${esc(job.cover)}"` : ""} src="${esc(r.url)}"></video>
          <div class="video-foot">
            <div class="file-facts"><span class="fc-file" title="${esc(r.name)}">${esc(r.name)}</span>${facts.join("")}</div>
            <a class="text-btn" href="${esc(r.download_url)}" download="${esc(r.name)}">${ico("download", "sm")}下载视频</a>
          </div>
        </div>`;
      });
      parts.push(`<div class="result-section"><div class="result-label">${ico("video")} 视频</div>${videos.join("")}</div>`);
    }

    if (covers.length) {
      const c = covers[0];
      const coverMeta = [String(c.ext || "").toUpperCase(), fmtSize(c.size)].filter(Boolean).join(" · ");
      parts.push(`<div class="result-section">
        <div class="result-label">${ico("photo")} 视频封面</div>
        <div class="cover-box">
          <button type="button" class="cover-thumb" data-action="lightbox" data-job-id="${esc(job.id)}" data-photo-index="${photoIndex.get(c)}" aria-label="放大查看视频封面">
            <img loading="lazy" src="${esc(c.url)}" alt="视频封面" onerror="this.style.opacity='0'">
            <span class="pt-zoom">${ico("plus")}</span>
          </button>
          <div class="cover-mid">
            <div class="cover-name" title="${esc(c.name)}">${esc(c.name)}</div>
            <div class="cover-meta">${esc(coverMeta)}</div>
          </div>
          <a class="btn btn-ghost btn-sm" href="${esc(c.download_url)}" download="${esc(c.name)}">${ico("download", "sm")}下载封面</a>
        </div>
      </div>`);
    }

    if (photos.length) {
      const tiles = photos.map((r, i) => `
        <button type="button" class="photo-tile" data-action="lightbox" data-job-id="${esc(job.id)}" data-photo-index="${photoIndex.get(r)}" aria-label="放大查看第 ${i + 1} 张图片">
          <img loading="lazy" src="${esc(r.url)}" alt="图片 ${i + 1}" onerror="this.style.opacity='0'">
          <span class="pt-corner">${String(i + 1).padStart(2, "0")}</span>
          <span class="pt-zoom">${ico("plus")}</span>
        </button>`);
      parts.push(`<div class="result-section"><div class="result-label">${ico("photo")} 图片 · ${photos.length} 张</div><div class="photos-grid">${tiles.join("")}</div></div>`);
    }

    if (groups.audio && groups.audio.length) {
      const audios = groups.audio.map((r) => {
        const meta = [String(r.ext || "").toUpperCase(), r.bitrate || "", r.duration ? fmtDurClock(r.duration) : "", fmtSize(r.size)].filter(Boolean).join(" · ");
        return `<div class="result-section">
          <div class="result-label">${ico("audio")} 音频</div>
          <div class="audio-box">
            <div class="audio-art">${ico("audio")}</div>
            <div class="audio-mid">
              <div class="audio-head"><span title="${esc(r.name)}">${esc(r.name)}</span><span>${esc(meta)}</span></div>
              <audio controls preload="metadata" src="${esc(r.url)}"></audio>
            </div>
            <a class="btn btn-ghost btn-sm" href="${esc(r.download_url)}" download="${esc(r.name)}">${ico("download", "sm")}下载</a>
          </div>
        </div>`;
      });
      parts.push(audios.join(""));
    }

    if (groups.caption && groups.caption.length) {
      const caps = groups.caption.map((r) => {
        const text = captionTextFor(r.url);
        const expanded = state.captionExpanded.has(job.id);
        const short = state.textCache.has(r.url) && text.length < 180;
        return `<div class="result-section">
          <div class="result-label">${ico("text")} 文案</div>
          <div class="caption-box" data-caption-job="${esc(job.id)}" data-caption-url="${esc(r.url)}">
            <div class="caption-head">
              <strong>${ico("text", "sm")} 作品文案 <span class="cap-meta">TXT · ${fmtSize(r.size)}</span></strong>
              <div class="caption-tools">
                <button type="button" class="text-btn" data-action="copy-caption" data-job-id="${esc(job.id)}">${ico("copy", "sm")}复制</button>
                <a class="text-btn" href="${esc(r.download_url)}" download="${esc(r.name)}">${ico("download", "sm")}下载</a>
              </div>
            </div>
            <pre class="caption-text ${expanded ? "" : "is-collapsed"}">${esc(text)}</pre>
            <button type="button" class="text-btn caption-more" data-action="toggle-caption" data-job-id="${esc(job.id)}" ${short ? "hidden" : ""}>${expanded ? "收起" : "展开全文"}</button>
          </div>
        </div>`;
      });
      parts.push(caps.join(""));
    }

    if (groups.subtitle && groups.subtitle.length) {
      parts.push(`<div class="result-section">
        <div class="result-label">${ico("text")} 平台字幕 · ${groups.subtitle.length} 份</div>
        <div class="job-files">
          ${groups.subtitle.map((r) => `<a class="file-chip" href="${esc(r.download_url)}" download="${esc(r.name)}"><span class="fc-name">${esc(r.name)}</span><span class="fc-size">${fmtSize(r.size)}</span><span class="fc-dl">${ico("download")}</span></a>`).join("")}
        </div>
      </div>`);
    }

    if (!parts.length) return "";
    return `<div class="results">${parts.join("")}</div>`;
  }

  function jobCardHtml(job) {
    const status = job.status || "queued";
    const active = !!job.active;
    const results = job.results || [];
    const caps = job.capabilities || {};
    const steps = job.steps || [];
    const hasResults = results.length > 0;
    const notice = job.error || null;
    const hasNotice = !!notice && (status === "error" || status === "partial" || status === "cancelled");
    const hasBody = active || hasResults || hasNotice;
    const color = safeColor(job.platform_color);
    const metaParts = [esc(job.platform_name || "通用站点"), esc(fmtDate(job.created_at))];
    const summary = optionsSummary(job.options);
    if (summary) metaParts.push(esc(summary));
    if (job.author) metaParts.push(esc(job.author));

    let body = "";
    if (active) {
      const fallbackSteps = TYPE_ORDER.filter((t) => (job.options?.types || []).includes(t)).map((t) => ({ key: t, label: TYPE_META[t].label, status: "pending" }));
      const shownSteps = steps.length ? steps : fallbackSteps;
      const percent = Math.max(0, Math.min(100, Number(job.progress?.percent) || 0));
      const progress = job.progress || {};
      body += `<div class="job-progress">
        <div class="steps-row">${shownSteps.map(stepPillHtml).join("")}</div>
        <div class="progress-line">
          <p class="progress-num">${esc(String(percent.toFixed(percent >= 10 ? 0 : 1)))}<small>%</small></p>
          <div class="progress-track" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(percent)}" aria-label="提取进度"><div class="progress-fill" style="width:${percent}%"></div></div>
        </div>
        <div class="progress-meta"><span class="progress-stage">${esc(progress.stage || "正在准备…")}</span><span class="progress-detail">${esc(progress.detail || "")}</span></div>
        <div class="progress-actions">
          <span class="progress-tip">${ico("info", "sm")} 任务在后台进行，可以继续粘贴下一条链接。</span>
          <button type="button" class="btn btn-ghost btn-sm" data-action="cancel" data-job-id="${esc(job.id)}">${ico("x", "sm")}取消任务</button>
        </div>
      </div>`;
    }

    if (hasNotice) {
      if (status === "partial") {
        body += `<div class="job-notice warn">${ico("alert")}<div><strong>${esc(notice.message || "部分内容没有提取成功")}</strong>${notice.hint ? `<p>${esc(notice.hint)}</p>` : ""}<div class="notice-actions"><button type="button" class="btn btn-ghost btn-sm" data-action="retry" data-job-id="${esc(job.id)}">${ico("refresh", "sm")}重新提取</button></div></div></div>`;
      } else if (status === "cancelled") {
        body += `<div class="job-notice warn">${ico("info")}<div><strong>${esc(notice.message || "任务已取消")}</strong>${notice.hint ? `<p>${esc(notice.hint)}</p>` : ""}<div class="notice-actions"><button type="button" class="btn btn-ghost btn-sm" data-action="retry" data-job-id="${esc(job.id)}">${ico("refresh", "sm")}重新提取</button><button type="button" class="btn btn-ghost btn-sm" data-action="delete" data-job-id="${esc(job.id)}">${ico("trash", "sm")}删除记录</button></div></div></div>`;
      } else {
        body += `<div class="job-notice error">${ico("alert")}<div><strong>${esc(notice.message || "提取失败")}</strong>${notice.hint ? `<p>${esc(notice.hint)}</p>` : ""}<div class="notice-actions"><button type="button" class="btn btn-primary btn-sm" data-action="retry" data-job-id="${esc(job.id)}">${ico("refresh", "sm")}重试</button><button type="button" class="btn btn-ghost btn-sm" data-action="delete" data-job-id="${esc(job.id)}">${ico("trash", "sm")}删除记录</button></div></div></div>`;
      }
    }

    if (hasResults) {
      body += resultSectionHtml(job, results);
      const hasCaption = results.some((r) => r.category === "caption");
      body += `<div class="job-actions">
        <a class="btn btn-primary btn-sm" href="${esc(job.zip_url || "#")}" download>${ico("zip", "sm")}下载全部 ZIP</a>
        <button type="button" class="btn btn-ghost btn-sm" data-action="open-folder" data-job-id="${esc(job.id)}">${ico("folder", "sm")}打开文件夹</button>
        ${hasCaption ? `<button type="button" class="btn btn-ghost btn-sm" data-action="copy-caption" data-job-id="${esc(job.id)}">${ico("copy", "sm")}复制文案</button>` : ""}
        <div class="right"><button type="button" class="btn btn-ghost btn-sm" data-action="delete" data-job-id="${esc(job.id)}">${ico("trash", "sm")}删除记录</button></div>
      </div>`;
    }

    return `<article class="job-card ${active ? "active" : ""} ${hasBody ? "has-body" : ""}" data-job-id="${esc(job.id)}">
      <div class="job-head">
        <span class="job-mark" style="background:${color};color:#fff" aria-hidden="true">${esc(job.platform_mark || "链")}</span>
        <div class="job-heading">
          <h3 class="job-title" title="${esc(job.title || "未命名作品")}">${esc(job.title || "未命名作品")}</h3>
          <div class="job-meta">${metaParts.join('<i class="meta-sep"></i>')}</div>
        </div>
        ${statusPillHtml(status)}
        ${active ? "" : `<div class="job-head-actions"><button type="button" class="mini-btn danger" data-action="delete" data-job-id="${esc(job.id)}" title="删除记录" aria-label="删除记录">${ico("trash")}</button></div>`}
      </div>
      ${hasBody ? `<div class="job-body">${body}</div>` : ""}
    </article>`;
  }

  function renderJobs() {
    const list = $("#jobsList");
    const empty = $("#jobsEmpty");
    if (!list || !empty) return;
    const jobs = filteredJobs();
    list.innerHTML = jobs.map(jobCardHtml).join("");
    if (jobs.length) {
      empty.hidden = true;
      hydrateCaptions();
    } else {
      empty.hidden = false;
      const [title, text] = FILTER_EMPTY[state.filter] || FILTER_EMPTY.all;
      const et = $("#emptyTitle");
      const ex = $("#emptyText");
      if (et) et.textContent = title;
      if (ex) ex.innerHTML = text;
    }
  }

  async function loadCaptionText(url) {
    if (state.textCache.has(url)) return state.textCache.get(url);
    if (state.textInflight.has(url)) return state.textInflight.get(url);
    const promise = (async () => {
      try {
        const res = await fetch(url, { cache: "no-store" });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const text = await res.text();
        state.textCache.set(url, text);
        return text;
      } catch (err) {
        const fallback = "文案文件暂时无法读取，请点击「下载」保存 TXT 后查看。";
        state.textCache.set(url, fallback);
        return fallback;
      } finally {
        state.textInflight.delete(url);
      }
    })();
    state.textInflight.set(url, promise);
    return promise;
  }

  async function hydrateCaptions() {
    const boxes = $$(".caption-box");
    if (!boxes.length) return;
    const urls = Array.from(new Set(boxes.map((b) => b.dataset.captionUrl).filter(Boolean)));
    await Promise.all(urls.map((url) => loadCaptionText(url)));
    for (const box of boxes) {
      const url = box.dataset.captionUrl;
      const text = state.textCache.get(url);
      if (text === undefined) continue;
      const pre = $(".caption-text", box);
      const btn = $(".caption-more", box);
      const jobId = box.dataset.captionJob;
      if (pre) {
        pre.textContent = text;
        const expanded = state.captionExpanded.has(jobId);
        pre.classList.toggle("is-collapsed", !expanded && text.length >= 180);
      }
      if (btn) {
        const short = text.length < 180;
        btn.hidden = short;
        btn.textContent = state.captionExpanded.has(jobId) ? "收起" : "展开全文";
      }
    }
  }

  async function jobFromList(jobId) {
    return state.jobs.find((j) => j.id === jobId) || null;
  }

  async function handleJobAction(action, jobId, el, event) {
    const job = await jobFromList(jobId);
    if (!job) return;
    if (action === "cancel") {
      el.disabled = true;
      try {
        const updated = await api(`/api/jobs/${jobId}/cancel`, { method: "POST" });
        upsertJob(updated);
        renderJobs();
        toast("正在取消任务…");
        setTimeout(() => refreshJobs(), 300);
      } catch (err) {
        el.disabled = false;
        toast(err.message || "取消失败", "error");
      }
      return;
    }
    if (action === "retry") {
      el.disabled = true;
      try {
        const created = await api(`/api/jobs/${jobId}/retry`, { method: "POST" });
        upsertJob(created, true);
        state.filter = "all";
        syncFilterTabs();
        renderJobs();
        updateNavCount();
        schedulePoll();
        toast("已重新加入取件队列");
        setTimeout(() => {
          const node = document.querySelector(`.job-card[data-job-id="${created.id}"]`);
          if (node) node.scrollIntoView({ behavior: "smooth", block: "center" });
        }, 60);
      } catch (err) {
        el.disabled = false;
        toast(`${err.message}${err.hint ? " · " + err.hint : ""}`, "error", 5000);
      }
      return;
    }
    if (action === "delete") {
      if (job.active) {
        toast("任务还在运行，请先取消再删除", "error");
        return;
      }
      const ok = window.confirm("删除这条记录和已经提取的文件？此操作无法撤销。");
      if (!ok) return;
      try {
        await api(`/api/jobs/${jobId}`, { method: "DELETE" });
        state.jobs = state.jobs.filter((j) => j.id !== jobId);
        state.jobsSig = JSON.stringify(state.jobs);
        renderJobs();
        updateNavCount();
        toast("已删除记录");
      } catch (err) {
        toast(err.message || "删除失败", "error");
      }
      return;
    }
    if (action === "open-folder") {
      try {
        await api(`/api/jobs/${jobId}/open-folder`, { method: "POST" });
        toast("已在文件管理器中打开");
      } catch (err) {
        toast(err.message || "无法打开文件夹", "error");
      }
      return;
    }
    if (action === "copy-caption") {
      const cap = (job.results || []).find((r) => r.category === "caption");
      if (!cap) {
        toast("这条记录里没有文案文件", "error");
        return;
      }
      const text = await loadCaptionText(cap.url);
      const ok = await copyText(text);
      toast(ok ? "文案已复制到剪贴板" : "复制失败，请手动选择文本复制", ok ? "ok" : "error");
      return;
    }
    if (action === "toggle-caption") {
      const box = el.closest(".caption-box");
      if (!box) return;
      const expanded = state.captionExpanded.has(jobId);
      if (expanded) state.captionExpanded.delete(jobId);
      else state.captionExpanded.add(jobId);
      const pre = $(".caption-text", box);
      const text = state.textCache.get(box.dataset.captionUrl) || "";
      if (pre) pre.classList.toggle("is-collapsed", expanded && text.length >= 180);
      if (text.length < 180) {
        el.hidden = true;
        if (pre) pre.classList.remove("is-collapsed");
      } else {
        el.textContent = expanded ? "展开全文" : "收起";
      }
      return;
    }
    if (action === "lightbox") {
      const idx = Number(el.dataset.photoIndex);
      openLightbox(jobId, Number.isFinite(idx) ? idx : 0);
    }
  }

  // --------------------------------------------------------------- lightbox

  function openLightbox(jobId, index) {
    const job = state.jobs.find((j) => j.id === jobId);
    if (!job) return;
    const photos = (job.results || []).filter((r) => r.category === "photos" || r.category === "cover");
    if (!photos.length) return;
    state.lightbox = { jobId, photos, index: Math.max(0, Math.min(photos.length - 1, index)) };
    const box = $("#lightbox");
    box.hidden = false;
    document.body.classList.add("no-scroll");
    updateLightbox();
  }

  function updateLightbox() {
    const { photos, index } = state.lightbox;
    const photo = photos[index];
    if (!photo) return;
    $("#lightboxImg").src = photo.url;
    $("#lightboxImg").alt = photo.name || `图片 ${index + 1}`;
    $("#lightboxIndex").textContent = `${index + 1} / ${photos.length}`;
    $("#lightboxName").textContent = photo.name || "";
    const dl = $("#lightboxDownload");
    dl.href = photo.download_url;
    dl.setAttribute("download", photo.name || "photo");
    $("#lightboxPrev").disabled = index <= 0;
    $("#lightboxNext").disabled = index >= photos.length - 1;
  }

  function closeLightbox() {
    $("#lightbox").hidden = true;
    $("#lightboxImg").removeAttribute("src");
    document.body.classList.remove("no-scroll");
    state.lightbox = { jobId: null, photos: [], index: 0 };
  }

  function stepLightbox(delta) {
    const { photos, index } = state.lightbox;
    if (!photos.length) return;
    const next = Math.max(0, Math.min(photos.length - 1, index + delta));
    if (next === index) return;
    state.lightbox.index = next;
    updateLightbox();
  }

  // --------------------------------------------------------------- settings

  function setSettingsError(message, hint = "") {
    const box = $("#settingsError");
    if (!box) return;
    if (!message) {
      box.hidden = true;
      box.innerHTML = "";
      return;
    }
    box.innerHTML = `<strong>${esc(message)}</strong>${hint ? `<span>${esc(hint)}</span>` : ""}`;
    box.hidden = false;
  }

  function renderEngineGrid() {
    const grid = $("#engineGrid");
    if (!grid) return;
    const engines = (state.settings && state.settings.engines) || {};
    const names = ["yt-dlp", "ffmpeg", "ffprobe", "gallery-dl", "python"];
    grid.innerHTML = names.map((name) => {
      const info = engines[name] || {};
      return `<div class="engine-item ${info.available ? "" : "missing"}">
        <span class="ei-dot"></span>
        <div class="ei-text"><span class="ei-name">${esc(name)}</span><span class="ei-ver" title="${esc(info.version || "")}">${esc(info.available ? (info.version || "已安装") : "未找到")}</span></div>
      </div>`;
    }).join("");
  }

  function renderCookieStatus() {
    const box = $("#cookieStatus");
    if (!box) return;
    const pending = state.pendingCookies;
    const info = (state.settings && state.settings.cookies) || { present: false };
    if (pending) {
      box.innerHTML = `<div class="cs-box pending"><strong>待保存：${esc(pending.name)}</strong><span>${esc(pending.summary || "已读取文件，点击「保存设置」后生效。")}</span><button type="button" class="cs-remove" data-cookie-action="discard">撤销</button></div>`;
      return;
    }
    if (info.present) {
      const domains = (info.domains || []).slice(0, 4).map((d) => `<span class="cs-domain">${esc(d)}</span>`).join("");
      const more = (info.domains || []).length > 4 ? `<span>+${info.domains.length - 4}</span>` : "";
      box.innerHTML = `<div class="cs-box"><span>${ico("check", "sm")}</span><strong>已导入 ${esc(info.filename || "cookies.txt")}</strong><span>${Number(info.count) || 0} 条 Cookie</span>${domains}${more}<button type="button" class="cs-remove" data-cookie-action="remove">移除</button></div>`;
      return;
    }
    box.innerHTML = "";
  }

  function renderSettings() {
    const s = state.settings || {};
    const proxy = $("#proxyInput");
    if (proxy) proxy.value = s.proxy || "";
    const dp = $("#settingsDataPath");
    if (dp) dp.textContent = (s.paths && s.paths.jobs_dir) || "—";
    renderEngineGrid();
    renderCookieStatus();
    setSettingsError("");
  }

  async function openSettings() {
    state.pendingCookies = null;
    const data = await refreshSettings();
    if (!data) {
      toast("读取设置失败", "error");
      return;
    }
    renderSettings();
    const modal = $("#settingsModal");
    if (modal && !modal.open) modal.showModal();
  }

  function closeSettings() {
    const modal = $("#settingsModal");
    if (modal && modal.open) modal.close();
  }

  async function readCookieFile(file) {
    if (!file) return;
    if (file.size > 4 * 1024 * 1024) {
      setSettingsError("cookies.txt 太大（上限 4MB）");
      return;
    }
    try {
      const content = await file.text();
      const rows = content.split(/\r?\n/).filter((line) => line.trim() && (!line.startsWith("#") || line.startsWith("#HttpOnly_")));
      const validRows = rows.filter((line) => line.replace(/^#HttpOnly_/, "").split("\t").length >= 7);
      if (!validRows.length) {
        setSettingsError("没有识别到 Netscape 格式的 Cookie 行", "每行应有 7 列、以 Tab 分隔；请确认导出格式是 cookies.txt（Netscape）。");
        return;
      }
      const domains = Array.from(new Set(validRows.map((line) => (line.replace(/^#HttpOnly_/, "").split("\t")[0] || "").replace(/^\./, "")).filter(Boolean)));
      state.pendingCookies = { name: file.name || "cookies.txt", content, summary: `${validRows.length} 条 Cookie · ${domains.slice(0, 4).join("、")}${domains.length > 4 ? " 等" : ""}` };
      setSettingsError("");
      renderCookieStatus();
      toast("已读取 cookies.txt，点击「保存设置」后生效");
    } catch (err) {
      setSettingsError("读取文件失败", "请确认文件是 UTF-8 或 ASCII 文本格式。");
    }
  }

  async function saveSettings() {
    if (state.settingsSaving) return;
    state.settingsSaving = true;
    setSettingsError("");
    const saveBtn = $("#saveSettings");
    const label = saveBtn ? $(".btn-label", saveBtn) : null;
    const spinner = saveBtn ? $(".btn-spinner", saveBtn) : null;
    if (saveBtn) saveBtn.disabled = true;
    if (label) label.textContent = "正在保存…";
    if (spinner) spinner.hidden = false;
    try {
      const proxy = ($("#proxyInput")?.value || "").trim();
      const saved = await api("/api/settings", { method: "PUT", body: { proxy } });
      let cookies = saved.cookies;
      if (state.pendingCookies) {
        const cResp = await api("/api/cookies", {
          method: "POST",
          body: { filename: state.pendingCookies.name, content: state.pendingCookies.content },
        });
        cookies = cResp.cookies;
      }
      state.settings = { ...saved, cookies };
      state.pendingCookies = null;
      closeSettings();
      toast("设置已保存");
      // Refresh engine/health pill in the background.
      api("/api/health").then(applyHealth).catch(() => {});
      refreshSettings();
    } catch (err) {
      setSettingsError(err.message || "保存失败", err.hint || "请检查填写内容后重试。");
      refreshSettings();
    } finally {
      state.settingsSaving = false;
      if (saveBtn) saveBtn.disabled = false;
      if (label) label.textContent = "保存设置";
      if (spinner) spinner.hidden = true;
    }
  }

  async function removeExistingCookies() {
    try {
      const resp = await api("/api/cookies", { method: "DELETE" });
      if (state.settings) state.settings.cookies = resp.cookies;
      renderCookieStatus();
      toast("已移除登录态 cookies");
    } catch (err) {
      setSettingsError(err.message || "移除失败");
    }
  }

  async function refreshEngines() {
    const btn = $("#refreshEngines");
    if (btn) btn.disabled = true;
    try {
      const health = await api("/api/health?refresh=1");
      applyHealth(health);
      const data = await refreshSettings();
      if (data) {
        state.settings = data;
        renderEngineGrid();
      }
      toast(health.ready ? "引擎检测完成，全部就绪" : "引擎检测完成，有组件缺失", health.ready ? "ok" : "error");
    } catch (err) {
      toast(err.message || "检测失败", "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  // ----------------------------------------------------------------- events

  function bindEvents() {
    const input = $("#linkInput");
    input?.addEventListener("input", () => {
      updateClearBtn();
      if ($("#parseError") && !$("#parseError").hidden) hideParseError();
    });
    input?.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        handleParse();
      }
    });
    $("#clearBtn")?.addEventListener("click", () => {
      input.value = "";
      updateClearBtn();
      hideParseError();
      input.focus();
    });
    $("#parseBtn")?.addEventListener("click", handleParse);
    $("#pasteBtn")?.addEventListener("click", async () => {
      try {
        if (!navigator.clipboard || !navigator.clipboard.readText) throw new Error("no clipboard");
        const text = await navigator.clipboard.readText();
        if (!text || !text.trim()) {
          toast("剪贴板里没有文字", "error");
          return;
        }
        input.value = text.trim();
        updateClearBtn();
        hideParseError();
        input.focus();
        toast("已读取剪贴板内容，点击「解析链接」开始");
      } catch (err) {
        toast("浏览器不允许读取剪贴板，请直接用 Ctrl+V 粘贴", "error", 3600);
        input.focus();
      }
    });
    $("#resetPreview")?.addEventListener("click", () => resetPreview(true));
    $("#previewCard")?.addEventListener("click", onPreviewClick);
    $("#previewCard")?.addEventListener("change", onPreviewChange);
    $("#filterTabs")?.addEventListener("click", (event) => {
      const btn = event.target.closest("button[data-filter]");
      if (!btn) return;
      state.filter = btn.dataset.filter || "all";
      syncFilterTabs();
      renderJobs();
    });
    $("#refreshJobs")?.addEventListener("click", async () => {
      const btn = $("#refreshJobs");
      if (btn) btn.classList.add("spinning");
      await refreshJobs(true);
      if (btn) setTimeout(() => btn.classList.remove("spinning"), 300);
      toast("列表已刷新");
    });
    $("#jobsList")?.addEventListener("click", (event) => {
      const actionEl = event.target.closest("[data-action]");
      if (!actionEl) return;
      const action = actionEl.dataset.action;
      const jobId = actionEl.dataset.jobId || actionEl.closest("[data-job-id]")?.dataset.jobId;
      if (!action || !jobId) return;
      if (action === "delete" && actionEl.closest(".job-head-actions") === null && event.target.closest(".btn")) {
        // All delete controls route through the same confirm flow.
      }
      handleJobAction(action, jobId, actionEl, event);
    });

    // Settings
    $("#openSettings")?.addEventListener("click", openSettings);
    $("#closeSettings")?.addEventListener("click", closeSettings);
    $("#cancelSettings")?.addEventListener("click", closeSettings);
    $("#saveSettings")?.addEventListener("click", saveSettings);
    $("#refreshEngines")?.addEventListener("click", refreshEngines);
    $("#settingsModal")?.addEventListener("click", (event) => {
      if (event.target === event.currentTarget) closeSettings();
    });
    $("#settingsModal")?.addEventListener("close", () => {
      state.pendingCookies = null;
      setSettingsError("");
    });
    const drop = $("#cookieDrop");
    const fileInput = $("#cookieFile");
    drop?.addEventListener("click", (event) => {
      if (event.target.closest(".cs-remove")) return;
      fileInput?.click();
    });
    drop?.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        fileInput?.click();
      }
    });
    fileInput?.addEventListener("change", () => {
      const file = fileInput.files && fileInput.files[0];
      if (file) readCookieFile(file);
      fileInput.value = "";
    });
    ["dragenter", "dragover"].forEach((name) => {
      drop?.addEventListener(name, (event) => {
        event.preventDefault();
        drop.classList.add("dragging");
      });
    });
    ["dragleave", "drop"].forEach((name) => {
      drop?.addEventListener(name, (event) => {
        event.preventDefault();
        drop.classList.remove("dragging");
      });
    });
    drop?.addEventListener("drop", (event) => {
      const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
      if (file) readCookieFile(file);
    });
    $("#cookieStatus")?.addEventListener("click", (event) => {
      const btn = event.target.closest("[data-cookie-action]");
      if (!btn) return;
      if (btn.dataset.cookieAction === "discard") {
        state.pendingCookies = null;
        renderCookieStatus();
      } else if (btn.dataset.cookieAction === "remove") {
        removeExistingCookies();
      }
    });

    // Lightbox
    $("#lightboxClose")?.addEventListener("click", closeLightbox);
    $("#lightboxPrev")?.addEventListener("click", () => stepLightbox(-1));
    $("#lightboxNext")?.addEventListener("click", () => stepLightbox(1));
    $("#lightbox")?.addEventListener("click", (event) => {
      if (event.target === event.currentTarget || event.target.classList.contains("lightbox-stage")) closeLightbox();
    });
    document.addEventListener("keydown", (event) => {
      const lightbox = $("#lightbox");
      if (!lightbox || lightbox.hidden) return;
      if (event.key === "Escape") closeLightbox();
      else if (event.key === "ArrowLeft") stepLightbox(-1);
      else if (event.key === "ArrowRight") stepLightbox(1);
    });
  }

  async function init() {
    initTheme();
    initCookieAuto();
    bindEvents();
    updateClearBtn();
    await loadInitial();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
