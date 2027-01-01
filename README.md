# 拾取 LinkPick

[English](README.en.md) | **简体中文**

**一个链接 全部提取** 本地运行的社媒内容提取台：粘贴分享链接或整段分享文案 一次提取视频 封面 图片 文案与音频 支持抖音 B站 YouTube X Instagram 小红书 豆包等平台

不需要注册账号 不需要云端服务 提取结果直接保存在你的电脑里 界面是一个本地 Web 应用（便携版默认 `http://127.0.0.1:17890`） 全部提取能力来自本机安装的开源引擎；Windows 桌面安装版在原生窗口中打开同一界面

> **下载即用（普通用户）**：请前往本仓库的 **Releases** 页面 下载 **Windows 桌面安装版** `LinkPick-v1.0.8-Setup.exe`（约 136 MB）或 **免安装便携版** `LinkPick-v1.0.8-portable.zip`（约 19.5 MB） 本仓库的源码不包含随包运行时与引擎；直接克隆源码开发请按下方「从源码运行」自行安装依赖

![拾取 LinkPick 首页](docs/screenshots/home.png)

## 能做什么

| 内容 | 说明 |
| --- | --- |
| 视频 | 支持清晰度上限选择（最佳 / 1080P / 720P / 480P / 360P 以源站实际提供的档位为准）；默认优先 **H.264（AVC）+ AAC** 的 MP4 Windows 播放器 / 剪辑软件兼容性最好；如果源站只有 AV1 / HEVC / VP9 会自动转码为 H.264 MP4 |
| 视频封面 | 提取视频时自动附带视频封面原图：优先使用平台 `thumbnail` / `cover` 字段的最高质量地址 保留 JPG / WebP 原格式 支持单独下载和灯箱放大 适用于所有支持视频的平台 |
| 图片 | 图文笔记 图集 多图帖原图 豆包生图原图（优先 `image_ori_raw` 无水印原图 实测 2048×2048 PNG）；支持批量预览 灯箱放大 逐张下载和一键 ZIP |
| 文案 | 自动生成 UTF-8 `文案.txt`：标题 作者 平台 原链接 发布时间 作品简介 话题标签 互动数据；有平台字幕时一并下载 SRT |
| 音频 | 独立提取 MP3（192 kbps）或 M4A（AAC 192 kbps）；同时勾选视频和音频时直接从已下载视频中分离 不重复下载 |
| 任务 | 后台队列 实时进度 取消 失败重试 历史记录 打开文件夹 单文件下载 打包 ZIP 断点记录保留 |
| 设置 | 网络代理（HTTP / HTTPS / SOCKS5） 导入 / 移除 `cookies.txt` 引擎版本检测 |
| 外观 | **深色 / 浅色主题**：右上角月亮 / 太阳按钮一键切换 默认跟随系统 手动选择会被记住；覆盖首页 解析预览 任务队列 结果卡片 设置弹窗与灯箱 桌面安装版的窗口标题栏同步变色 |
| 登录态 | 桌面安装版支持**自动登录获取 Cookies**：设置里选择平台 → 弹出独立登录窗口 → 登录后一键抓取该平台所需 Cookie（含 HttpOnly）并按平台合并写入 `cookies.txt` 登录窗口会记住登录状态 下次无需重复登录；也可手动导入 `cookies.txt`（便携版 / 浏览器版使用手动导入） |

> 「文案」指作品文字信息与平台字幕 不包含 OCR 或语音转写；私密 付费 DRM 内容不在支持范围内

## 快速开始

### Windows 桌面安装版（推荐）

`LinkPick-v1.0.8-Setup.exe` 是安装式桌面程序：界面在独立的原生窗口中运行 不打开浏览器 也没有控制台窗口 安装包已内置 FFmpeg / FFprobe 与全部运行依赖

1. 从 Releases 下载 `LinkPick-v1.0.8-Setup.exe` 并双击运行
2. 按向导完成安装：默认安装到 `%LOCALAPPDATA%\Programs\LinkPick` 无需管理员权限；安装程序会创建开始菜单和桌面快捷方式
3. 从桌面或开始菜单打开 **拾取 LinkPick**：粘贴分享链接 → 解析链接 → 勾选视频 / 封面 / 图片 / 文案 / 音频 → 开始提取 关闭窗口即退出程序并停止后台服务
4. 下载按钮会把文件保存到系统「下载」目录；「打开文件夹」会在资源管理器中打开当前任务的输出目录
5. 需要登录才能取回的内容（例如 YouTube / X / Instagram / 小红书登录墙）：打开右上角「设置 → 登录态 cookies.txt」→ 点「自动登录获取 Cookies」选择平台 → 在弹出的登录窗口里完成登录后点「保存 Cookies」 程序会自动抓取并合并保存该平台所需 Cookie 登录窗口会记住登录状态

