# 开发说明

## 技术栈与设计目标

- **零外部服务**：后端只使用 Python 标准库 + vendor 中的 requests；前端是无构建步骤的原生 HTML / CSS / JS，离线可用。
- **便携运行时**：`runtime\` 为 Python 3.12.10 嵌入版；`python312._pth` 已加入 `..\vendor` 与 `..`，可直接运行 `runtime\python.exe run.py`。
- **引擎隔离**：yt-dlp、FFmpeg、gallery-dl 都以独立子进程运行，解析元数据与下载媒体分离；错误统一经 `extract.classify_engine_error()` 转为带中文提示的 `AppError`。
- **本地优先**：服务只监听 `127.0.0.1:17890`；任务、文件、Cookie、设置全部保存在 `data\`；删除任务按任务目录处理，不触碰其他路径。
- **失败可解释**：错误对象包含 `code`、`message`、`hint` 和截断后的 `detail`；界面把「下一步怎么做」直接展示给用户。

## 目录结构

```text
app\
  config.py     路径常量、引擎定位、settings.json、cookies 解析、子进程环境
  platforms.py  平台键、中文名、徽标、短链域名、Referer
  httpkit.py    AppError / JobCancelled、requests 封装、流式下载、图片缓存
  extract.py    探测路由、各平台解析器、ffprobe、媒体下载函数
  runner.py     per-job 上下文、子进程跟踪、步骤状态机、结果登记、取消/重试
  store.py      probes / jobs 的原子 JSON 持久化（Windows 读-替换竞态重试）
  server.py     API 路由、静态文件、Range、ZIP、Cookie/设置接口
