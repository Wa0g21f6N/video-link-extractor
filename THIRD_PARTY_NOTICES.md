# Third-party notices / 第三方组件声明

拾取 LinkPick 自身代码以 MIT 许可发布（见 `LICENSE`）。以下组件由各自作者以各自许可发布，本项目仅以独立程序或独立 Python 包的形式随附 / 调用，未修改其源代码。

## 随发布包分发的组件

| 组件 | 版本 | 用途 | 许可 | 项目地址 |
| --- | --- | --- | --- | --- |
| yt-dlp (`vendor/yt_dlp`) | 2026.12.12 | 视频 / 音频 / 字幕提取引擎，Python 模块（未修改的 PyPI wheel） | Unlicense | <https://github.com/yt-dlp/yt-dlp> |
| yt-dlp-ejs (`vendor/yt_dlp_ejs`) | 0.9.0 | yt-dlp 的 YouTube JS 挑战求解脚本（未修改的 PyPI wheel） | Unlicense AND MIT AND ISC | <https://github.com/yt-dlp/ejs> |
| quickjs-ng (`bin/qjs.exe`) | 0.19.0 | 执行 yt-dlp-ejs 的轻量 JavaScript 运行时，Windows x86_64 | MIT | <https://github.com/quickjs-ng/quickjs> |
| gallery-dl (`vendor/gallery_dl`) | 1.32.23 | 图片帖 / 图库提取引擎，独立子进程调用 | GPL-2.0-or-later | <https://github.com/mikf/gallery-dl> |
| Python embeddable runtime (`runtime/`) | 3.12.10 | 本地 Python 运行时 | PSF License Agreement | <https://www.python.org/> |
| requests | 2.34.2 | HTTP 客户端 | Apache-2.0 | <https://github.com/psf/requests> |
| urllib3 | 2.8.1 | HTTP 传输 | MIT | <https://github.com/urllib3/urllib3> |
| certifi | 2026.11.20 | CA 证书包 | MPL-2.0 | <https://github.com/certifi/python-certifi> |
| idna | 3.22 | 国际化域名 | BSD-3-Clause | <https://github.com/kjd/idna> |
| charset-normalizer | 3.5.3 | 编码检测 | MIT | <https://github.com/jawah/charset_normalizer> |
| PySocks | 1.7.1 | SOCKS 代理支持 | BSD | <https://github.com/Anorov/PySocks> |

对应的许可证全文或随包副本位于 `licenses/`：

- `gallery-dl-GPL-2.0.txt`
- `python-3.12-PSF-LICENSE.txt`
- `requests-Apache-2.0.txt`
- `urllib3-MIT.txt`
- `idna-BSD-3-Clause.txt`
- `certifi-MPL-2.0.txt`
- `charset-normalizer-MIT.txt`
- `yt-dlp-Unlicense.txt`
- `yt-dlp-ejs-LICENSE.txt`
- `quickjs-ng-LICENSE.txt`

PySocks 的 BSD 声明可在其项目仓库的 `LICENSE` 文件中查看；yt-dlp、yt-dlp-ejs 的许可证由各自 wheel 的 `dist-info/licenses/LICENSE` 复制到 `licenses/`；quickjs-ng 的 MIT 许可证文本随 `licenses/quickjs-ng-LICENSE.txt` 附上。gallery-dl 的完整 GPL-2.0 文本已随 `licenses/gallery-dl-GPL-2.0.txt` 附上。上述 Python 包以未修改的 wheel 内容分发，其源码可由项目地址及 PyPI 获取。

## 运行时使用、默认不随包分发的组件

| 组件 | 用途 | 许可 | 项目地址 |
| --- | --- | --- | --- |
| FFmpeg / FFprobe | 视频合流、转码、音频分离、字幕转换、媒体校验 | FFmpeg 构建版本决定（GPL / LGPL；本机使用 gyan.dev full build） | <https://ffmpeg.org/> · <https://www.gyan.dev/ffmpeg/builds/> |

`安装依赖.bat` / `setup.ps1` 会在找不到 FFmpeg 时把公开的 Windows 静态构建下载到 `bin/`；用户也可以直接使用系统 PATH 中已有的 FFmpeg。FFmpeg 的版权与许可归其作者所有，分发 FFmpeg 二进制时请同时遵守其对应构建的 GPL/LGPL 条款。

## 解析思路参考

- 抖音公开分享页 `_ROUTER_DATA` 与 `aweme.snssdk.com/aweme/v1/play/` 直链形式，参考了公开社区文章与开源项目（如 `cat-xierluo/legal-skills` 的公开排障笔记、`free-dam-man/universal-video-download-skill` 的路线说明）。
- 小红书公开页 `window.__INITIAL_STATE__` 提取思路，参考了 `free-dam-man/universal-video-download-skill` 与公开的 `rednote` / `xhs` 解析实践。
- 未复制上述项目的源代码；仅借鉴公开描述的页面结构与路由策略并自行实现。

## 外部可选服务

- `api.bugpk.com`：快手 / 微信视频号 / 微博的可选公开解析兜底。该服务由第三方提供，非本项目组件，不保证可用性与隐私实践；调用时会发送作品链接到该服务，界面会标注「公开解析接口」。如不希望使用，可避免解析这些平台，或从 `extract.py` 中移除 `_probe_bugpk` 调用。
