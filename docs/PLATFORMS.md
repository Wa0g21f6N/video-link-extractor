# 平台解析路线与验证记录

最后更新：2026-12-27（v1.0.5 升级 YouTube 引擎与 JS 运行时）。验证环境为中国大陆网络下的 Windows 11 x64；YouTube / X / Instagram 的可达性会随网络环境波动。

## YouTube 引擎升级（v1.0.5）

- v1.0.3 的旧版 yt-dlp 2026.08.19 在导入 YouTube 账号 cookies 后，部分视频被 YouTube 强制使用 SABR-only 流式返回，没有可直接下载的 URL：调试日志出现 `Some web client https formats have been skipped as they are missing a URL`、`n challenge solving failed`、`The page needs to be reloaded.`，旧版错误分类只给出通用 `ENGINE`。
- v1.0.5 使用内置 Python 模块 yt-dlp 2026.12.12 + yt-dlp-ejs 0.9.0 + quickjs-ng 0.19.0（`bin/qjs.exe`），在 `_ytdlp_base()` 中传 `--js-runtimes quickjs:<path>`，让 yt-dlp 能求解 JS 挑战、获取带签名/PO 令牌的直链。
- 需要有效 YouTube cookies：从已登录且能播放视频的 YouTube 页面用 Cookie-Editor 导出 Netscape 格式 `cookies.txt`，至少包含 `LOGIN_INFO`、`__Secure-3PSID`、`__Secure-3PSIDTS`、`SAPISID` 等（不要分享文件）。
- 实测（2026-12-27，本机代理出口 + 已导入 24 条 youtube.com cookies）：
  - `gdsUKphmB3Y`：解析 OK，27 个格式中 23 个真实音视频格式，最高 1080P；完整任务（360P 视频 + 自动封面 + 文案）成功：视频 72,103,370 B（H.264 640×360, AAC, 880.1s）、封面 JPG 213,388 B、文案 + 4 份 SRT 字幕、ZIP 72,340,871 B；
  - `AcTym3OESBI`：解析 OK，40 个真实格式，最高 4050P 档位（8K 视频源）；因软件默认优先 H.264，界面档位显示最高 720P。
- 未登录或 cookies 过期时，部分视频仍会触发 `Sign in to confirm you're not a bot`，需重新导出 cookies 或使用可用代理。

## 视频封面（v1.0.3）

- 触发规则：任务勾选「视频」且探测到视频封面时，服务端自动在步骤中加入「封面」（顺序：视频 → 封面 → 图片 → 音频 → 文案）；纯图片 / 图文作品不生成封面步骤。也可通过 API 单独请求 `types:["cover"]`（仅当 `capabilities.cover=true`）。
- 探测字段：
  - `_cover_candidates`：按优先级排列的封面候选 URL；`_cover_remote` 为首选 URL；公开 probe 中暴露 `has_cover` 和 `capabilities.cover`；
  - 抖音（`_probe_douyin`）：`video.origin_cover` → `video.cover` → `video.big_thumbs` → `video.dynamic_cover` → `video.thumb` 的 `url_list`；
  - 小红书（`_probe_xhs`）：视频笔记 `imageList` 第一张（`urlDefault/url/urlPre/infoList`）→ `video.image` → `video.cover`（过滤视频流地址）；
  - yt-dlp（`_build_from_ytdlp`，覆盖 B站 / YouTube / X / Instagram / 微博 / TikTok 等）：`thumbnail` + `thumbnails`（按 preference 与面积从高到低）；
  - BugPk 兜底（`_probe_bugpk`）：`cover/pic/thumbnail/cover_url` 或首张图片；通用页面（`_probe_meta`）：`og:image/twitter:image`；
  - 旧缓存 probe 若无 `_cover_candidates`，回退使用 `_cover_remote`；`server._validate_options()` 也会对旧 probe 的 `_cover_remote` 自动补加封面步骤。
