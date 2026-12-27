from __future__ import annotations

from urllib.parse import urlparse

# mark / color / foreground are used by the UI for compact platform badges.
PLATFORMS: dict[str, dict] = {
    "douyin": {
        "name": "抖音", "mark": "抖", "color": "#181818", "fg": "#ffffff",
        "hosts": ("douyin.com", "iesdouyin.com"), "referer": "https://www.douyin.com/",
    },
    "bilibili": {
        "name": "哔哩哔哩", "short": "B站", "mark": "B", "color": "#00a1d6", "fg": "#ffffff",
        "hosts": ("bilibili.com", "b23.tv", "bili2233.cn"), "referer": "https://www.bilibili.com/",
    },
    "youtube": {
        "name": "YouTube", "mark": "YT", "color": "#ff1738", "fg": "#ffffff",
        "hosts": ("youtube.com", "youtu.be", "youtube-nocookie.com"), "referer": "https://www.youtube.com/",
    },
    "x": {
        "name": "X", "mark": "X", "color": "#141414", "fg": "#ffffff",
        "hosts": ("x.com", "twitter.com", "t.co", "fxtwitter.com", "vxtwitter.com"), "referer": "https://x.com/",
    },
    "instagram": {
        "name": "Instagram", "mark": "IG", "color": "#e1306c", "fg": "#ffffff",
        "hosts": ("instagram.com", "instagr.am", "ddinstagram.com"), "referer": "https://www.instagram.com/",
    },
    "xiaohongshu": {
        "name": "小红书", "mark": "红", "color": "#ff2442", "fg": "#ffffff",
        "hosts": ("xiaohongshu.com", "xhslink.com", "xhslink.cn", "rednote.com"), "referer": "https://www.xiaohongshu.com/",
    },
    "doubao": {
        "name": "豆包", "mark": "豆", "color": "#3b5bfd", "fg": "#ffffff",
        "hosts": ("doubao.com",), "referer": "https://www.doubao.com/",
    },
    "weibo": {
        "name": "微博", "mark": "微", "color": "#e6162d", "fg": "#ffffff",
        "hosts": ("weibo.com", "weibo.cn", "t.cn"), "referer": "https://weibo.com/",
    },
    "tiktok": {
        "name": "TikTok", "mark": "TT", "color": "#101010", "fg": "#25f4ee",
        "hosts": ("tiktok.com",), "referer": "https://www.tiktok.com/",
    },
    "kuaishou": {
        "name": "快手", "mark": "快", "color": "#ff5000", "fg": "#ffffff",
        "hosts": ("kuaishou.com", "chenzhongtech.com"), "referer": "https://www.kuaishou.com/",
    },
    "wechat_channels": {
        "name": "微信视频号", "mark": "视", "color": "#07c160", "fg": "#ffffff",
        "hosts": ("weixin.qq.com", "channels.weixin.qq.com"), "referer": "https://channels.weixin.qq.com/",
    },
    "generic": {
        "name": "通用站点", "mark": "链", "color": "#2a4cff", "fg": "#ffffff",
        "hosts": (), "referer": "",
    },
}

_ORDERED = [k for k in PLATFORMS if k != "generic"]


def detect_platform(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return "generic"
    if not host:
        return "generic"
    for key in _ORDERED:
        for suffix in PLATFORMS[key]["hosts"]:
            if host == suffix or host.endswith("." + suffix):
                if key == "wechat_channels" and "weixin.qq.com" in host:
                    # Only /sph/ share links are channels; other weixin links stay generic.
                    if "/sph/" not in (urlparse(url).path or ""):
                        return "generic"
                return key
    return "generic"


def platform_info(key: str) -> dict:
    info = dict(PLATFORMS.get(key) or PLATFORMS["generic"])
    info["key"] = key if key in PLATFORMS else "generic"
    info.setdefault("short", info["name"])
    return info


def referer_for(url: str) -> str:
    key = detect_platform(url)
    return PLATFORMS[key].get("referer") or ""


def decorators(key: str) -> dict:
    info = platform_info(key)
    return {
        "platform_name": info["name"],
        "platform_mark": info["mark"],
        "platform_short": info.get("short", info["name"]),
        "platform_color": info["color"],
    }
