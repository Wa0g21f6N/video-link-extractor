# LinkPick

**English** | [简体中文](README.md)

**One link, everything retrieved.** A local social-media content extractor: paste a share link or an entire share message and retrieve the video, cover, images, caption and audio in one go. Supports Douyin, Bilibili, YouTube, X, Instagram, Xiaohongshu, Doubao and more.

No account and no cloud service are required; results are saved directly on your computer. The interface is a local web app (the portable build defaults to `http://127.0.0.1:17890`), and all extraction is powered by open-source engines installed locally. The Windows desktop installer opens the same interface in a native window.

> **Ready to use (regular users):** go to the **Releases** page and download the **Windows desktop installer** `LinkPick-v1.0.8-Setup.exe` (about 136 MB) or the **portable build** `LinkPick-v1.0.8-portable.zip` (about 19.5 MB). This source repository does not include the bundled runtimes or engines; to run from source, see “Run from source” below.

![LinkPick home screen](docs/screenshots/home.png)

## What it can do

| Content | Description |
| --- | --- |
| Video | Select a maximum quality (Best / 1080P / 720P / 480P / 360P, limited to what the source actually provides); prefers **H.264 (AVC) + AAC** MP4 for the best compatibility with Windows players and video editors; automatically transcodes to H.264 MP4 when the source only offers AV1 / HEVC / VP9 |
| Video cover | Saves the original video cover automatically when extracting a video: prefers the highest-quality URL from the platform’s `thumbnail` / `cover` fields, keeps the original JPG / WebP format, and supports separate download and lightbox preview. Works for every supported video platform |
| Images | Original images from image posts, galleries and multi-image posts, plus original Doubao generated images (prefers `image_ori_raw`, tested at 2048×2048 PNG); batch preview, lightbox zoom, per-file download and one-click ZIP |
| Captions | Generates a UTF-8 `文案.txt` with title, author, platform, original URL, publish time, description, hashtags and engagement stats; downloads SRT subtitles when the platform provides them |
| Audio | Extracts MP3 (192 kbps) or M4A (AAC 192 kbps); when both video and audio are selected, audio is separated from the downloaded video instead of downloading it again |
| Tasks | Background queue, live progress, cancel, retry, history, open folder, single-file download, ZIP packaging and resume records |
| Settings | Network proxy (HTTP / HTTPS / SOCKS5), import / remove `cookies.txt`, engine version status |
| Appearance | **Dark / light theme**: toggle with the moon / sun button in the top-right corner; follows the system by default and remembers manual choices. Covers the home screen, parse preview, queue, result cards, settings dialog and lightbox; the desktop app's native title bar follows the theme too |
| Sign-in cookies | The Windows desktop build supports **automatic cookie capture**: open Settings → login cookies → “Auto login & get cookies” → pick a platform → log in in the dedicated window → click “Save Cookies”. It collects the platform's cookies (including HttpOnly) from the embedded WebView2 session, merges them into `cookies.txt` per platform and remembers the login-window session for next time. Manual `cookies.txt` import remains available (and is what the portable / browser version uses) |

> “Caption” here means the post’s text information and platform subtitles. It does not include OCR or speech-to-text. Private, paid and DRM-protected content is out of scope.

## Quick start

### Windows desktop installer (recommended)

`LinkPick-v1.0.8-Setup.exe` is an installed desktop application: the interface runs in its own native window without opening a browser or showing a console window. The installer bundles FFmpeg / FFprobe and all runtime dependencies.

1. Download `LinkPick-v1.0.8-Setup.exe` from Releases and run it.
2. Follow the installer. The default install directory is `%LOCALAPPDATA%\Programs\LinkPick` and administrator rights are not required. The installer creates Start Menu and desktop shortcuts.
3. Open **拾取 LinkPick** from the desktop or Start Menu: paste a share link → click `解析链接` (Parse) → choose video / cover / images / caption / audio → click `开始提取` (Start extraction). Closing the window exits the app and stops the background service.
4. The download button saves files to your system Downloads folder; `打开文件夹` (Open folder) opens the task output folder in File Explorer.
5. For content that requires a login (for example YouTube / X / Instagram / Xiaohongshu login walls): open **Settings → login cookies (`cookies.txt`) → 自动登录获取 Cookies** (auto login & get cookies), pick a platform, log in in the window that opens, then click **保存 Cookies** (Save Cookies). The app captures and merges the cookies needed for that platform and remembers the login-window session.