web\            index.html / app.css / app.js / favicon.svg / manifest
tests\          test_core.py（unittest）
```

## 一次提取的生命周期

1. `POST /api/parse`
   - `extract.extract_urls()` 从输入中取第一条 URL。
   - `extract.probe_url()` 按平台选择路线，返回内部 probe（含 `_media` 直链）。
   - `store.save_probe()` 写入 `data\cache\probes\<id>.json`（内存 LRU + 80 个文件上限，24h 过期）。
   - 响应前用 `build_public_probe()` 去掉内部字段，把封面换成 `/api/image?...` 本地代理地址。
2. `POST /api/jobs` 校验类型与能力后，`store.create_job()` 创建 `data\jobs\<id>\` 与 `job.json`，`JobManager.start()` 启动 daemon 线程。
3. `runner._run_job()`
   - 刷新 probe（抖音 / 小红书 / 接口类直链会过期，必须重新读取）。
   - 按 `video → photos → audio → caption` 顺序执行；每一步可以 `done / skipped / failed`。
   - 单步失败不会阻止其余步骤（例如视频失败仍可拿文案 / 音频）；全部完成后根据是否失败步骤给出 `done / partial / error`。
   - 进度权重按所选类型归一化；yt-dlp 的进度行以 `@@PROGRESS@@pct|speed|eta` 形式流式读取。
   - `ctx.cancel()` 置位取消事件并由 `taskkill /T /F` 终止当前子进程；探测阶段为同步调用，取消会在探测返回后生效。
4. 前端每 800ms 轮询 `GET /api/jobs`（仅当存在 active 任务），按 `updated_at` 等字段判断是否重绘。

### 步骤细节

| 步骤 | 实现 |
| --- | --- |
| 视频 | 抖音 / 小红书 / 接口类走 `download_douyin_video` / `download_xhs_video` / `_direct_video`；其他走 `download_video_ytdlp`。yt-dlp 选择器用 `_video_format_selector()` 优先 H.264/AAC MP4；下载后统一 ffprobe 校验，并由 `ensure_h264_compatible()` 对非 H.264 结果自动转码；记录真实宽高、时长、编码 |
| 封面 | 选择视频且 probe 有封面时自动加入；`extract.download_cover()` 按 `_cover_candidates` 顺序下载封面原图（最多 8 个候选，校验 magic/Content-Type），输出 `cover/video_cover.*`，`add_result("cover")`；失败不影响视频等其它结果 |
| 图片 | 抖音 / 小红书 / 豆包走各自 SSR 解析出的图片 URL 列表（`download_images_direct`）；X / Instagram / 微博 / TikTok / B站 opus 走 `gallery-dl -D photos -f "{num:03d}_{filename}.{extension}" --filter "extension.lower() in (...)"`；页面 meta 图走直链 |
| 音频 | 若视频步骤成功，先 `ffmpeg -vn -map 0:a:0` 分离；失败或只取音频时，接口类重新下载视频再分离，yt-dlp 类走 `-x --audio-format mp3|m4a --audio-quality 0` |
| 文案 | `write_caption()` 写带 BOM 的 UTF-8 `文案.txt`；若 probe 声明存在字幕，执行 `yt-dlp --skip-download --write-subs --write-auto-subs --sub-langs ... --convert-subs srt`，失败只记日志并跳过 |

## HTTP API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health?refresh=1` | 引擎可用性与版本，前端顶栏状态 |
| GET | `/api/settings` | 代理、Cookie 信息、引擎、路径 |
| PUT | `/api/settings` | `{proxy}`；服务端校验 http/https/socks4/socks5 |
| POST | `/api/cookies` | `{filename, content}`；校验 Netscape 7 列格式，保存 `data\cookies.txt` |
| DELETE | `/api/cookies` | 移除 Cookie 文件 |
| POST | `/api/parse` | `{input}` → 公开 probe（含 `probe_id`） |
| POST | `/api/jobs` | `{probe_id, types, quality, audio_format}` → 任务 |
| GET | `/api/jobs` | 最近 40 条任务（不含 logs） |
| GET | `/api/jobs/<id>` | 单任务 |
| POST | `/api/jobs/<id>/cancel` | 取消 |
| POST | `/api/jobs/<id>/retry` | 用原链接与选项新建任务（会刷新直链） |
| DELETE | `/api/jobs/<id>` | 删除任务记录与目录（运行中返回 409） |
| POST | `/api/jobs/<id>/open-folder` | Windows 用 `os.startfile` 打开资源管理器 |
| GET | `/api/jobs/<id>/files/<idx>?inline=1` | 按结果索引取文件，支持单段 Range / HEAD |
| GET | `/api/jobs/<id>/zip` | 按类别分目录打包；结果变化后自动重建 |
| GET | `/api/image?url=&ref=` | 远程封面代理 + 本地缓存（`data\cache\images`），避免跨域 / 防盗链 |

API 不暴露绝对文件路径下载，只能通过任务内结果索引访问；`_resolve_result_path()` 验证目标位于任务目录内。

## 引擎定位顺序

`config.py` 中按以下顺序定位引擎：