- 下载实现：`extract.download_cover()` 复用 `ctx.download()`（支持 Cookie、代理、进度、取消），按候选顺序最多尝试 8 个 URL，保存为 `cover/video_cover.<ext>`，扩展名由 Content-Type / URL / magic 推断；抖音使用移动 UA + douyin Referer，小红书使用桌面 UA + xiaohongshu Referer，其他使用平台 Referer。
- 结果：`add_result("cover", ...)`，ZIP 写入 `封面/video_cover.*`；前端在视频下方显示「视频封面」卡片，支持灯箱（与图片共用画廊）和「下载封面」按钮；封面失败仅该步骤失败并汇总到任务错误，视频等结果保留（状态 partial）。
- 实测（2026-12-27，六平台「视频 + 自动封面」全流程）：
  | 平台 | 封面格式 | 像素 | 大小 |
  | --- | --- | --- | --- |
  | 抖音 | WebP | 540×720 | 22,310 B |
  | B站 BV14uCWzqEe4 | JPG | 2560×1440 | 365,740 B |
  | X NASA | JPG | 1200×675 | 56,813 B |
  | 小红书（xhslink 视频） | JPG | 640×1138 | 101,437 B |
  | Instagram Reel | JPG | 720×1280 | 165,056 B |
  | YouTube Rick Astley | WebP | 1280×720 | 28,620 B |
- 说明：封面质量取决于源站公开的 `thumbnail/cover` 字段；本功能保存源站封面图，不是从视频任意帧重新截图，也不去除封面上的平台标识 / 文字。

## 视频编码兼容性（v1.0.1）

- B 站等站点会同时提供 H.264/AVC、HEVC 与 AV1 的 MP4。AV1 体积更小，但 Windows 自带播放器、部分剪辑软件和老设备无法解码，表现为“下载完成但打不开”。
- 探测质量菜单：`_build_from_ytdlp()` 优先用 **AVC 格式的可达分辨率**计算最高档；站点完全没有 AVC 时才使用全部编码的档位。
- 下载选择器：`_video_format_selector()` 依次尝试  
  `H.264 + M4A 音频` → `H.264 + 任意音频` → `H.264 单流` → `MP4 + M4A` → `任意最佳流`，并保留清晰度上限。
- 任一站点的视频下载完成后，`ensure_h264_compatible()` 会用 ffprobe 检查编码；若不是 H.264，则调用 FFmpeg（`libx264 -preset veryfast -crf 20 -pix_fmt yuv420p` + AAC 192k + `+faststart`）转码为 H.264 MP4，步骤显示「已转 H.264」；转码失败会保留原文件并写日志。
- 实测案例：`BV14uCWzqEe4` 旧版本选中 `100026+30280`（AV1，13.4 MB，Windows 播放器打不开）；修复后选中 `30080+30280`（H.264 1080P + AAC，约 27.9 MB），ffprobe 显示 `codec_name=h264, codec_tag_string=avc1`。

## 路由总览

```text
输入（链接或整段分享文案）
  └─ extract_urls() 找出第一条 URL → detect_platform()
       ├─ 抖音       → 公开分享页 _ROUTER_DATA → 公开直链
       ├─ 小红书     → 公开笔记页 __INITIAL_STATE__ → 公开直链
       ├─ 豆包       → 公开分享页 shareInfo（data-fn-args）→ creation_block 生图原图
       ├─ 微信视频号 → api.bugpk.com 兜底接口
       ├─ B站 opus   → gallery-dl 图文优先；失败再 yt-dlp / 页面信息
       └─ 其他       → yt-dlp 探测（视频 / 音频 / 字幕）
                         ├─ 有视频/音频 → 返回
                         ├─ X/IG/微博/TikTok 等 → gallery-dl 试图片帖
                         ├─ 快手/微博 → 公开解析接口兜底
                         └─ 通用页面 meta → 标题/简介/og:image/og:video
```

### 抖音（douyin.com / v.douyin.com / iesdouyin.com）