- **What the installer contains:** native shell `LinkPick.exe`, backend `LinkPickEngine.exe`, Python 3.12, yt-dlp 2026.12.12, yt-dlp-ejs 0.9.0, gallery-dl 1.32.23, quickjs-ng 0.19.0, FFmpeg / FFprobe and license files. The application icon is now a cat and the publisher is `Wa0g21f6N`.
- **Requirements:** Windows 10 / 11 x64. The UI needs the Microsoft Edge WebView2 Runtime, which is normally preinstalled on Windows 11; if it is missing, the installer runs Microsoft’s bootstrapper and needs an internet connection.
- **Data and uninstall:** tasks, settings and cookies live in `%LOCALAPPDATA%\LinkPick\data`; backend logs are in `%LOCALAPPDATA%\LinkPick\logs`; the WebView2 cache is in `%LOCALAPPDATA%\LinkPick\WebView2`. If that directory is not writable, the app falls back to `LinkPickData\data` under the install directory. Uninstall from the Start Menu shortcut or Windows Settings → Apps. Uninstalling keeps user data; to remove it completely, delete `%LOCALAPPDATA%\LinkPick` manually (the `LINKPICK_DATA` environment variable can point to a different data directory).
- **Unsigned build warning:** the installer and main executable are not code-signed, so Windows SmartScreen may warn about an “Unknown publisher”. Verify the downloaded file against the SHA-256 in the Release first, then choose “More info → Run anyway”.
- Full instructions are available in `使用说明-桌面版.txt` inside the install directory and in the Release asset `LinkPick-v1.0.8-Desktop-Instructions.txt`.

### Portable build (no installation, Windows)

The steps below apply to `LinkPick-v1.0.8-portable.zip` downloaded from Releases (or an extracted portable folder).

1. Double-click **`启动拾取.bat`** (Start LinkPick).
2. The browser opens <http://127.0.0.1:17890> automatically. If it does not, open that address manually.
3. Paste a link → click `解析链接` → tick the content you want → click `开始提取`.
4. When extraction finishes, preview, download or open the folder from `取件进度` (Queue). Close the launcher window to stop the service. If the service is still running in the background, double-click **`停止拾取.bat`** (Stop LinkPick) to stop the process listening on port 17890.

A shorter plain-text guide is included in the archive as **`使用说明.txt`** (`README.md` is the full documentation).