- yt-dlp（v1.0.5 起优先）：内置 `vendor\yt_dlp` Python 模块（2026.12.12），由 `runtime\python.exe -m yt_dlp` 调用；仅在模块缺失时回退传统可执行文件：`LINKPICK_YTDLP` → `bin\yt-dlp.exe` → PATH → `C:\zzml\app\yt-dlp\yt-dlp.exe` → `~/.local/bin/yt-dlp`
- JS 运行时：`LINKPICK_JS_RUNTIME` → `bin\qjs.exe` → `bin\node.exe` → PATH 的 `qjs` / `node`；当前随包是 quickjs-ng 0.19.0，用于 yt-dlp-ejs 的 YouTube JS 挑战求解
- ffmpeg / ffprobe：`LINKPICK_FFMPEG` / `LINKPICK_FFPROBE` → `bin\` → PATH → `C:\zzml\app\yt-dlp\` → 与已找到 ffmpeg 同目录

**子进程环境**：`config.CHILD_ENV` 把 `TEMP` / `TMP` 指向 `data\tmp`。这是实测发现的重要细节：复制到项目目录的 PyInstaller 打包版 yt-dlp 在部分 Windows 环境中无法使用用户的漫游 Temp 目录，会报 `Could not create temporary directory!`；改到项目自己的数据目录后稳定。

## 前端说明

- `app.js` 用一个 `state` 对象和纯函数模板渲染；所有来自 probe / job / 平台文案的文本先经 `esc()`。
- 文案通过 `fetch(fileUrl)` 按需加载，缓存于 `state.textCache`（`Map<url, text>`）；展开状态保存在 `state.captionExpanded`。
- 解析后自动把「已勾选类型」同步到 `state.selected`；选项切换或 `quality` 变化只重绘预览卡片。
- 仅在存在 active 任务时轮询（800ms），无任务时停止；取消后 300ms 再拉一次确保终态。
- `dialog#settingsModal` 为原生模态；Cookie 先暂存在前端 `pendingCookies`，点保存时才提交；拖拽与文件选择共用 `readCookieFile()`。
- 图片灯箱为 `#lightbox` 固定层，支持键盘 Esc / ← / →、下载原图、点击遮罩关闭。
- 响应式断点：1120px 隐藏首页拼贴，900px 单列预览与说明区，760px 步骤卡纵向，640px 移动布局（两列内容卡、全宽按钮、底部灯箱导航）。

## 测试

```bat
:: 单元测试
runtime\python.exe -m unittest discover -s tests -v
```

覆盖：分享文案 URL 提取、平台识别、错误分类、计数解析、文件名、yt-dlp 与 gallery-dl 元数据构建、JS 状态 / XHS 笔记查找、`_ROUTER_DATA` 查找、页面 meta、文案输出、Cookie 校验与域匹配、代理校验。

本机还执行过手工与脚本化验收（2026-12-27）：

- API 端到端：抖音（直链 / 短链 / 图集）、B站（视频 / 独立 MP3 / M4A / opus 图文）、小红书（短链视频）、X（视频 / 动图 / 图片帖）、YouTube（视频 + 文案，字幕 429 自动跳过）、Instagram Reel；v1.0.5 追加 YouTube 带 cookies：`gdsUKphmB3Y` 完整 360P 视频 + 封面 + 文案 + 4 份字幕 + ZIP 与 `AcTym3OESBI` 解析（见 PLATFORMS.md）。
- 设置：代理保存 / 非法值 / 重置，Cookie 上传 / 非法格式 / 生效 / 删除。
- 任务：取消运行中的 1080P 任务并确认进程被终止；取消后重试成功；ZIP、Range 206、HEAD 200。
- 界面：无头 Edge CDP 对桌面 1440×1050 与移动 390×844 完成解析 → 预览选项 → 提取 → 播放 / 灯箱 / 复制 → 设置弹窗的交互回归；捕获 0 条控制台 error。

## 新增平台 / 调整解析

1. 在 `platforms.py` 增加平台键、名称、徽标、主机后缀与 Referer。
2. 在 `extract.py` 的 `probe_url()` 中为该平台选择路线：
   - 若 yt-dlp 已支持，通常无需新增代码；
   - 若为公开页 SSR 或独立接口，新增 `_probe_xxx()` 返回内部 probe（必须含 `capabilities`、`_media`、`_cover_remote`、`_ref`），再在 `runner.py` 对应步骤增加下载分支。
3. 新增错误映射关键词时放在 `classify_engine_error()` 对应分组，避免把限流误判为网络或登录。
4. 在 `tests/test_core.py` 增加离线构造数据测试；若平台可达，再补充 `docs/PLATFORMS.md` 的实测记录。

## 打包发布

发布包（`LinkPick-v1.0.5-portable.zip`）包含：