- **安装包内容**：原生窗口外壳 `LinkPick.exe` 后端引擎 `LinkPickEngine.exe` Python 3.12 yt-dlp 2026.12.12 yt-dlp-ejs 0.9.0 gallery-dl 1.32.23 quickjs-ng 0.19.0 FFmpeg / FFprobe 与许可证文件 应用图标已更新为猫图 发布者为 `Wa0g21f6N`
- **系统要求**：Windows 10 / 11 x64；界面依赖 Microsoft Edge WebView2 运行时（Windows 11 一般已自带 缺失时安装程序会调用微软引导器联网安装）
- **数据与卸载**：任务 设置 cookies 保存在 `%LOCALAPPDATA%\LinkPick\data` 后端日志在 `%LOCALAPPDATA%\LinkPick\logs` WebView2 缓存在 `%LOCALAPPDATA%\LinkPick\WebView2`；若该目录不可写会回退到安装目录下的 `LinkPickData\data` 卸载请使用开始菜单中的卸载快捷方式或 Windows「设置 → 应用」 卸载不会删除用户数据；彻底清除请手动删除 `%LOCALAPPDATA%\LinkPick`（可用环境变量 `LINKPICK_DATA` 指定其他数据目录）
- **未签名提示**：安装包与主程序未做代码签名 Windows SmartScreen 可能提示「未知发布者」；请先用 Release 中的 SHA-256 校验值核对下载文件 确认无误后点「更多信息 → 仍要运行」
- 完整说明见安装目录内的 `使用说明-桌面版.txt` 或 Release 附件 `LinkPick-v1.0.8-Desktop-Instructions.txt`

### 免安装便携版（Windows 便携包）

以下步骤适用于从 Releases 下载的 `LinkPick-v1.0.8-portable.zip`（或解压后的便携目录）

1. 双击 **`启动拾取.bat`**
2. 浏览器自动打开 <http://127.0.0.1:17890>（没弹出就手动打开这个地址）
3. 粘贴链接 → 点「解析链接」→ 勾选想要的内容 → 点「开始提取」
4. 提取完成后在「取件进度」中预览 下载或打开文件夹 关闭启动窗口即可停止服务；如果服务在后台运行 双击 **`停止拾取.bat`** 可结束占用 17890 端口的拾取进程

更简短的纯文本版操作说明见压缩包内的 **`使用说明.txt`**（`README.md` 为完整文档）

便携包内已附带 Python yt-dlp（2026.12.12 模块） yt-dlp-ejs quickjs-ng gallery-dl；**FFmpeg / FFprobe 不随包附带** 首次使用请双击 **`安装依赖.bat`**：它会检查 `bin\` 与 `PATH` 缺少的 quickjs / FFmpeg 会下载到 `bin\`（FFmpeg 约 100–150 MB） 如果本机 PATH 里已有 FFmpeg 可以跳过这一步

### 从源码运行（开发者）

本仓库的源码不包含 `runtime\` `vendor\` `bin\` 需要自行准备：

- Windows 10/11 x64 Python 3.12（安装时勾选 Add python.exe to PATH）
- FFmpeg / FFprobe（可执行 `winget install Gyan.FFmpeg` 或手动下载后加入 PATH）
- quickjs-ng 的 `qjs.exe`（从 quickjs-ng Releases 下载后放入 `bin\` 或加入 PATH；也可以使用 Node.js）

```bat
python -m pip install -r requirements.txt
python run.py --no-open --port 17890
```

`requirements.txt` 已包含 yt-dlp 2026.12.12 与 yt-dlp-ejs 0.9.0；用 pip 安装后 `run.py` 会优先调用当前 Python 的 `yt_dlp` 模块 并使用 `qjs.exe` 或 Node.js 求解 YouTube 的 JS 挑战

`启动拾取.bat` `停止拾取.bat` `安装依赖.bat` `setup.ps1` 是随便携包提供的辅助脚本；从源码运行时直接用上面的 Python 命令即可

### 命令行启动（便携包）

```bat
cd /d <解压后的 LinkPick 文件夹>
启动拾取.bat
:: 或
runtime\python.exe run.py
:: 仅启动服务 不自动打开浏览器
runtime\python.exe run.py --no-open --port 17890
:: 只检查运行引擎
runtime\python.exe run.py --check
```

数据默认保存在 `data\` 可以用 `--data D:\my-data` 或环境变量 `LINKPICK_DATA` 换一个数据目录

## 使用说明

1. **粘贴链接**：支持直接粘贴作品 URL 也支持抖音 / 小红书 / B站 / X 等 App 复制出来的整段分享文案（自动提取其中第一条链接） 抖音 B站 小红书 TikTok 的短链都能自动展开
2. **解析预览**：显示平台 作者 封面 简介 互动数据和可提取的内容类型 无法提供的类型会置灰并写明原因
3. **选择内容与格式**：视频可选清晰度 音频可选 MP3 / M4A 可同时只取文案或只取音频
4. **取件进度**：任务在后台运行 可离开页面或继续解析下一条；完成后可以播放 / 试听 查看文案 点开图片灯箱 逐项下载或打包 ZIP
5. **本地文件**：每个任务一个文件夹：

```text
data\jobs\<任务ID>\
  job.json
  video\   <视频文件>
  photos\  <图片文件>
  audio\   <音频文件>
  text\    文案.txt / 字幕 SRT