The portable build bundles Python, yt-dlp (2026.12.12 Python module), yt-dlp-ejs, quickjs-ng and gallery-dl. **FFmpeg / FFprobe are not bundled with the portable build.** On first use, double-click **`安装依赖.bat`** (Install dependencies): it checks `bin\` and `PATH` and downloads any missing quickjs / FFmpeg into `bin\` (FFmpeg is about 100–150 MB). If FFmpeg is already on `PATH`, this step can be skipped.

### Run from source (developers)

This repository does not include `runtime\`, `vendor\` or `bin\`. Prepare the following:

- Windows 10/11 x64 and Python 3.12 (tick “Add python.exe to PATH” during installation)
- FFmpeg / FFprobe (for example `winget install Gyan.FFmpeg`, or download manually and add to `PATH`)
- quickjs-ng’s `qjs.exe` (download from quickjs-ng Releases and put it in `bin\` or on `PATH`; Node.js also works)

```bat
python -m pip install -r requirements.txt
python run.py --no-open --port 17890
```

`requirements.txt` includes yt-dlp 2026.12.12 and yt-dlp-ejs 0.9.0. After installing with pip, `run.py` prefers the current Python’s `yt_dlp` module and uses `qjs.exe` or Node.js to solve YouTube’s JS challenges.

`启动拾取.bat`, `停止拾取.bat`, `安装依赖.bat` and `setup.ps1` are helper scripts supplied with the portable build; when running from source, use the Python commands above directly.

### Command line (portable build)

```bat
cd /d <extracted LinkPick folder>
启动拾取.bat
:: or
runtime\python.exe run.py
:: start the service without opening a browser
runtime\python.exe run.py --no-open --port 17890
:: only check the engines
runtime\python.exe run.py --check
```

Data is stored in `data\` by default. Use `--data D:\my-data` or the `LINKPICK_DATA` environment variable to choose another data directory.

## How to use

1. **Paste a link:** supports a direct post URL or an entire share message copied from Douyin / Xiaohongshu / Bilibili / X and similar apps (the first link is extracted automatically). Short links from Douyin, Bilibili, Xiaohongshu and TikTok are expanded automatically.
2. **Parse and preview:** shows the platform, author, cover, description, engagement data and the content types that can be extracted. Unsupported types are greyed out with a reason.
3. **Choose content and format:** pick a video quality; choose MP3 / M4A for audio; extract only the caption or only the audio if you like.
4. **Queue and results:** tasks run in the background, so you can leave the page or parse another link. When a task finishes, play or preview the result, read the caption, open the image lightbox, download individual files or package everything as a ZIP.
5. **Local files:** each task gets its own folder:

```text
data\jobs\<task-id>\
  job.json
  video\   <video files>
  photos\  <image files>
  audio\   <audio files>
  text\    文案.txt / subtitles SRT