- `app\`、`web\`、`tests\`、`docs\`（含截图）、`bin\qjs.exe`、`vendor\`（含 `yt_dlp` 2026.12.12、`yt_dlp_ejs` 0.9.0、gallery-dl 等）、`runtime\`、`licenses\`、启动脚本与安装脚本；
- 不包含 `data\`（运行后自动创建）、`_scratch\`、`__pycache__`、`.pyc`；
- FFmpeg 二进制不默认打包：启动器优先找本机已有 FFmpeg，缺失时用 `安装依赖.bat` 下载到 `bin\`。发布包约 30–35 MB；quickjs-ng 是轻量运行时（约 1.9 MB），不需要打包 Node.js。

若需完全离线交付到另一台电脑，把本机的 `ffmpeg.exe` 与 `ffprobe.exe` 复制到 `bin\` 即可（需保留其 GPL/LGPL 许可与源码获取说明）。

## 安全与边界

- Web 服务只绑定 `127.0.0.1`，没有远程访问认证，请不要把端口暴露到公网。
- `cookies.txt` 明文保存在 `data\` 是本地工具的有意取舍；界面提示其敏感性，并支持随时移除。
- 直接下载器会校验媒体类型与 ffprobe 结构；图片下载后检查大小与 magic/Content-Type，避免把跳转错误页当成图片保存。
- 若以后开放局域网访问，需要增加认证、CSRF 防护，并对 `/api/image` 与 `file://` / 内网地址做更强的 SSRF 限制。

## v1.0.5 YouTube 引擎升级与单实例修复

- 背景：v1.0.3 随包 yt-dlp 2026.08.19 对带账号 cookies 的 YouTube 视频会进入 SABR-only 流式实验，拿不到直链，报 `The page needs to be reloaded.` 或 `Requested format is not available`；旧版错误分类只落到通用 `ENGINE`。
- 引擎：`vendor/yt_dlp` 升级为 PyPI wheel **yt-dlp 2026.12.12**，同时放入 `yt-dlp-ejs 0.9.0` 与 `bin/qjs.exe`（quickjs-ng 0.19.0）。
- `extract._ytdlp_base()`：当 `config.ytdlp_module_available()` 时命令前缀为 `[sys.executable, "-m", "yt_dlp"]`；检测到 `config.js_runtime_path()` 后追加 `--js-runtimes quickjs:<path>`（Node 则 `node:<path>`），保留 cookies、proxy 等参数。
- `config.py`：新增 `ytdlp_module_available()`、`ytdlp_version()`、`js_runtime_path()`；`get_engines()` 优先报告内置模块版本与路径，并附带 `javascript` 路径；旧 `ytdlp_path()` 仅作为兼容回退。
- `classify_engine_error()`：在 `platform == "youtube"` 时把 `the page needs to be reloaded`、`requested format is not available`、`sabr streaming` 等归类为 `VERIFY`，提示重新导出 cookies、确认完整发布包的引擎/JS 运行时或切换代理。
- 单实例：`app/server.py` 的 `_LinkPickServer.allow_reuse_address = os.name != "nt"`。Windows 上关闭端口复用后，第二个实例绑定 17890 会触发原有「端口已被占用，直接打开已有地址」分支，避免两个数据目录随机响应请求导致 cookies / 设置错位。
- 打包：`setup.ps1` 不再下载 `yt-dlp.exe`，改为检查 `vendor\yt_dlp` 并在缺少 `bin\qjs.exe` 时下载 quickjs-ng；`THIRD_PARTY_NOTICES.md` 与 `licenses/` 增加 yt-dlp-ejs、quickjs-ng 及 yt-dlp 许可证。
- 测试（共 42 项）：`test_ytdlp_module_and_js_runtime_present`、`test_ytdlp_base_uses_python_module_and_quickjs`、`test_youtube_missing_direct_formats_error`、`test_windows_second_server_instance_is_refused`。
- 实测：带 cookies 解析 `gdsUKphmB3Y` 成功（23 个真实音视频格式，最高 1080P），完整任务 `video + cover + caption` 成功：360P H.264/AAC 视频 72,103,370 B、封面 JPG 213,388 B、文案 + 4 份字幕、ZIP 72,340,871 B；`AcTym3OESBI` 解析成功（40 个真实格式，最高 4050P 档位，界面 H.264 可选最高 720P）。