```

任务记录和文件都可以在界面里删除（删除前会确认） `data\cookies.txt` 只保存你在设置里导入的登录态 `data\settings.json` 保存代理设置

## 平台支持与验证情况

以下「本机实测」是在本机（中国大陆网络 2026-12-27）实际跑通并校验文件的结果；不同地区 网络和作品可能不同

| 平台 | 视频 | 图片 | 文案 | 音频 | 提取路线 | 本机实测 / 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| 抖音 | ✅ | ✅ 图集 | ✅ | ✅ | 公开分享页 SSR + 公开播放直链 | 实测短链与直链视频 7 秒短视频全流程 图文笔记 1 张 WebP；无需 Cookie |
| 哔哩哔哩 | ✅ | ✅ opus 图文 | ✅ | ✅ | yt-dlp + gallery-dl + FFmpeg | 实测 417 秒视频 360P 独立 MP3 M4A 图文动态；普通视频不提供图片 |
| 小红书 | ✅ | ✅ 图文（同一套 SSR 解析） | ✅ | ✅ | 公开笔记页 SSR + 直链 | 实测短链视频 304.8 秒 / 640×1138 完整取回视频 + MP3 + 文案；链接需带最新 `xsec_token` 登录墙内容需 Cookie |
| 豆包 | — | ✅ 生图原图 | ✅ 提示词 / 对话文案 | — | 公开分享页 SSR（`data-fn-args` 中的 `shareInfo`） | 实测链接 `x8GRRwoq1dGlkJIov`：1 张 2048×2048 PNG 无水印原图 + 提示词文案；另实测 5 图生图分享 全部成功 |
| YouTube | ✅ | — | ✅ | ✅ | yt-dlp 2026.12.12 + yt-dlp-ejs + quickjs + FFmpeg | 实测带 cookies 解析 `gdsUKphmB3Y`（最高 1080P H.264）与 `AcTym3OESBI`（最多 4050P 格式）；360P 视频+封面+文案+4 份字幕完整成功；未登录时部分视频仍会要求验证 需代理或 `cookies.txt` |
| X / Twitter | ✅ | ✅ 图片帖 | ✅ | ✅ 有音轨时 | yt-dlp（视频）+ gallery-dl（图片） | 实测 NASA 视频（含 MP3） 动图 单图帖；图文作品需要 galleries 引擎可用 |
| Instagram | ✅ Reels / 视频 | ⚠️ 通常需 Cookie | ✅ | ✅ | yt-dlp + gallery-dl | 实测公开 Reel 视频；公开图片帖与轮播图通常需要登录态 `cookies.txt` |
| 微博 | ✅ | ✅ | ✅ | ✅ | yt-dlp / gallery-dl / 公开解析接口兜底 | 由引擎适配 未在本机逐条实测 |
| TikTok | ✅ | ✅ 图集（gallery-dl） | ✅ | ✅ | yt-dlp + gallery-dl | 由引擎适配；网络受限时需要代理 |
| 快手 / 微信视频号 | ✅ 兜底 | — | ✅ | ✅ 视频音轨 | 公开解析接口 `api.bugpk.com` | 免费第三方接口 可能临时不可用；视频号仅支持 `weixin.qq.com/sph/...` 分享链接 |
| 其他网站 | 视 yt-dlp 支持 | 部分站点 | ✅ 页面文案 | 视来源 | yt-dlp 通用提取器 + 通用页面读取 | yt-dlp 支持上千个站点 未逐个验证 |

说明：

- 视频清晰度以平台**公开可访问**的实际档位为准 选择「最佳画质」或某个上限后 若源站只有更低清晰度 会下载可用的最高档 并在进度完成后显示真实分辨率（来自 ffprobe 校验 而不是解析接口标签）
- 视频编码优先 H.264：解析菜单里的最高档位按 H.264 可达的最高分辨率展示；如果站点完全没有 H.264（只有 AV1 / HEVC / VP9） 会保留下载档位并在下载后自动转码为 H.264 MP4 任务步骤会标注「已转 H.264」
- 视频封面：只要勾选了「视频」 任务会自动增加「封面」步骤并把封面原图保存到 `cover\video_cover.*` 同时出现在结果卡片和 ZIP 中（ZIP 子目录「封面」） 封面来源覆盖抖音 `video.cover` 小红书笔记/视频封面 yt-dlp 的 `thumbnail`/`thumbnails`（B站 / YouTube / X / Instagram 等） BugPk 兜底接口的封面字段和通用页面的 `og:image` 封面失败不会影响视频本身 任务会保留已完成的结果并标记为「部分完成」
- 对于图文与视频混合帖（例如 X） 默认同时勾选图片和视频；纯视频帖的「图片」步骤会自动跳过 不算失败
- 一个链接只处理一条作品；合集 / 多 P 链接默认只处理第一项 并在预览里提示 需要整个列表时可自行修改源码或后续扩展
- 豆包平台目前提取**公开分享对话中由豆包生成的图片**（`creation_block` / `image_ori_raw` 等字段） 自动下载无水印原图；纯文字对话 只有用户自己上传的参考图 以及豆包生成的视频不在本版本支持范围
- 不尝试绕过 DRM 付费墙或私密内容；不承诺去除平台水印；不内置任何账号或 Cookie

### 关于 YouTube / X / Instagram 的网络

这些平台在部分网络环境下可能无法直连 触发人机验证或限流 遇到 `无法连接目标平台` `平台要求人机验证` 或 `需要登录态` 时：

1. 打开右上角设置 填写代理 例如 `http://127.0.0.1:7890` 或 `socks5://127.0.0.1:1080` 保存后重试
2. 仍失败时 用浏览器扩展（例如 *Get cookies.txt LOCALLY*）导出 Netscape 格式的 `cookies.txt` 在设置里导入后重试
3. `cookies.txt` 相当于登录凭证 只保存在本机 `data\` 不要发给别人；不用时可在设置里一键移除

v1.0.5 起 YouTube 使用 **yt-dlp 2026.12.12 + yt-dlp-ejs 0.9.0 + quickjs-ng 0.19.0** 随包引擎；带有效 YouTube cookies 时可解决旧版 yt-dlp 账号态视频的 SABR 无直链问题（典型报错 `The page needs to be reloaded` / `Requested format is not available`） 如果仍遇到这类错误 请确认使用的是完整的最新发布包 重新导出最新 YouTube cookies 并保持设置里的代理可用

## 截图

| 解析预览与选项 | 提取结果 |
| --- | --- |
| ![解析预览](docs/screenshots/preview.png) | ![提取结果](docs/screenshots/result.png) |

| 设置与引擎状态 | 移动端 |
| --- | --- |
| ![设置](docs/screenshots/settings.png) | ![移动端](docs/screenshots/mobile.png) |

豆包生图预览：

![豆包生图预览](docs/screenshots/doubao.png)

视频封面结果：

![视频封面结果](docs/screenshots/cover.png)

深色模式（首页与提取结果 v1.0.6）：

| 深色首页 | 深色结果 |
| --- | --- |
| ![深色首页](docs/screenshots/home-dark.png) | ![深色结果](docs/screenshots/result-dark.png) |

## 项目结构

```text
linkpick\
  run.py                 启动入口（--check 只检查引擎）
  app\
    config.py            路径 引擎探测 设置 Cookie 解析
    platforms.py         平台识别与徽标
    httpkit.py           HTTP 直链下载 图片缓存与安全错误
    extract.py           各平台探测 信息构建与媒体操作
    runner.py            任务执行器 步骤进度 取消
    store.py             任务与探测缓存持久化
    server.py            本地 HTTP 服务与 API
  web\                   无构建依赖的单页前端（HTML / CSS / JS）
  bin\qjs.exe            随包附带的 quickjs-ng JS 运行时（源码仓库不包含）
  vendor\                yt-dlp 2026.12.12 yt-dlp-ejs gallery-dl 及纯 Python 依赖（源码仓库不包含）
  runtime\               便携 Python 3.12 嵌入版（源码仓库不包含）
  tests\                 后端单元测试
  docs\                  平台说明 开发文档 截图
  启动拾取.bat
  停止拾取.bat
  安装依赖.bat / setup.ps1
  使用说明.txt
  THIRD_PARTY_NOTICES.md