```

Task records and files can be deleted from the interface (with confirmation). `data\cookies.txt` stores only the login state you imported in Settings; `data\settings.json` stores proxy settings.

## Platform support and verification

The “tested locally” results below were actually run and checked on this machine (mainland China network, 2026-12-27). Results may vary by region, network and individual post.

| Platform | Video | Images | Caption | Audio | Extraction route | Local test / notes |
| --- | --- | --- | --- | --- | --- | --- |
| Douyin | ✅ | ✅ Galleries | ✅ | ✅ | Public share page SSR + public playback URL | Tested short and direct video links, a 7-second video end to end, and an image post with one WebP image; no cookies needed |
| Bilibili | ✅ | ✅ opus image posts | ✅ | ✅ | yt-dlp + gallery-dl + FFmpeg | Tested a 417-second 360P video, standalone MP3, M4A and an image post; regular videos do not offer images |
| Xiaohongshu | ✅ | ✅ Images (same SSR parser) | ✅ | ✅ | Public note page SSR + direct URLs | Tested a 304.8-second / 640×1138 short-link video; video + MP3 + caption retrieved. Links need a current `xsec_token`; content behind a login wall needs cookies |
| Doubao | — | ✅ Original generated images | ✅ Prompts / conversation text | — | Public share page SSR (`shareInfo` in `data-fn-args`) | Tested link `x8GRRwoq1dGlkJIov`: one 2048×2048 PNG original without watermark + prompt text; also tested a 5-image share, all succeeded |
| YouTube | ✅ | — | ✅ | ✅ | yt-dlp 2026.12.12 + yt-dlp-ejs + quickjs + FFmpeg | With cookies, parsed `gdsUKphmB3Y` (up to 1080P H.264) and `AcTym3OESBI` (formats up to 4050P); a 360P video + cover + caption + 4 subtitle files succeeded. Some videos still require verification without login; use a proxy or `cookies.txt` |
| X / Twitter | ✅ | ✅ Image posts | ✅ | ✅ When there is an audio track | yt-dlp (video) + gallery-dl (images) | Tested a NASA video (with MP3), an animated GIF and a single-image post; mixed video/image posts need the galleries engine available |
| Instagram | ✅ Reels / video | ⚠️ Usually needs cookies | ✅ | ✅ | yt-dlp + gallery-dl | Tested a public Reel; public image posts and carousels usually need a logged-in `cookies.txt` |
| Weibo | ✅ | ✅ | ✅ | ✅ | yt-dlp / gallery-dl / public parsing API fallback | Adapted through the engines; not individually tested locally |
| TikTok | ✅ | ✅ Galleries (gallery-dl) | ✅ | ✅ | yt-dlp + gallery-dl | Adapted through the engines; a proxy is needed when the network is restricted |
| Kuaishou / WeChat Channels | ✅ Fallback | — | ✅ | ✅ Video audio track | Public parsing API `api.bugpk.com` | Free third-party API that may be temporarily unavailable; WeChat Channels only supports `weixin.qq.com/sph/...` share links |
| Other sites | Depends on yt-dlp | Some sites | ✅ Page text | Depends on source | Generic yt-dlp extractor + generic page reader | yt-dlp supports thousands of sites; not verified one by one |

Notes:

- Video quality is limited to what the platform makes **publicly accessible**. After choosing “Best” or a quality cap, if the source only has lower quality, the highest available quality is downloaded and the real resolution is shown when the task finishes (verified by ffprobe, not just the parser label).
- Video encoding prefers H.264: the top entry in the quality menu reflects the highest resolution reachable with H.264; if a site has no H.264 at all (only AV1 / HEVC / VP9), the selected quality is kept and the file is transcoded to H.264 MP4 after download; the step is labelled “Converted to H.264”.
- Video cover: whenever “Video” is selected, the task automatically adds a “Cover” step and saves the original cover as `cover\video_cover.*`; it appears on the result card and in the ZIP (in the `封面` folder). Cover sources include Douyin `video.cover`, Xiaohongshu note/video covers, yt-dlp `thumbnail` / `thumbnails` (Bilibili / YouTube / X / Instagram and others), BugPk fallback cover fields and a generic page’s `og:image`. A cover failure does not affect the video: completed results are kept and the task is marked “Partially completed”.
- For mixed image/video posts (for example X), images and video are selected by default; for video-only posts the “Images” step is skipped automatically and is not treated as a failure.
- One link processes one post. For collections / multi-part links, only the first item is handled by default and the preview says so. Modify the source or extend it if you need whole lists.
- The Doubao platform currently extracts **images generated by Doubao in publicly shared conversations** (`creation_block` / `image_ori_raw` and related fields) and downloads them without the watermark. Text-only conversations, shares containing only reference images uploaded by the user, and videos generated by Doubao are not supported in this release.
- The app does not try to bypass DRM, paywalls or private content; it does not promise to remove platform watermarks and embeds no accounts or cookies.

### Network notes for YouTube / X / Instagram

These platforms may not be directly reachable on some networks, or may trigger human verification or rate limits. If you see `无法连接目标平台` (cannot reach platform), `平台要求人机验证` (human verification required) or `需要登录态` (login required):

1. Open Settings in the top-right corner, enter a proxy such as `http://127.0.0.1:7890` or `socks5://127.0.0.1:1080`, save and retry.
2. If it still fails, export Netscape-format `cookies.txt` with a browser extension (for example *Get cookies.txt LOCALLY*), import it in Settings and retry.
3. `cookies.txt` is equivalent to a login credential. It is stored only in `data\` on this machine; never send it to others. You can remove it from Settings when not needed.

Since v1.0.5, YouTube uses the bundled **yt-dlp 2026.12.12 + yt-dlp-ejs 0.9.0 + quickjs-ng 0.19.0** engines. With valid YouTube cookies, this fixes the SABR/no-direct-URL problem on older yt-dlp for logged-in videos (typical errors: `The page needs to be reloaded` / `Requested format is not available`). If you still hit these errors, make sure you are using the complete latest release, export fresh YouTube cookies, and keep the configured proxy working.

## Screenshots

| Parse preview and options | Extraction result |
| --- | --- |
| ![Parse preview](docs/screenshots/preview.png) | ![Extraction result](docs/screenshots/result.png) |

| Settings and engine status | Mobile |
| --- | --- |
| ![Settings](docs/screenshots/settings.png) | ![Mobile](docs/screenshots/mobile.png) |

Doubao generated image preview:

![Doubao generated image preview](docs/screenshots/doubao.png)

Video cover result:

![Video cover result](docs/screenshots/cover.png)

Dark mode (home and extraction result, v1.0.6):

| Dark home | Dark result |
| --- | --- |
| ![Dark home](docs/screenshots/home-dark.png) | ![Dark result](docs/screenshots/result-dark.png) |

## Project structure

```text
linkpick\
  run.py                 launcher (--check only checks the engines)
  app\
    config.py            paths, engine detection, settings, cookie parsing
    platforms.py         platform detection and badges
    httpkit.py           HTTP, direct downloads, image cache and safe errors
    extract.py           per-platform probing, info building and media operations
    runner.py            job runner, step progress, cancellation
    store.py             job and probe-cache persistence
    server.py            local HTTP server and API
  web\                   no-build single-page frontend (HTML / CSS / JS)
  bin\qjs.exe            bundled quickjs-ng JS runtime (not included in the source repo)
  vendor\                yt-dlp 2026.12.12, yt-dlp-ejs, gallery-dl and pure-Python dependencies (not included in the source repo)
  runtime\               portable embedded Python 3.12 (not included in the source repo)
  tests\                 backend unit tests
  docs\                  platform notes, development docs, screenshots
  启动拾取.bat
  停止拾取.bat
  安装依赖.bat / setup.ps1
  使用说明.txt
  THIRD_PARTY_NOTICES.md