## v1.0.3 视频封面

- `_finalize_probe()` 统一收集每个平台 probe 的 `_cover_candidates`（来自各 probe 的封面字段，回退 `_cover_remote`），计算 `has_cover = has_video && bool(candidates)`，并写入公开字段 `has_cover` 与 `capabilities.cover`；`build_public_probe()` 自动去掉内部候选列表。
- 各 probe 的候选来源：
  - `_build_from_ytdlp()`：`thumbnail` 优先，再合并 `eff/raw_info.thumbnails` 中所有 URL（按 `preference` 和宽高面积降序去重）；
  - `_probe_douyin()`：`origin_cover` → `cover` → `big_thumbs` → `dynamic_cover` → `thumb`，不再把视频播放地址误当封面；
  - `_probe_xhs()`：视频笔记封面 `image_urls[0]` + `video.image` + `video.cover`，并过滤 mp4/m3u8 流；
  - `_probe_bugpk()`：`cover/pic/thumbnail/cover_url`（字符串或数组）→ 首张图；`_probe_meta()`：`og:image/twitter:image`。
- `server._validate_options()`：允许客户端选择 `cover`；只要选择了 `video` 且 probe 存在封面（`caps.cover` 或旧 probe 的 `_cover_remote`），自动把 `cover` 插入 `types` 的视频之后；纯图片/豆包分享不会加封面步骤。`_handle_retry()` 对 `doubao-ssr` 也重新读取 probe。
- `runner.py`：`STEP_ORDER = ["video","cover","photos","audio","caption"]`，`BASE_WEIGHTS` 增加 `cover: 7`；封面分支在视频之后运行。封面失败时 `first_error` 汇总为 partial，已完成的结果保留。
- 前端 `web/app.js`：`TYPE_META`/`TYPE_ORDER`/`CATEGORY_ORDER` 增加 `cover`；视频类型卡显示「含封面」，选项下方提示「会同时保存视频封面原图」，汇总显示「视频、封面」；结果区在视频下方渲染封面卡片（覆盖封面与图片的灯箱画廊）并提供「下载封面」。`web/app.css` 新增 `.cover-box` 等样式，移动端自动换行。
- 测试：`test_cover_candidate_helpers`、`test_ytdlp_thumbnail_candidates`、`test_video_without_thumbnail_has_no_cover`、`test_cover_auto_added_only_with_video`；同时把豆包 capability 断言更新为含 `cover: False`。总计 38 项。
- 实测：六平台全流程（抖音 / B站 / X / 小红书 / Instagram / YouTube）均获得合法封面（JPG/WebP，详见 PLATFORMS.md）；封面失败/无封面场景由单元测试覆盖。

## v1.0.2 豆包生图支持

- 平台识别：`platforms.py` 新增 `doubao`（hosts `doubao.com`，mark「豆」，色彩 `#3b5bfd`）；`index.html` 首页平台标签与输入提示同步加入豆包。
- 路由：`probe_url()` 中 `platform == "doubao"` 直接走 `_probe_doubao()`，不进入 yt-dlp / gallery-dl / BugPk。
- `_probe_doubao()`：
  - 校验路径包含 `/thread/<id>`；
  - 使用临时 `requests.Session()` 保留首次响应写入的 `ttwid` Cookie，最多请求 5 次（间隔 0.65 s）；同时把用户 `cookies.txt` 中匹配的 Cookie 合并进 Cookie 头；
  - 从 SSR `<script data-fn-args>` 的 `shareInfo`（或 `_ROUTER_DATA` 回退）解析数据；`_build_doubao_probe()` 输出 `source="doubao-ssr"`、`_media.doubao.images`（每张图的候选 URL 优先级列表）与 `image_count`。