```

源码仓库不包含 `runtime\` `vendor\` `bin\` 它们只随 Releases 的便携包分发；源码仓库需要的 Python 依赖见 `requirements.txt`

更详细的技术说明见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) 分平台解析路线见 [docs/PLATFORMS.md](docs/PLATFORMS.md)

## 开源组件与许可

拾取自身代码使用 MIT 许可（见 [LICENSE](LICENSE)） 它把以下优秀开源项目作为独立引擎使用 感谢作者与维护者：

| 项目 | 用途 | 许可 |
| --- | --- | --- |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) 2026.12.12 | 视频 / 音频 / 字幕提取主引擎（`vendor/yt_dlp`） | Unlicense |
| [yt-dlp-ejs](https://github.com/yt-dlp/ejs) 0.9.0 | yt-dlp 的 YouTube JS 挑战求解脚本 | Unlicense AND MIT AND ISC |
| [quickjs-ng](https://github.com/quickjs-ng/quickjs) 0.19.0 | 执行 yt-dlp-ejs 的轻量 JS 运行时（`bin/qjs.exe`） | MIT |
| [FFmpeg](https://ffmpeg.org/) | 合流 转码 音频分离 字幕转换 | GPL / LGPL（取决于构建版本） |
| [gallery-dl](https://github.com/mikf/gallery-dl) | X / Instagram / 微博 / TikTok 等图片帖与图库 | GPL-2.0-or-later |
| [Python](https://www.python.org/) 3.12 嵌入版 | 本地运行时 | PSF License |
| [requests](https://requests.readthedocs.io/) / [urllib3](https://urllib3.readthedocs.io/) / [certifi](https://certifi.io/) / [idna](https://github.com/kjd/idna) / [charset-normalizer](https://github.com/jawah/charset_normalizer) / [PySocks](https://github.com/Anorov/PySocks) | HTTP 请求与 Cookie 支持 | Apache-2.0 / MIT / MPL-2.0 / BSD / MIT / BSD |

许可证文本随附在 `licenses\` 目录 完整声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 免安装便携版默认不随包附带 FFmpeg / FFprobe（启动器优先使用本机已有的 FFmpeg 缺失时由安装脚本下载）；Windows 桌面安装版内置 FFmpeg / FFprobe 的 GPL 构建 并随安装包附带 `licenses\FFmpeg-GPLv3.txt` 与第三方声明

设计上参考了这些开源项目的公开做法：yt-dlp 的格式选择与输出模板 `gallery-dl` 的 `-D/-f/--filter` 用法 以及开源社区关于抖音分享页 `_ROUTER_DATA` 和小红书笔记公开页 `__INITIAL_STATE__` 的解析经验；没有把外部解析服务作为核心依赖 BugPk 仅作为快手 / 视频号 / 微博的可选兜底 失败时会给出明确提示

## 开发与测试

```bat
:: 从源码运行时的单元测试（68 项；便携包可用 runtime\python.exe 代替 python）
python -m unittest discover -s tests -v