```

The source repository does not include `runtime\`, `vendor\` or `bin\`; they ship only in the Releases portable package. Python dependencies needed from source are listed in `requirements.txt`.

For technical details see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md); for per-platform routes see [docs/PLATFORMS.md](docs/PLATFORMS.md).

## Open-source components and licenses

LinkPick’s own code is released under the MIT License (see [LICENSE](LICENSE)). It uses the following excellent open-source projects as independent engines; thanks to their authors and maintainers:

| Project | Purpose | License |
| --- | --- | --- |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) 2026.12.12 | Main video / audio / subtitle extraction engine (`vendor/yt_dlp`) | Unlicense |
| [yt-dlp-ejs](https://github.com/yt-dlp/ejs) 0.9.0 | YouTube JS challenge solver scripts for yt-dlp | Unlicense AND MIT AND ISC |
| [quickjs-ng](https://github.com/quickjs-ng/quickjs) 0.19.0 | Lightweight JS runtime that executes yt-dlp-ejs (`bin/qjs.exe`) | MIT |
| [FFmpeg](https://ffmpeg.org/) | Muxing, transcoding, audio separation, subtitle conversion | GPL / LGPL (depending on the build) |
| [gallery-dl](https://github.com/mikf/gallery-dl) | Image posts and galleries for X / Instagram / Weibo / TikTok and others | GPL-2.0-or-later |
| [Python](https://www.python.org/) 3.12 embedded | Local runtime | PSF License |
| [requests](https://requests.readthedocs.io/) / [urllib3](https://urllib3.readthedocs.io/) / [certifi](https://certifi.io/) / [idna](https://github.com/kjd/idna) / [charset-normalizer](https://github.com/jawah/charset_normalizer) / [PySocks](https://github.com/Anorov/PySocks) | HTTP requests and cookie support | Apache-2.0 / MIT / MPL-2.0 / BSD / MIT / BSD |

License texts are included in the `licenses\` directory and the full notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The portable build does not bundle FFmpeg / FFprobe by default (the launcher prefers FFmpeg already on the machine and the install script downloads it if missing). The Windows desktop installer bundles a GPL build of FFmpeg / FFprobe and includes `licenses\FFmpeg-GPLv3.txt` and the third-party notices.

The design draws on public practices from these open-source projects: yt-dlp’s format selection and output templates, `gallery-dl`’s `-D/-f/--filter` usage, and community findings about Douyin share-page `_ROUTER_DATA` and Xiaohongshu public note-page `__INITIAL_STATE__`. No external parsing service is a core dependency; BugPk is only an optional fallback for Kuaishou / Channels / Weibo and gives a clear message when it fails.

## Development and testing

```bat
:: unit tests from source (68 tests; with the portable build use runtime\python.exe instead of python)
python -m unittest discover -s tests -v