- `runner.py`：`needs_refresh` 加入 `"doubao-ssr"`（豆包直链有时效签名，任务开始时会重新读取分享页）；图片步骤识别 `source == "doubao-ssr"`，调用 `download_images_direct(..., prefix="doubao", Referer="https://www.doubao.com/")`，输出 `doubao_01.png` 等；视频/音频步骤因能力为 false 自动跳过；文案步骤写出 `文案.txt`（含提示词）。
- 豆包页面特点：首次匿名请求只返回空壳，必须带回 `ttwid` 再请求一次；因此豆包使用临时 Session，而共享 httpkit 的 `fetch_html` 仍保持「每次清 Cookie、避免跨站泄漏」的默认策略。
- 测试：`DoubaoProbeTests` 覆盖脚本属性解析、同一图去重、多图与提示词提取、JSON 字符串 block 兼容、无水印 raw 优先、无生成图片时返回 `NO_MEDIA`；`test_platform_detection` 增加豆包链接。共 34 项单元测试。
- 实测：指定单图链接 → 1 张 2048×2048 PNG 原图 + 文案 + ZIP；五图分享 → 5 张 PNG；桌面端无头 Edge 解析预览（图片/文案默认选中，视频/音频置灰）、结果卡片 2048×2048 加载、灯箱打开与下载正常，0 控制台错误。

## v1.0.1 编码兼容性修复

- 问题：B 站 `BV14uCWzqEe4` 的旧提取选择了 `bv*[ext=mp4]` 下的 AV1 视频（format `100026`）+ AAC 音频，输出是合法的 `av01` MP4（1920×1080，181.5 s，13.4 MB），但 Windows 自带播放器无法解码，用户侧表现为“下载完打不开”。
- 修复一：`_video_format_selector()` 优先 `vcodec^=avc1` 的 MP4 + `ba[ext=m4a]`，再逐级回退；质量上限正确传递到每个候选。
- 修复二：`_build_from_ytdlp()` 优先用 AVC 格式的 height 集合计算 `max_height`，没有 AVC 才回退到所有编码；因此 UI 的「最佳画质」不会再承诺实际会下载为 AV1 的更高档位。
- 修复三：`ensure_h264_compatible()` 是最后防线。下载后若 ffprobe 的 `vcodec` 不是 `h264`，用 FFmpeg 转码为 H.264 + AAC，`+faststart`，删除旧文件并更新结果元数据；转码失败保留原文件。对 `_direct_video`（抖音 / 小红书 / 接口直链）与 `download_video_ytdlp` 都生效。
- 回归：`tests/test_core.py` 新增 `test_avc_first_format_selector`、`test_bilibili_av1_not_promoted_over_avc`、`test_only_av1_site_still_offers_4k`，共 31 项测试。
- 验证：同一 B 站视频重新提取后选择 `30080+30280`，ffprobe 为 `h264 / avc1`，1920×1080，音频 AAC；旧任务文件与 Downloads 中的旧文件均已替换。

## v1.0.6 深色主题