:: 用独立数据目录启动开发实例
python run.py --no-open --port 17890 --data data-dev
```

本机实测（2026-12-27）：单元测试 42 项通过；API 端到端实测抖音视频 / 图集 / 短链 B 站视频 / 音频 / opus 小红书视频 豆包单图 / 五图分享 X 视频 / 动图 / 图片帖 YouTube 视频与文案 Instagram Reel 以及设置 Cookie 导入移除 Range 下载 ZIP 取消与重试；并用无头 Edge 对桌面端与移动端界面做了交互回归与截图检查（0 控制台错误） 六个视频平台（抖音 / B站 / X / 小红书 / Instagram / YouTube）的“视频 + 自动封面”组合均实测成功 v1.0.5 实测：带已导入的 YouTube cookies `gdsUKphmB3Y` 解析成功（23 个真实音视频格式 最高 1080P）并完整下载 360P 视频（72,103,370 B H.264/AAC 880.1 秒）+ 封面 JPG（213,388 B）+ 文案 + 4 份 SRT 字幕 + ZIP（72,340,871 B）；`AcTym3OESBI` 解析成功（40 个真实格式 最高 4050P 档位 界面 H.264 可达最高 720P）

v1.0.6 追加：新增 4 项主题资源测试（共 46 项单元测试通过）；无头 Edge 验证浅色 / 深色首页与深色结果卡截图 主题按钮切换 → localStorage → 刷新保持 `?theme=dark|light` 临时覆盖与手动切换清参；桌面安装版复测静默安装 启动 真实提取（抖音视频 + 封面 + 文案）与卸载 

v1.0.7 追加：新增 `tests/test_security.py` 22 项安全回归测试（共 68 项全部通过）；验证 CSRF Token / Host / Origin 拦截 图片签名与内网地址拒绝 旧任务封面重签名 Cookie 子域与路径匹配边界 以及被拒绝的请求不会破坏 keep-alive 连接

v1.0.8 追加：新增 2 项自动 Cookie 测试（共 70 项通过）；安装版验证自动登录窗口抓取哔哩哔哩 Cookies 经 CSRF 令牌保存并合并写入 cookies.txt 清除登录缓存与卸载流程

## 更新记录

### v1.0.8（2027-01-01）

- 桌面安装版新增**自动登录获取 Cookies**：
  - 设置 → 登录态 cookies.txt → 自动登录获取 Cookies → 选择平台（YouTube / X / Instagram / 小红书 / 哔哩哔哩 / 抖音 / 微博 / TikTok / 豆包） 应用会打开一个独立的登录窗口（内置 WebView2） 在其中完成登录后点「保存 Cookies」 应用从该窗口会话的 `CookieManager` 抓取该平台域名的 Cookie（含 HttpOnly） 转成 Netscape 格式并只替换该平台域名的旧记录 再合并写入 `cookies.txt`（其他平台 Cookie 保留） 保存请求携带 v1.0.7 的 `X-LinkPick-Token` 本地安全令牌 主界面会自动刷新登录态；
  - 登录窗口使用独立且持久的 WebView2 数据目录（`%LOCALAPPDATA%\LinkPick\CookieLogin` 不可写时回退到数据目录旁的 `CookieLogin`） 登录状态会被记住 下次打开无需重复登录；设置里提供「清除自动登录缓存」（只清除登录窗口状态 不影响已保存的 `cookies.txt`）；
  - 原有手动导入 `cookies.txt` 保留；便携版与浏览器版没有桌面桥接 自动获取入口自动隐藏；
  - 新增 2 项 `AutoCookieTests` 断言（共 70 项单元测试通过）；桌面安装版实测用哔哩哔哩登录窗口抓取匿名 Cookie 并带 CSRF 令牌保存成功 再次打开复用同一登录 profile

### v1.0.7（2026-12-28）

- 安全修复（本地服务即使只监听本机 也要防止浏览器里的恶意网页跨站操作）：
  - 本地 API 增加每进程随机 **CSRF Token**（`X-LinkPick-Token` 启动时注入页面）以及 **Host / Origin / `Sec-Fetch-Site`** 校验 阻止恶意网页跨站触发解析 建任务 删任务 改设置或导入 Cookie；带 JSON 请求体的写接口强制 `Content-Type: application/json`；
  - `/api/image` 改为带 **HMAC 签名**的临时地址（签名密钥保存在数据目录的 `image-signing.key` 旧任务封面在读取时自动重签名）；抓取前校验目标必须是公网 http(s) 地址 拒绝 localhost 内网 链路本地与云元数据地址 并对每次重定向重新校验；
  - `cookie_header_for()` 按 Netscape 的 `include_subdomains` 标志匹配域名（host-only Cookie 不再发送给子域） 并按 RFC 6265 的路径边界匹配（`/foo` 不再匹配 `/foobar`）
- 新增 `tests/test_security.py`（22 项） 单元测试合计 **68 项**
- 修复 v1.0.6 Release 校验文件 `LinkPick-v1.0.6-SHA256SUMS.txt` 的格式：此前误写入 PowerShell 对象文本 现为标准的 `SHA256  文件名` 行

### v1.0.6（2026-12-28）

- 新增**深色模式**（网页与 Windows 桌面安装版）：
  - 页面右上角新增月亮 / 太阳主题按钮；首次使用跟随系统 `prefers-color-scheme` 手动切换后保存在 `localStorage`（键 `linkpick-theme`） 刷新 重启与多标签页都会保持；也支持 `?theme=dark` / `?theme=light` 临时预览（手动切换后自动移除参数并持久化）；
  - `web/app.css` 新增语义色板（`--on-ink` `--on-accent` `--shadow-color`）与完整的深色覆盖层：顶部导航 输入卡 解析预览与类型选项 任务队列 进度与状态徽标 视频 / 封面 / 音频 / 文案结果卡 空状态 使用说明卡片 设置弹窗 Cookie 区域 引擎列表与 Toast 均已适配；
  - 桌面安装版：`LinkPick.exe` 通过 WebView2 WebMessage 接收主题 使用 DWM 切换原生深色标题栏 并同步窗口 / WebView2 背景与加载文字颜色 避免白闪；
  - 新增 4 项 `ThemeAssetTests` 主题资源断言（共 46 项单元测试通过）；无头 Edge 验证了浅色 / 深色首页 深色结果卡 主题按钮切换 → localStorage → 刷新保持 以及 `?theme=` 覆盖与手动切换清参；用 v1.0.6 安装包完成静默安装 启动 真实提取与卸载复测 

### v1.0.5（2026-12-27）

- 新增 **Windows 桌面安装版**（`LinkPick-v1.0.5-Setup.exe` 约 136 MB）：WebView2 原生窗口 不打开浏览器也没有控制台；内置 FFmpeg / FFprobe 与全部运行依赖 默认安装到 `%LOCALAPPDATA%\Programs\LinkPick` 无需管理员权限 应用图标更新为猫图 公司名改为 `Wa0g21f6N`
- 修复带 YouTube 登录态 cookies 后部分视频解析失败（此前 v1.0.3 表现为 `The page needs to be reloaded.` 被误归类为普通 `ENGINE` 错误）：
  - 升级引擎为 **yt-dlp 2026.12.12** 以 Python 模块形式放在 `vendor/yt_dlp`；新增 **yt-dlp-ejs 0.9.0** 与 **quickjs-ng 0.19.0**（`bin/qjs.exe` 约 1.9 MB）；
  - `extract._ytdlp_base()` 改用 `runtime\python.exe -m yt_dlp` 并自动追加 `--js-runtimes quickjs:<bin\qjs.exe>` 使 yt-dlp-ejs 能求解 YouTube 的 JS 挑战并拿到直链；
  - 将 `The page needs to be reloaded` `Requested format is not available` SABR-only 等 YouTube 账号态无直链错误归类为 `VERIFY` 给出重新导出 cookies / 检查引擎与 JS 运行时 / 切换代理的明确提示；
  - 修复 Windows 下同一端口可被多个拾取实例同时监听的问题：`_LinkPickServer.allow_reuse_address = False` 重复启动时会复用已运行实例 不再让设置 cookies 和任务随机落到不同数据目录；
  - 更新 `setup.ps1` 引擎状态显示 第三方声明与许可证文件；新增 4 项测试（模块/JS 运行时 `_ytdlp_base` SABR 错误分类 单实例监听） 共 42 项通过
- 备注：v1.0.4 的“备用客户端自动回退”尝试已撤回（对强制登录的视频无效） 本版采用升级 yt-dlp + 内置 JS 运行时的方案；v1.0.3 的全部视频封面功能完整保留

### v1.0.3（2026-12-27）

- 新增「视频封面」提取：勾选视频时自动附带封面步骤 输出 `cover\video_cover.jpg / .webp / .png` 结果卡片新增封面预览与「下载封面」按钮 ZIP 增加「封面」目录
- 各平台封面来源：
  - 抖音：`video.origin_cover` / `video.cover` / `video.big_thumbs` / `dynamic_cover`；
  - 小红书：视频笔记封面（`imageList` 第一张）与 `video.image` / `video.cover`；
  - yt-dlp 平台（B站 YouTube X Instagram 微博 TikTok 等）：`thumbnail` + `thumbnails` 优先高分辨率；
  - BugPk 兜底与通用页面：`cover` / `thumbnail` / `og:image` 字段
- 封面下载支持多候选自动回退 图片 magic/Content-Type 校验；封面失败只影响封面步骤 不丢失视频等已完成内容
- 新增 4 项封面相关测试 共 38 项单元测试 实测六个平台全流程：
  - 抖音：540×720 WebP 封面（22 KB）
  - B站：2560×1440 JPG 封面（366 KB）
  - X：1200×675 JPG 封面（57 KB）
  - 小红书：640×1138 JPG 封面（101 KB）
  - Instagram：720×1280 JPG 封面（165 KB）
  - YouTube：1280×720 WebP 封面（28 KB）

### v1.0.2（2026-12-27）

- 新增 **豆包** 平台：粘贴公开分享链接（`https://www.doubao.com/thread/…`） 自动提取对话中由豆包生成的图片 提示词文案与 ZIP
  - 从 SSR `<script data-fn-args>` 的 `shareInfo` 读取 `message_snapshot` 解析 `creation_block.creations`；
  - 图片地址优先 `image_ori_raw` 无水印原图 依次回退 `image_ori` / `image_preview` / `image_thumb` 支持一次提取多张生成图；
  - 兼容豆包首次匿名访问只返回空壳 需要带回 `ttwid` Cookie 重试才会下发分享数据的行为；探测时使用临时 Session 自动完成这一步；
  - 文案.txt 自动包含标题 作者 分享时间与完整生图提示词