:: start a development instance with a separate data directory
python run.py --no-open --port 17890 --data data-dev
```

Local verification (2026-12-27): all 42 unit tests passed; API end-to-end tests covered Douyin video / images / short links, Bilibili video / audio / opus, Xiaohongshu video, Doubao single-image / five-image shares, X video / animated GIF / image posts, YouTube video and caption, Instagram Reel, plus settings, cookie import/removal, Range downloads, ZIP, cancellation and retry. A headless Edge run covered desktop and mobile UI interactions and screenshots (0 console errors). The “video + automatic cover” combination passed on all six video platforms (Douyin / Bilibili / X / Xiaohongshu / Instagram / YouTube). v1.0.5 tests: with imported YouTube cookies, `gdsUKphmB3Y` parsed successfully (23 real audio/video formats, up to 1080P) and a complete 360P download succeeded (72,103,370 B, H.264/AAC, 880.1 s) with a cover JPG (213,388 B), caption, 4 SRT subtitle files and a ZIP (72,340,871 B); `AcTym3OESBI` parsed successfully (40 real formats, formats up to 4050P, with H.264 options up to 720P in the UI).

v1.0.7 adds `tests/test_security.py` with 22 security regression tests (68 tests passing in total): CSRF token / Host / Origin rejection, image URL signatures and private-address blocking, re-signing of legacy job covers, cookie subdomain / path boundary matching, and keep-alive safety for rejected requests.

v1.0.8 adds 2 auto-cookie tests (70 tests passing in total). The installed build was verified with the Bilibili login window: anonymous cookies were captured, saved through the CSRF-token-protected API, merged into `cookies.txt`, and the persistent login profile was reused on the next launch; clear-login-cache and uninstall were also exercised.

## Changelog

### v1.0.8 (2027-01-01)

- Added **automatic cookie capture** to the Windows desktop installer:
  - Settings → login cookies (`cookies.txt`) → auto login & get cookies → choose a platform (YouTube / X / Instagram / Xiaohongshu / Bilibili / Douyin / Weibo / TikTok / Doubao). A dedicated login window (embedded WebView2) opens; after logging in, click **Save Cookies**. The app reads that platform's cookies (including HttpOnly) from the window's `CookieManager`, converts them to Netscape format, replaces only that platform's old records in `cookies.txt` (keeping other platforms' cookies), saves through the v1.0.7 `X-LinkPick-Token`-protected API, and the main UI refreshes its cookie status automatically.
  - The login window uses an isolated, persistent WebView2 data directory (`%LOCALAPPDATA%\LinkPick\CookieLogin`, with a fallback next to the data directory if unwritable), so the platform login is remembered and does not need to be repeated next time. Settings offers **清除自动登录缓存** (clear auto-login cache), which clears only the login-window profile and leaves `cookies.txt` untouched.
  - Manual `cookies.txt` import remains; the auto-capture entry is hidden in the portable and browser versions because they have no desktop bridge.
  - Added 2 `AutoCookieTests` assertions (70 unit tests passing); verified on the installed build that the Bilibili login window captures anonymous cookies, saves them through the CSRF-token-protected API, merges them into `cookies.txt`, and reuses the same login profile on the next launch.

### v1.0.7 (2026-12-28)

- Security fixes for the local service (even when bound to loopback, a malicious page in the user's browser must not be able to drive it):
  - Local APIs now require a per-process random **CSRF token** (`X-LinkPick-Token`, injected into the page at startup) plus **Host / Origin / `Sec-Fetch-Site`** checks, blocking cross-site parses, job creation / deletion, settings changes and cookie imports. JSON write endpoints now require `Content-Type: application/json`.
  - `/api/image` now uses **HMAC-signed** temporary URLs (the key lives in `image-signing.key` in the data directory; legacy job covers are re-signed when read). Targets must resolve to public http(s) addresses only: localhost, private, link-local and cloud metadata ranges are rejected, and every redirect hop is re-validated.
  - `cookie_header_for()` honours the Netscape `include_subdomains` flag (host-only cookies no longer reach subdomains) and follows RFC 6265 path boundaries (`/foo` no longer matches `/foobar`).
- Added `tests/test_security.py` (22 tests); the suite now has **68 tests**.
- Fixed the malformed v1.0.6 release checksum asset `LinkPick-v1.0.6-SHA256SUMS.txt`: it previously contained PowerShell object text and now uses standard `SHA256  filename` lines.

### v1.0.6 (2026-12-28)

- Added a **dark mode** (web UI and Windows desktop installer):
  - A new moon / sun button in the top-right corner toggles the theme. By default it follows the system `prefers-color-scheme`; manual choices are saved in `localStorage` (key `linkpick-theme`) and survive reloads, restarts and multiple tabs. `?theme=dark` / `?theme=light` temporarily force a theme (a manual toggle removes the parameter and persists the choice).
  - `web/app.css` now has semantic tokens (`--on-ink`, `--on-accent`, `--shadow-color`) and a full dark override layer covering the top bar, input card, parse preview and type cards, job queue, progress and status pills, video / cover / audio / caption result cards, empty states, how-to cards, settings dialog, cookie section, engine list and toasts.
  - Desktop app: `LinkPick.exe` receives theme messages from WebView2, switches the native title bar to dark via DWM, and syncs the window / WebView2 background and loading text to avoid a white flash.
  - Added 4 `ThemeAssetTests` assertions (46 unit tests passing); headless Edge verified light / dark home screenshots, dark result cards, toggle → localStorage → reload persistence, and the `?theme=` override plus clearing on manual toggle; the v1.0.6 installer was re-tested with silent install, launch, a real extraction (Douyin video + cover + caption) and uninstall.

### v1.0.5 (2026-12-27)

- Added the **Windows desktop installer** (`LinkPick-v1.0.5-Setup.exe`, about 136 MB): a native WebView2 window that does not open a browser or show a console; bundles FFmpeg / FFprobe and all runtime dependencies; installs to `%LOCALAPPDATA%\Programs\LinkPick` by default with no administrator rights. The app icon is now a cat and the company name is `Wa0g21f6N`.
- Fixed failures when parsing some YouTube videos while logged in with cookies (in v1.0.3 this appeared as `The page needs to be reloaded.` and was misclassified as a generic `ENGINE` error):
  - Upgraded the engine to **yt-dlp 2026.12.12**, shipped as the Python module `vendor/yt_dlp`; added **yt-dlp-ejs 0.9.0** and **quickjs-ng 0.19.0** (`bin/qjs.exe`, about 1.9 MB);
  - `extract._ytdlp_base()` now uses `runtime\python.exe -m yt_dlp` and automatically appends `--js-runtimes quickjs:<bin\qjs.exe>`, letting yt-dlp-ejs solve YouTube’s JS challenges and obtain direct URLs;
  - Classified YouTube account-only errors such as `The page needs to be reloaded`, `Requested format is not available` and SABR-only as `VERIFY`, with a clear hint to export fresh cookies, check the engine and JS runtime, or switch proxy;
  - Fixed multiple LinkPick instances being able to listen on the same port on Windows: `_LinkPickServer.allow_reuse_address = False`; a second launch now reuses the running instance, so settings, cookies and tasks no longer randomly land in different data directories;
  - Updated `setup.ps1`, engine status display, third-party notices and license files; added 4 tests (module/JS runtime, `_ytdlp_base`, SABR error classification, single-instance listener), 42 tests passing.
- Note: the v1.0.4 “automatic fallback to alternative clients” experiment was reverted (it did not help with videos that force login). This release solves it by upgrading yt-dlp and bundling a JS runtime. All v1.0.3 video-cover features are fully retained.

### v1.0.3 (2026-12-27)

- Added **video cover** extraction: selecting a video automatically adds a cover step, saves `cover\video_cover.jpg / .webp / .png`, adds a cover preview and a “Download cover” button on the result card, and adds a `封面` folder to ZIP archives.
- Cover sources per platform:
  - Douyin: `video.origin_cover` / `video.cover` / `video.big_thumbs` / `dynamic_cover`;
  - Xiaohongshu: the first image in `imageList` plus `video.image` / `video.cover`;
  - yt-dlp platforms (Bilibili, YouTube, X, Instagram, Weibo, TikTok and others): `thumbnail` + `thumbnails`, preferring higher resolution;
  - BugPk fallback and generic pages: `cover` / `thumbnail` / `og:image`.
- Cover downloads support automatic fallback across candidates and image magic / Content-Type validation; a cover failure affects only the cover step and keeps videos and other completed content.
- Added 4 cover-related tests, 38 unit tests total. All six platform flows tested:
  - Douyin: 540×720 WebP cover (22 KB)
  - Bilibili: 2560×1440 JPG cover (366 KB)
  - X: 1200×675 JPG cover (57 KB)
  - Xiaohongshu: 640×1138 JPG cover (101 KB)
  - Instagram: 720×1280 JPG cover (165 KB)
  - YouTube: 1280×720 WebP cover (28 KB)

### v1.0.2 (2026-12-27)

- Added the **Doubao** platform: paste a public share link (`https://www.doubao.com/thread/…`) to extract images generated by Doubao in the conversation, prompt text and a ZIP.
  - Reads `message_snapshot` from `shareInfo` in the SSR `<script data-fn-args>` and parses `creation_block.creations`;
  - Prefers `image_ori_raw` (no watermark), falling back through `image_ori` / `image_preview` / `image_thumb`, and supports multiple generated images at once;
  - Handles Doubao’s first anonymous response returning only an empty shell and requiring a retry with the returned `ttwid` cookie before share data is served; a temporary Session handles this during probing;
  - `文案.txt` automatically includes the title, author, share time and full generation prompt.