- 展开短链后提取数字作品 ID（`/video/<id>`、`/note/<id>`、`/slides/<id>`、`modal_id=`）。
- 用移动端 UA 读取 `https://www.iesdouyin.com/share/{video|note|slides}/<id>/`，从 `window._ROUTER_DATA` 递归寻找 `item_list[0]`。
- 视频：取 `video.play_addr.uri`，改走 `https://aweme.snssdk.com/aweme/v1/play/?video_id=<uri>&ratio=1080p&line=0` 公开直链；失败时依次尝试 720p、iesdouyin 主机与原始 `play_addr.url_list`。
- 图集：取 `images[].url_list`（优先）与 `download_url_list`；保存为实际内容类型对应扩展名的文件（常见为 WebP）。
- 图集作品即使 `video` 字段里有背景音乐，也不会被误判为视频。
- 实测（2026-12-27）：
  - `https://www.douyin.com/video/7701286183435824310` → 576×1024、8.0 秒视频 + MP3 + 文案
  - `https://v.douyin.com/3FNp-fPPql8/` → 544×960、173.2 秒、21.15 MB 视频 + 文案
  - `https://www.douyin.com/note/7646594280189875776` → 1 张 WebP 原图 + 文案
- 预览里的最高画质菜单上限固定为 1080P 档位（抖音公开直链实际可能只有 540P/720P 等，以下载后 ffprobe 实测为准）。

### 哔哩哔哩（bilibili.com / b23.tv）

- 普通视频交给 yt-dlp：BiliBili 提取器直接返回 DASH 音视频格式与元数据；视频 + 音频由 FFmpeg 合流为 MP4。
- 编码选择优先 H.264（AVC）1080P，而不是体积更小的 AV1/HEVC；没有任何 AVC 源时自动转码。
- `/opus/<id>` 与 `/read/<id>` 先走 gallery-dl（`BilibiliArticleExtractor`）提取图文，再尝试 yt-dlp / 页面信息。
- 字幕与普通 yt-dlp 视频一致：字幕存在时由 yt-dlp 写出 SRT 到 `text\`。
- 实测：
  - `BV1T8SuzEEqG`：360P MP4（636×360，417 秒，14.33 MB）、独立 MP3、从视频分离的 M4A、`文案.txt`
  - `https://www.bilibili.com/opus/977981688469520405`：1 张 JPG 图片 + 文案

### 小红书（xiaohongshu.com / xhslink.com / xhslink.cn）

- 直接请求原始链接（桌面 UA，失败再用移动 UA），保留所有查询参数，`xsec_token` 不能丢。
- 从 `window.__INITIAL_STATE__`（兼容 `undefined` / `NaN`）解析：
  - PC 页面：`note.noteDetailMap.<id>.note`
  - 备用：递归寻找含 `imageList` + `interactInfo` / `noteId` 的笔记对象
- 视频直链从 `video` 对象递归收集（`.mp4` 或 `video/tos`）；图片取 `imageList[].urlDefault / urlPre / infoList[].url`。
- 时间戳若为 13 位毫秒值会归一化为秒；作者只展示 `redId`（若有），不把内部 userId 当昵称。
- 实测：`http://xhslink.com/o/D7onVEXLsD` → 640×1138、304.8 秒、28.76 MB 视频 + 6.98 MB MP3 + 文案；gallery 不参与小红书。
- 需要登录或 token 过期时会返回 `NEED_LOGIN` / `UNAVAILABLE` 并提示重新复制分享链接或导入 `xiaohongshu.com` Cookie。解析使用的是公开笔记页，不调用私有签名接口。

### 豆包（doubao.com）