- 设计：`web/app.css` 保留原有浅色变量，并新增语义 token：`--on-ink`（墨色底上的反白文字，深色模式翻转为深色文字）、`--on-accent`（橙 / 绿 / 黄等强调色上的固定深色文字）、`--shadow-color`（硬阴影颜色，深色模式为黑色）。基础样式中局部 `box-shadow: … var(--ink)` 统一改为 `var(--shadow-color)`；强调色背景组件（品牌标、导航计数、主按钮、类型图标、音频 / 设置图标、空状态卡、悬停态图标按钮）文字改用 `var(--on-accent)`；墨色底组件（导航激活态、筛选 / 分段按钮激活态、选中复选框、格式勾选、输入框清除按钮悬停）文字改用 `var(--on-ink)`。
- 深色变量集中在 `app.css` 末尾 `html[data-theme="dark"]` 块：纸张 / 卡片 / 墨色 / 分隔线 / 强调色 / 阴影，以及顶部栏、输入卡、解析预览与类型选项、状态徽标、步骤药丸、通知、音频 / 封面 / 文案结果卡、文件 chip、空状态、howto 卡片、设置弹窗、Cookie 区域、引擎列表、Toast 等 40+ 组件的深色覆盖。主视觉拼贴、平台的品牌色与灯箱保持固定配色。
- `index.html`：`<meta name="color-scheme" content="light dark">`；`<head>` 内联脚本在首帧前按 `?theme=` → `localStorage["linkpick-theme"]` → `prefers-color-scheme` 的顺序设置 `document.documentElement.dataset.theme`，避免闪烁；桌面版同时通过 `window.chrome.webview.postMessage("linkpick-theme:<theme>")` 通知原生外壳。
- 右上角新增 `#themeToggle`（月亮 / 太阳图标，`aria-pressed` 表示是否深色）；`app.js` 的 `preferredTheme() / applyTheme() / setTheme() / initTheme()` 负责图标、按钮标签、`<meta name="theme-color">` 同步，`localStorage` 持久化，未手动选择时跟随系统主题变化，多标签页 `storage` 事件同步。手动切换会移除 URL 中的 `?theme=` 参数并写入 `localStorage`。
- 桌面外壳 `LinkPick.exe`（WinForms + WebView2）：注册 `CoreWebView2.WebMessageReceived` 接收 `linkpick-theme:dark|light`，调用 `DwmSetWindowAttribute(hwnd, 20/19, …)` 切换原生深色标题栏，并同步窗口 / WebView2 背景与加载文字颜色。
- 测试：`tests/test_core.py` 新增 `ThemeAssetTests`（按钮 / 图标 / 引导脚本、深色变量块、语义 token、无 `box-shadow … var(--ink)` 残留、主题控制器与外壳消息、版本一致性）；无头 Edge 截图验证浅色 / 深色首页与深色结果页；CDP 验证切换 → `localStorage` → 刷新保持、`?theme=dark` 临时覆盖与手动切换清参。

## v1.0.7 本地服务安全加固

- **CSRF 防护**：`server.State` 为每个服务实例生成随机 `csrf_token`（`secrets.token_urlsafe(32)`），`_serve_static` 在返回 `index.html` 时替换 `__CSRF_TOKEN__` 占位符；`web/app.js` 的 `api()` 读取 `<meta name="linkpick-token">` 并自动附加 `X-LinkPick-Token` 请求头（`hmac.compare_digest` 校验）。
- **请求边界**：`Handler._guard_request()` 校验 `Host` 只允许 `localhost` / `*.localhost` / IP 字面量（阻止 DNS rebinding 域名），校验 `Origin` 必须与 `Host` 同源、`Sec-Fetch-Site` 不得为 `cross-site`。除 `/api/health`、`/api/image`、`/api/jobs/<id>/files/...` 与 `/api/jobs/<id>/zip` 这些浏览器媒体直连路径外，所有 `/api/*` 都要求有效 Token；`_read_json()` 强制 `Content-Type: application/json`（否则 415）。
- **图片代理**：`httpkit.image_proxy_url()` 生成带 `sig` 的 `/api/image?url=…&ref=…&sig=…`；`config.sign_image_url()` 使用保存在数据目录 `image-signing.key` 的 32 字节随机密钥做 HMAC-SHA256（截取 32 位十六进制）。`server` 在抓取前调用 `config.verify_image_signature()` 验签；`httpkit.validate_remote_target()` 对 URL 协议、userinfo、localhost、内网 / 回环 / 链路本地 / 组播 / 保留地址和所有 DNS 解析结果逐一检查，`_request_remote_image()` 手动逐跳处理重定向并在每一跳前重新校验。校验在图片缓存读取之前执行，旧缓存不能绕过限制。`store.public_job()` 通过 `resign_image_proxy_url()` 为 v1.0.6 及更早任务的 `cover` 地址自动重签名。
- **Cookie 匹配**：`config._cookie_domain_matches()` 严格按 `include_subdomains` 标志决定是否允许子域（host-only Cookie 只匹配精确主机）；`_cookie_path_matches()` 按 RFC 6265 边界匹配：cookie 路径 `/foo` 可匹配 `/foo`、`/foo/`、`/foo/bar`，不匹配 `/foobar`；`secure` 标记仍只在 HTTPS 下发送。
- **测试**：新增 `tests/test_security.py` 共 22 项（Cookie 域名 / 路径 / Secure、图片目标校验与 DNS 混合解析、重定向到内网拦截、旧缓存绕过、签名篡改、旧任务封面重签名、真实本地 HTTP 服务的 Token / Origin / Host / Content-Type / 免令牌媒体路径校验，以及被拒绝的 POST 请求不会破坏 keep-alive 连接）；单元测试合计 68 项全部通过。
- **发布校验**：`LinkPick-v1.0.6-SHA256SUMS.txt` 修复为标准 `SHA256  文件名` 行格式（此前生成脚本误把 `Get-FileHash` 对象整体插入字符串）。