- Added 3 Doubao parsing unit tests, 34 unit tests total.
- Real tests: specified link `x8GRRwoq1dGlkJIov` returned one 2048×2048 PNG original (5,583,970 bytes, without the “豆包 AI 生成” watermark); another public share `xQS14V3avgSHhYMUx` returned five PNG originals in one run. Desktop UI parsing, extraction, lightbox and download flows passed.

### v1.0.1 (2026-12-27)

- Fixed Bilibili and similar sites where “Best quality” selected an AV1-encoded MP4 that Windows’ built-in player / some editors could not open:
  - Video downloads prefer **H.264 (AVC) video + AAC/M4A audio in MP4**;
  - When the source has no H.264 at all, it is transcoded to H.264 MP4 and the step is labelled “Converted to H.264”;
  - The quality menu shows the highest quality reachable with H.264, avoiding promises of incompatible higher-quality codecs.
- Unit tests increased to 31 (new codec selection and menu quality regression tests).
- Already-downloaded files affected by the issue were re-extracted as H.264 and replaced.

## FAQ

**Parsing spins forever or reports a network failure?**

Check that the launcher window is still running. 404 / timeout errors usually mean this network cannot reach the target platform; configure a proxy in Settings first. For YouTube human verification, importing browser cookies usually works best.

**Xiaohongshu says “unavailable or deleted”?**

First copy a fresh link from the app via “Share → Copy link” so it includes the latest `xsec_token`; if the page requires login, import a `cookies.txt` containing `xiaohongshu.com` in Settings.

**Instagram image posts / some X posts fail?**

Instagram image posts usually require login. X image posts rely on gallery-dl; if they fail, check that the engine status is green, or import cookies for `x.com`.

**No subtitles downloaded?**

Check whether the preview says subtitles are supported. YouTube’s subtitle endpoint may return 429; the task still keeps the caption, video and other completed content, and you can retry later.

**Need to free disk space?**

Delete a task from its card (this also deletes the task folder), or exit the app and manually delete unneeded task folders under `data\jobs\`. `data\cache\` can be safely cleared.

**How to reset completely?**

Exit the app and delete `data\jobs\`, `data\cache\`, `data\settings.json` and `data\cookies.txt` (this clears history, settings and login state).

---

Please only extract publicly accessible content you have the right to save, and respect original authors and platform rules.