- 仅支持公开分享的对话链接：`https://www.doubao.com/thread/<id>`（含带 `share_token` 查询参数的变体）。
- 页面结构：首次匿名请求只返回空 SSR 壳，并 `Set-Cookie: ttwid=…`；带同一个 `ttwid` 再次请求，`<script data-fn-name="r" data-script-src="modern-run-router-data-fn" data-fn-args='…'>` 属性中才会出现完整的 `shareInfo`：
  - `data.share_info`：`share_name`（标题）、`share_time`（毫秒时间戳）、`user.nick_name`（分享者）、`bot.name`（豆包）
  - `data.message_snapshot.message_list` / `thread_message_list`：消息列表，消息的 `content_block`（或 JSON 字符串 `content`）中 `block_type=2074` 的 `creation_block.creations[]` 即生成结果
  - 每张生成图 `image` 字段包含 `image_ori_raw`（无水印 raw 原图）、`image_ori`（带「豆包 AI 生成」水印）、`image_preview`、`image_thumb` 等，`image.gen_params.prompt` 为生成提示词
- 实现要点（`extract.py`）：
  - `_extract_doubao_share_payload()` 扫描脚本属性并解析 HTML 实体转义的 `data-fn-args`，也回退检查 `_ROUTER_DATA`；
  - `_probe_doubao()` 使用**临时 `requests.Session()`**（保留 `ttwid`）最多请求 5 次，每次 0.65 s 间隔；共享的 httpkit Session 每次清 Cookie，会导致始终拿不到 shareInfo，因此豆包不能直接走 `fetch_html()`；
  - 支持同时保留用户 `cookies.txt` 中匹配 doubao.com 的 Cookie 与临时 Session 的 `ttwid`；
  - `_doubao_collect_images_and_text()` 递归遍历 `message_list` / `thread_message_list`，兼容 `content` 为 JSON 字符串或字典两种结构，按 `image.key` 去重并按出现顺序保留图片；
  - 每个图片的候选直链顺序：`image_ori_raw` → `image_ori` → `image_preview_resize` → `image_thumb_ori` → `image_thumb`（只使用 `.url` 原格式，不选 `.heic` 变体）；下载后由 `download_images_direct()` 校验 PNG/JPEG 等 magic 与 Content-Type；
  - 预览封面优先用 `image_thumb`（小图），正式下载用 `image_ori_raw`；文案取提示词，若没有提示词则用对话文字。
- 实测（2026-12-27）：
  - `https://www.doubao.com/thread/x8GRRwoq1dGlkJIov` → 1 张 `doubao_01.png`，5,583,970 字节，2048×2048 PNG（`image_ori_raw`，无「豆包 AI 生成」水印）；文案 547 字节，含完整提示词；ZIP 5,584,679 字节；
  - `https://www.doubao.com/thread/xQS14V3avgSHhYMUx` → 标题「水泥修补料主图设计」，5 张 PNG 全部成功（5.36–5.92 MB/张），ZIP 约 27.5 MB；
  - 仅含用户上传图片/纯文字分享（如 `a1550309b876a`）会返回 `NO_MEDIA` 提示，不会把参考图当作生成图。
- 不在支持范围：豆包生成的视频、纯文字对话、只由用户上传的参考图、需要登录的私有对话。

### YouTube（youtube.com / youtu.be）

- 探测和下载均由 yt-dlp 完成；默认由 yt-dlp 自己选择播放客户端（不强行写死参数，便于升级后继续工作）。
- 视频：`bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b`；指定上限时使用 `height<=H` 的组合。
- 音频：独立下载 `ba/b` 后转 MP3/M4A；同时取视频时优先从视频分离。
- 字幕：`zh-Hans,zh-Hant,zh-CN,zh-TW,zh,en,en-US,en-GB,en-orig`，含自动字幕，转 SRT。
- 实测：`dQw4w9WgXcQ` 在探测时返回 4K、5 种手动字幕与 160 种自动字幕；360P 视频下载成功（640×360、213 秒、8.75 MB）并生成 3 KB 文案。字幕请求当时被 YouTube 返回 429，任务正常完成并自动跳过字幕。
- 兼容性策略下，YouTube 的「最佳画质」以 H.264 可达的最高档（通常 1080P）为准；若视频完全没有 H.264 源，会保留下载档位并自动转码 H.264。
- `jNQXAC9IVRw` 在相同网络下触发 “Sign in to confirm you're not a bot”，工具返回 `VERIFY` 并提示配置代理或 Cookie。这是 YouTube 按视频 / IP 的风控，不是解析失败。