## v1.0.8 自动登录获取 Cookies（桌面安装版）

- **入口**：设置弹窗的「登录态 cookies.txt」区域新增 `#cookieAuto`，仅在检测到 WebView2 桌面桥接（`window.chrome.webview`）时显示；`#autoCookieBtn` 展开 9 个平台按钮（YouTube / X / Instagram / 小红书 / 哔哩哔哩 / 抖音 / 微博 / TikTok / 豆包），点击后 `postMessage("linkpick-open-cookie-login:<id>")`；「清除自动登录缓存」发送 `linkpick-clear-cookie-login`。
- **外壳（`shell/Program.cs`）**：
  - `CookieLoginPresets` 保存每个平台的登录页、用于查询 Cookie 的 URL 列表与域名后缀白名单；
  - `CookieLoginForm` 是独立 WinForms 登录窗口（工具栏 + WebView2），使用**独立且持久**的 WebView2 数据目录 `<stateRoot>\CookieLogin`（状态目录不可写时回退到 appDir\LinkPickData\CookieLogin），平台登录态因此能跨应用重启保留；
  - 点击「保存 Cookies」时对每个平台 URL 调用 `CoreWebView2CookieManager.GetCookiesAsync(url)`，按域名白名单过滤并用 `domain\u0009path\u0009name` 去重，输出 Netscape 7 列（domain、include_subdomains、path、secure、expires、name、value）；HttpOnly Cookie 以 `#HttpOnly_` 前缀保留；`Expires` 在该 SDK 为 `DateTime`（会话 Cookie 用 `IsSession` 判断并写 0）；
  - 保存前读取现有 `cookies.txt`，删除与本次平台域名匹配的旧行，保留其他平台行后追加新行，再以 JSON `{"content": ...}` POST 到 `/api/cookies`，携带从主页面 `<meta name="linkpick-token">` 读取的 `X-LinkPick-Token`（满足 v1.0.7 CSRF 校验）；
  - 保存成功后关闭登录窗口，主窗口向页面发送 `linkpick-cookies-updated`；页面刷新设置并重绘 Cookie 状态。清除登录缓存会删除 `CookieLogin` 目录并返回 `linkpick-cookie-login-cleared` / `...-failed`；
  - 测试钩子：环境变量 `LINKPICK_OPEN_COOKIE_LOGIN=<platform>`（主界面加载后自动打开登录窗口）与 `LINKPICK_COOKIE_AUTOSAVE_MS=<ms>`（登录窗口加载后定时自动保存），仅用于本地端到端验证。
- **测试**：`tests/test_core.py` 新增 `AutoCookieTests`（入口 / 平台按钮 / 样式、消息桥接字符串），共 70 项单元测试；安装版实测用 `bilibili` 平台验证了抓取匿名 Cookie（含 HttpOnly）→ CSRF 令牌保存 → 合并写入 cookies.txt → 再次打开复用同一 CookieLogin profile 的流程。