- 新增 3 项豆包解析单元测试 单元测试共 34 项
- 真实测试：指定链接 `x8GRRwoq1dGlkJIov` 提取 1 张 2048×2048 PNG 原图（5,583,970 字节 无「豆包 AI 生成」水印）；另一条公开分享 `xQS14V3avgSHhYMUx` 一次提取 5 张 PNG 原图全部成功；桌面端界面解析 提取 灯箱与下载流程验证通过

### v1.0.1（2026-12-27）

- 修复 B 站等站点「最佳画质」选中 AV1 编码 MP4 后 在 Windows 自带播放器 / 部分剪辑软件里打不开的问题：
  - 下载视频时优先选择 **H.264（AVC）视频 + AAC/M4A 音频的 MP4**；
  - 源站完全没有 H.264 时自动转码为 H.264 MP4 任务步骤标注「已转 H.264」；
  - 清晰度菜单按 H.264 可达的最高档显示 避免承诺无法兼容的更高编码档位
- 单元测试增加至 31 项（新增编码选择与菜单档位回归测试）
- 同一问题的已下载文件已使用 H.264 重新提取并替换

## 常见问题

**解析时一直转圈或提示网络失败？**  
确认启动窗口还在运行；404 / 超时类错误通常意味着当前网络到目标平台不通 先在设置里配置代理 YouTube 提示人机验证时 导入浏览器 Cookie 通常最有效

**小红书提示「不可见或已删除」？**  
优先重新从 App 点「分享 → 复制链接」取得带最新 `xsec_token` 的完整链接；如果网页要求登录 在设置里导入含 `xiaohongshu.com` 的 `cookies.txt`

**Instagram 图片帖 / X 某些帖子失败？**  
Instagram 图片帖通常必须登录；X 的图片帖依赖 gallery-dl 失败时请确认引擎状态为绿色 或导入 `x.com` 的 Cookie

**字幕没有下载？**  
先看预览里是否显示字幕支持；YouTube 对字幕接口可能返回 429 此时任务仍会保留文案 视频等已完成内容 过一段时间再重试即可

**想释放磁盘空间？**  
在任务卡片上点删除（会同时删除该任务文件夹） 或退出软件后手动删除 `data\jobs\` 中不需要的任务目录 `data\cache\` 可以安全清空

**怎么彻底重置？**  
退出软件 删除 `data\jobs\` `data\cache\` `data\settings.json` `data\cookies.txt` 即可（会清空记录 设置与登录态）

---

请仅提取你有权保存的公开内容 尊重原作者与平台规则