### X / Twitter（x.com / twitter.com / t.co）

- 视频帖、动图优先 yt-dlp。`_build_from_ytdlp()` 除了 `vcodec/acodec`，还识别 yt-dlp 直接格式里的 `video_ext/audio_ext`（X 动图没有 vcodec 字段）；音轨能力根据 HLS/DASH 音频格式判断。
- 图片帖 / 图文混合帖：yt-dlp 报 “No video could be found” 时走 gallery-dl；gallery-dl 的 `-j` 对 X 不直接给 `url`，但给出 `filename + extension`，因此探测只要求每项有文件名 / 分类，下载时由 gallery-dl 自己解析真实直链。
- 实测：
  - `https://x.com/NASA/status/1902118174591521056` → 640×360、33.3 秒视频 + 1.79 MB MP4 + 0.76 MB MP3 + 文案
  - `https://x.com/GrimboGrim/status/1839019491835129889` → 动图视频 1280×578、0.8 秒
  - `https://twitter.com/supernaturepics/status/604341487988576256` → 1 张 JPG 图片 + 文案（无需 Cookie）
- 需要登录的帖子会返回 `NEED_LOGIN`；错误提示里不会要求“必须安装 gallery-dl”（它已随包附带）。

### Instagram（instagram.com）

- 公开 Reel / 视频：yt-dlp 可直采；同时默认开放 gallery-dl 图片通道。
- 公开图片帖 / 侧滑轮播：yt-dlp 报 “There is no video in this post”，gallery-dl 在未登录时通常返回空列表。工具会明确提示导入 `instagram.com` 的 `cookies.txt`。
- 实测：`https://www.instagram.com/reel/CDg_6Y1pxWu` → 240×426、15 秒、2.05 MB 视频 + 文案；`https://www.instagram.com/p/BqvsDleB3lV`（图片帖）提示需要登录态。

### 微博、TikTok、快手、视频号、通用站点

- **微博 / TikTok**：yt-dlp 处理视频；gallery-dl 处理图片 / 图集（已随包安装）。
- **快手 / 微信视频号**：yt-dlp 不支持或失败时调用 `api.bugpk.com` 的公开接口兜底（视频号仅处理 `/sph/` 链接）。这是第三方免费服务，可能返回 500/502 或失效；失败会返回可读错误，不影响其他平台。
- **通用站点**：yt-dlp 的 Generic 提取器 + 页面 `og:` 元数据 / `og:video` 直链兜底；无法保证任意网页成功。

## 错误码与用户提示

| 错误码 | 含义 | 建议 |
| --- | --- | --- |
| `NEED_LOGIN` | 需要登录态 / 最新分享 token | 导入 cookies.txt 或重新复制分享链接 |
| `VERIFY` | 人机验证 | 配置代理，必要时导入 Cookie |
| `NETWORK` | 网络不可达 / 超时 | 检查网络，设置代理 |
| `UNAVAILABLE` | 已删除、私密、地区限制 | 确认公开可见，或换地区代理 |
| `RATE` | 429 / 限流 | 等待后重试或换代理 |
| `DRM` | 受 DRM 保护 | 不支持提取，换公开内容 |
| `UNSUPPORTED` / `ENGINE` | 引擎无法识别 | 重新复制单条作品链接；确认引擎版本 |
| `NEED_LOGIN`（X/IG 无媒体） | 图片帖需要登录 | 导入对应域名的 cookies.txt |

## 未承诺的能力

- 不破解 DRM、不绕过付费墙 / 验证码、不接管账号。
- 不保证去除水印（抖音路线使用平台公开的无水印播放端点；其他站点以源站返回为准）。
- 不提供 OCR、语音转写、批量主页抓取、自动发布。
- 不保证第三方解析接口长期可用。
