from __future__ import annotations

import json
import html as html_lib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import config, extract  # noqa: E402
from app.httpkit import AppError  # noqa: E402
from app.platforms import detect_platform  # noqa: E402
from app.server import Handler, _LinkPickServer  # noqa: E402


class UrlTests(unittest.TestCase):
    def test_extract_urls_from_share_text(self):
        text = "7.15 复制打开抖音，看看【某某的作品】 https://v.douyin.com/AbC123/ 复制此链接，打开Dou音搜索！"
        self.assertEqual(extract.extract_urls(text), ["https://v.douyin.com/AbC123/"])

    def test_extract_multiple_and_strip_punctuation(self):
        text = "看这个（https://www.bilibili.com/video/BV1xx/?p=1）。还有 https://x.com/a/status/123, 以及重复 https://x.com/a/status/123"
        urls = extract.extract_urls(text)
        self.assertEqual(urls, ["https://www.bilibili.com/video/BV1xx/?p=1", "https://x.com/a/status/123"])

    def test_extract_bare_short_link(self):
        self.assertEqual(extract.extract_urls("复制打开抖音 v.douyin.com/abcdEF/ 看看"), ["https://v.douyin.com/abcdEF/"])

    def test_no_url(self):
        self.assertEqual(extract.extract_urls("这里没有链接，只有一段文案"), [])

    def test_platform_detection(self):
        cases = {
            "https://v.douyin.com/abc/": "douyin",
            "https://www.douyin.com/video/123": "douyin",
            "https://b23.tv/abc": "bilibili",
            "https://www.bilibili.com/opus/123": "bilibili",
            "https://youtu.be/abc": "youtube",
            "https://music.youtube.com/watch?v=abc": "youtube",
            "https://x.com/a/status/1": "x",
            "https://twitter.com/a/status/1": "x",
            "https://www.instagram.com/p/abc/": "instagram",
            "https://xhslink.com/a/abc": "xiaohongshu",
            "https://www.xiaohongshu.com/explore/abc": "xiaohongshu",
            "https://www.doubao.com/thread/x8GRRwoq1dGlkJIov": "doubao",
            "https://www.tiktok.com/@a/photo/1": "tiktok",
            "https://weibo.com/123/abc": "weibo",
            "https://v.kuaishou.com/abc": "kuaishou",
            "https://weixin.qq.com/sph/abc": "wechat_channels",
            "https://example.com/video/1": "generic",
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(detect_platform(url), expected)


class ErrorClassificationTests(unittest.TestCase):
    def test_codes(self):
        cases = [
            ("ERROR: [Douyin] 123: Fresh cookies (not necessarily logged in) are needed", "NEED_LOGIN"),
            ("Sign in to confirm you're not a bot. Use --cookies", "VERIFY"),
            ("Widevine CDM is required for this video", "DRM"),
            ("ERROR: Unsupported URL: https://example.com/abc", "UNSUPPORTED"),
            ("ERROR: Video unavailable. This video has been removed", "UNAVAILABLE"),
            ("Unable to download webpage: <urlopen error [Errno 11001] getaddrinfo failed>", "NETWORK"),
            ("HTTP Error 429: Too Many Requests", "RATE"),
            ("ERROR: No video formats found!", "NO_MEDIA"),
            ("some mysterious extractor failure", "ENGINE"),
        ]
        for text, expected in cases:
            with self.subTest(expected=expected):
                err = extract.classify_engine_error(text)
                self.assertIsInstance(err, AppError)
                self.assertEqual(err.code, expected)
                self.assertTrue(err.message)
                self.assertTrue(err.hint)

    def test_youtube_missing_direct_formats_error(self):
        err = extract.classify_engine_error(
            "ERROR: [youtube] gdsUKphmB3Y: The page needs to be reloaded.",
            "youtube",
            "yt-dlp",
        )
        self.assertEqual(err.code, "VERIFY")
        self.assertIn("YouTube", err.message)
        self.assertIn("cookies.txt", err.hint)
        other = extract.classify_engine_error("ERROR: Requested format is not available.", "bilibili", "yt-dlp")
        self.assertEqual(other.code, "ENGINE")

class HelperTests(unittest.TestCase):
    def test_parse_count(self):
        self.assertEqual(extract.parse_count("1.2万"), 12000)
        self.assertEqual(extract.parse_count("3.5亿"), 350000000)
        self.assertEqual(extract.parse_count("12,345"), 12345)
        self.assertEqual(extract.parse_count("2.1k"), 2100)
        self.assertIsNone(extract.parse_count(""))
        self.assertIsNone(extract.parse_count(None))

    def test_safe_filename(self):
        self.assertEqual(extract.safe_filename('a/b:c*?"<>|'), "a b c")
        self.assertEqual(extract.safe_filename("  ...  "), "作品")
        self.assertLessEqual(len(extract.safe_filename("长" * 200, 40)), 40)

    def test_title_from_text(self):
        self.assertEqual(extract.title_from_text("今天天气很好 #日常 #随拍"), "今天天气很好")
        self.assertEqual(extract.title_from_text("", fallback="备用"), "备用")

    def test_qualities(self):
        qs = extract._qualities(1080)
        self.assertEqual(qs[0]["value"], "best")
        self.assertIn("1080P", qs[0]["label"])
        self.assertEqual([q["value"] for q in qs[1:]], ["1080", "720", "480", "360"])
        self.assertEqual(extract._quality_height({"quality": "720"}), 720)
        self.assertIsNone(extract._quality_height({"quality": "best"}))

    def test_avc_first_format_selector(self):
        best = extract._video_format_selector(None)
        self.assertTrue(best.startswith("bv*[ext=mp4][vcodec^=avc1]+ba[ext=m4a]"))
        self.assertIn("bv*+ba/b", best)
        capped = extract._video_format_selector(720)
        self.assertTrue(capped.startswith("bv*[height<=720][ext=mp4][vcodec^=avc1]+ba[ext=m4a]"))
        self.assertIn("b[height<=720][vcodec^=avc1]", capped)
        self.assertTrue(capped.endswith("b[height<=720]"))

    def test_cover_candidate_helpers(self):
        probe = {
            "_cover_candidates": ["//img.example/a.jpg", "https://img.example/a.jpg", "https://img.example/b.jpg"],
            "_cover_remote": "https://img.example/c.jpg",
        }
        self.assertEqual(
            extract.cover_urls_for(probe),
            ["https://img.example/a.jpg", "https://img.example/b.jpg", "https://img.example/c.jpg"],
        )
        self.assertEqual(extract.cover_urls_for({"_cover_remote": "https://img.example/c.jpg"}), ["https://img.example/c.jpg"])
        self.assertEqual(extract.cover_urls_for({}), [])

    def test_ytdlp_module_and_js_runtime_present(self):
        self.assertTrue(config.ytdlp_module_available())
        self.assertEqual(config.ytdlp_version(), "2026.12.12")
        runtime = config.js_runtime_path()
        self.assertIsNotNone(runtime)
        self.assertEqual(runtime.name.lower(), "qjs.exe")

    def test_ytdlp_base_uses_python_module_and_quickjs(self):
        cmd = extract._ytdlp_base({"proxy": ""})
        self.assertEqual(cmd[:3], [sys.executable, "-m", "yt_dlp"])
        self.assertIn("--js-runtimes", cmd)
        runtime = cmd[cmd.index("--js-runtimes") + 1]
        self.assertTrue(runtime.startswith("quickjs:"))
        self.assertTrue(runtime.lower().endswith("qjs.exe"))
        self.assertIn("--ignore-config", cmd)

    def test_windows_second_server_instance_is_refused(self):
        if os.name == "nt":
            self.assertFalse(_LinkPickServer.allow_reuse_address)


class ProbeBuilderTests(unittest.TestCase):
    def setUp(self):
        self.settings = {"proxy": ""}

    def test_build_from_ytdlp_video(self):
        info = {
            "id": "abc", "title": "测试视频", "description": "一段简介 #标签",
            "uploader": "作者", "uploader_id": "@author", "duration": 61.5,
            "thumbnail": "https://i.example/thumb.jpg", "timestamp": 1700000000,
            "view_count": 12000, "like_count": 99, "comment_count": 3, "tags": ["a", "b"],
            "webpage_url": "https://www.youtube.com/watch?v=abc",
            "subtitles": {"zh-Hans": [{"ext": "vtt"}]},
            "automatic_captions": {"en": [{"ext": "vtt"}], "live_chat": []},
            "formats": [
                {"format_id": "137", "ext": "mp4", "height": 1080, "vcodec": "avc1", "acodec": "none"},
                {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a"},
                {"format_id": "18", "ext": "mp4", "height": 360, "vcodec": "avc1", "acodec": "mp4a"},
            ],
        }
        p = extract._build_from_ytdlp(info, "https://www.youtube.com/watch?v=abc", "youtube", self.settings)
        self.assertEqual(p["platform_name"], "YouTube")
        self.assertEqual(p["platform_mark"], "YT")
        self.assertTrue(p["has_video"])
        self.assertTrue(p["has_audio"])
        self.assertTrue(p["has_cover"])
        self.assertTrue(p["capabilities"]["cover"])
        self.assertFalse(p["has_photos"])
        self.assertFalse(p["capabilities"]["photos"])
        self.assertTrue(p["capabilities"]["video"])
        self.assertTrue(p["capabilities"]["caption"])
        self.assertTrue(p["capabilities"]["subtitles"])
        self.assertEqual(p["source"], "yt-dlp")
        self.assertEqual(p["stats"]["views"], 12000)
        self.assertEqual(p["stats"]["likes"], 99)
        self.assertEqual(p["qualities"][0]["value"], "best")
        self.assertIn("1080P", p["qualities"][0]["label"])
        pub = extract.build_public_probe(p)
        self.assertNotIn("_media", pub)
        self.assertNotIn("_cover_remote", pub)
        self.assertTrue(pub["cover"].startswith("/api/image?url="))

    def test_ytdlp_thumbnail_candidates(self):
        info = {
            "id": "1", "title": "封面候选", "webpage_url": "https://www.bilibili.com/video/BV1",
            "thumbnail": "http://i0.hdslb.com/bfs/archive/cover.jpg",
            "thumbnails": [
                {"url": "http://i0.hdslb.com/bfs/archive/360.jpg", "width": 640, "height": 360, "preference": -1},
                {"url": "http://i0.hdslb.com/bfs/archive/1080.jpg", "width": 1920, "height": 1080, "preference": 0},
            ],
            "formats": [{"height": 360, "vcodec": "avc1", "acodec": "none", "ext": "mp4"}],
        }
        p = extract._build_from_ytdlp(info, "https://www.bilibili.com/video/BV1", "bilibili", self.settings)
        self.assertEqual(p["_cover_remote"], "http://i0.hdslb.com/bfs/archive/cover.jpg")
        self.assertEqual(p["_cover_candidates"][0], "http://i0.hdslb.com/bfs/archive/cover.jpg")
        self.assertIn("http://i0.hdslb.com/bfs/archive/1080.jpg", p["_cover_candidates"])
        self.assertEqual(len(p["_cover_candidates"]), 3)
        self.assertTrue(p["has_cover"])
        self.assertTrue(p["capabilities"]["cover"])

    def test_video_without_thumbnail_has_no_cover(self):
        info = {
            "id": "2", "title": "无封面视频", "webpage_url": "https://example.com/v/2",
            "formats": [{"height": 720, "vcodec": "avc1", "acodec": "mp4a", "ext": "mp4"}],
        }
        p = extract._build_from_ytdlp(info, "https://example.com/v/2", "generic", self.settings)
        self.assertFalse(p["has_cover"])
        self.assertFalse(p["capabilities"]["cover"])
        self.assertEqual(p["_cover_candidates"], [])

    def test_cover_auto_added_only_with_video(self):
        probe = {"capabilities": {"video": True, "cover": True, "photos": False, "audio": True, "caption": True}}
        opts = Handler._validate_options(None, probe, {"types": ["video", "audio", "caption"], "quality": "720", "audio_format": "mp3"})
        self.assertEqual(opts["types"], ["video", "cover", "audio", "caption"])
        self.assertEqual(Handler._validate_options(None, probe, {"types": ["caption"]})["types"], ["caption"])
        old_probe = {
            "capabilities": {"video": True, "photos": False, "audio": False, "caption": True},
            "_cover_remote": "https://img.example/old-cover.jpg",
        }
        self.assertEqual(Handler._validate_options(None, old_probe, {"types": ["video"]})["types"], ["video", "cover"])
        no_cover = {"capabilities": {"video": True, "photos": False, "audio": False, "caption": True}}
        self.assertEqual(Handler._validate_options(None, no_cover, {"types": ["video"]})["types"], ["video"])
        # A standalone API request for the cover is allowed when the probe has one.
        self.assertEqual(Handler._validate_options(None, probe, {"types": ["cover"]})["types"], ["cover"])
        # Unknown/unsupported requested cover is dropped; if nothing remains it errors.
        with self.assertRaises(AppError):
            Handler._validate_options(None, no_cover, {"types": ["cover"]})


    def test_x_video_offers_photos(self):
        info = {
            "id": "1", "title": "a tweet", "description": "tweet text", "uploader": "someone",
            "webpage_url": "https://x.com/a/status/1",
            "formats": [{"height": 720, "vcodec": "avc1", "acodec": "mp4a", "ext": "mp4"}],
        }
        p = extract._build_from_ytdlp(info, "https://x.com/a/status/1", "x", self.settings)
        self.assertTrue(p["has_video"])
        self.assertTrue(p["photo_supported"])
        self.assertTrue(p["capabilities"]["photos"])
        self.assertEqual(p["qualities"][0]["value"], "best")

    def test_playlist_warning(self):
        info = {
            "_type": "playlist", "title": "合集", "webpage_url": "https://www.bilibili.com/list/1",
            "entries": [
                {"title": "第一集", "formats": [{"height": 1080, "vcodec": "avc1", "acodec": "mp4a"}]},
                {"title": "第二集", "formats": [{"height": 720, "vcodec": "avc1", "acodec": "mp4a"}]},
            ],
        }
        p = extract._build_from_ytdlp(info, "https://www.bilibili.com/list/1", "bilibili", self.settings)
        self.assertIn("合集", p["warning"])
        self.assertEqual(p["title"], "第一集")
        self.assertTrue(p["has_video"])

    def test_gallery_photo_probe(self):
        items = [
            {
                "category": "twitter", "subcategory": "media", "id": "123", "num": 1,
                "extension": "jpg", "url": "https://pbs.twimg.com/media/abc.jpg",
                "content": "今天的照片 #日常", "author": {"name": "摄影师", "nick": "photoer"},
                "favorite_count": 1500, "reply_count": 12, "retweet_count": 8,
            }
        ]
        p = extract._build_from_gallery(items, "https://x.com/photoer/status/1", "x")
        self.assertIsNotNone(p)
        self.assertEqual(p["title"], "今天的照片 #日常")
        self.assertEqual(p["description"], "今天的照片 #日常")
        self.assertEqual(p["author_name"], "摄影师")
        self.assertEqual(p["author_handle"], "photoer")
        self.assertEqual(p["image_count"], 1)
        self.assertTrue(p["has_photos"])
        self.assertFalse(p["has_video"])
        self.assertEqual(p["source"], "gallery-dl")
        self.assertTrue(p["capabilities"]["photos"])
        self.assertFalse(p["capabilities"]["audio"])
        self.assertEqual(p["stats"]["likes"], 1500)

    def test_gallery_content_list(self):
        items = [
            {
                "category": "bilibili", "subcategory": "article", "id": "42", "num": 1,
                "extension": "jpg", "url": "https://i0.hdslb.com/bfs/new_dyn/a.jpg",
                "content": ["月饼节到了", "中秋快乐哦"], "username": "诗月饼",
            }
        ]
        p = extract._build_from_gallery(items, "https://www.bilibili.com/opus/42", "bilibili")
        self.assertEqual(p["description"], "月饼节到了\n中秋快乐哦")
        self.assertEqual(p["author_name"], "诗月饼")
        self.assertTrue(p["capabilities"]["photos"])

    def test_gallery_no_items(self):
        self.assertIsNone(extract._build_from_gallery([], "https://x.com/a/status/1", "x"))

    def test_x_direct_format_without_codecs(self):
        info = {
            "id": "1839", "title": "GrimboGrim - Kirby GIF", "description": "some doodles",
            "uploader": "GrimboGrim", "webpage_url": "https://x.com/GrimboGrim/status/1839",
            "formats": [{
                "format_id": "http", "ext": "mp4", "video_ext": "mp4", "audio_ext": "none",
                "url": "https://video.twimg.com/tweet_video/abc.mp4",
            }],
        }
        p = extract._build_from_ytdlp(info, "https://x.com/GrimboGrim/status/1839", "x", self.settings)
        self.assertTrue(p["has_video"])
        self.assertFalse(p["has_audio"])
        self.assertTrue(p["capabilities"]["video"])
        self.assertFalse(p["capabilities"]["audio"])
        self.assertEqual(p["qualities"][0]["label"], "最佳画质")

    def test_x_video_with_hls_audio(self):
        info = {
            "id": "1902", "title": "NASA - Splashdown", "description": "Splashdown confirmed!",
            "uploader": "NASA", "webpage_url": "https://x.com/NASA/status/1902",
            "formats": [
                {"format_id": "hls-audio-128000-Audio", "ext": "mp4", "vcodec": "none", "acodec": None, "video_ext": "none", "audio_ext": "mp4"},
                {"format_id": "http-256", "ext": "mp4", "vcodec": None, "acodec": None, "video_ext": "mp4", "audio_ext": "none", "height": 270},
                {"format_id": "hls-832", "ext": "mp4", "vcodec": "avc1.4D4015", "acodec": "none", "video_ext": "mp4", "audio_ext": "none", "height": 720},
            ],
        }
        p = extract._build_from_ytdlp(info, "https://x.com/NASA/status/1902", "x", self.settings)
        self.assertTrue(p["has_video"])
        self.assertTrue(p["has_audio"])
        self.assertTrue(p["capabilities"]["audio"])
        self.assertIn("720P", p["qualities"][0]["label"])

    def test_bilibili_av1_not_promoted_over_avc(self):
        info = {
            "id": "BV14uCWzqEe4", "title": "AV1 与 H.264 并存", "webpage_url": "https://www.bilibili.com/video/BV14uCWzqEe4/",
            "formats": [
                {"format_id": "30280", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2"},
                {"format_id": "30080", "ext": "mp4", "height": 1080, "vcodec": "avc1.640032", "acodec": "none"},
                {"format_id": "30077", "ext": "mp4", "height": 1080, "vcodec": "hvc1.1.6.L150.90", "acodec": "none"},
                {"format_id": "100026", "ext": "mp4", "height": 2160, "vcodec": "av01.0.08M.08.0.110.01.01.01.0", "acodec": "none"},
            ],
        }
        p = extract._build_from_ytdlp(info, "https://www.bilibili.com/video/BV14uCWzqEe4/", "bilibili", self.settings)
        # The menu should promise only the best AVC-reachable resolution (1080P),
        # not the 2160P AV1 stream that the compatibility-first selector skips.
        self.assertIn("1080P", p["qualities"][0]["label"])
        self.assertNotIn("2160", [str(q["value"]) for q in p["qualities"]])
        self.assertIn("avc1", extract._video_format_selector(None))

    def test_only_av1_site_still_offers_4k(self):
        info = {
            "id": "x", "title": "AV1 only", "webpage_url": "https://example.com/v/1",
            "formats": [
                {"format_id": "a", "ext": "m4a", "vcodec": "none", "acodec": "mp4a"},
                {"format_id": "v", "ext": "mp4", "height": 2160, "vcodec": "av01.0.08M.08", "acodec": "none"},
            ],
        }
        p = extract._build_from_ytdlp(info, "https://example.com/v/1", "generic", self.settings)
        self.assertIn("4K", p["qualities"][0]["label"])
        self.assertIn("2160", [str(q["value"]) for q in p["qualities"]])

    def test_gallery_item_without_url_still_builds(self):
        items = [{
            "category": "twitter", "subcategory": "tweet", "filename": "CGMNYZvW0AIVoom",
            "extension": "jpg", "num": 1, "content": "Big Wedeene River, Canada http://t.co/xqJB6V6Mvq",
            "author": {"name": "supernaturepics", "nick": "supernaturepics"},
        }]
        p = extract._build_from_gallery(items, "https://twitter.com/supernaturepics/status/604", "x")
        self.assertIsNotNone(p)
        self.assertEqual(p["image_count"], 1)
        self.assertEqual(p["title"], "Big Wedeene River, Canada")
        self.assertEqual(p["_cover_remote"], "")
        self.assertTrue(p["capabilities"]["photos"])

    def test_gallery_video_only_returns_none(self):
        items = [{
            "category": "twitter", "subcategory": "tweet", "filename": "kNsjUvJ5knrSx5WM",
            "extension": "mp4", "type": "video", "num": 1, "content": "a video",
        }]
        self.assertIsNone(extract._build_from_gallery(items, "https://x.com/a/status/1", "x"))


class JSStateTests(unittest.TestCase):
    def test_json_after_with_undefined(self):
        html = '<script>window.__INITIAL_STATE__={"a":undefined,"b":{"x":1},"c":NaN};</script>'
        state = extract._json_after(html, "window.__INITIAL_STATE__", replace_undefined=True)
        self.assertEqual(state, {"a": None, "b": {"x": 1}, "c": None})

    def test_find_router_item(self):
        state = {"loaderData": {"video_(id)/page": {"videoInfoRes": {"item_list": [{"aweme_id": "1", "desc": "x"}]}}}}
        item = extract._find_router_item(state)
        self.assertEqual(item["aweme_id"], "1")
        self.assertIsNone(extract._find_router_item({"item_list": []}))

    def test_find_xhs_note_pc_and_mobile(self):
        pc = {"note": {"noteDetailMap": {"n1": {"note": {"noteId": "n1", "title": "t", "desc": "d", "imageList": []}}}}}
        self.assertEqual(extract._find_xhs_note(pc)["noteId"], "n1")
        mobile = {"noteData": {"data": {"noteData": {
            "noteId": "n2", "title": "t2", "desc": "d2", "type": "normal",
            "imageList": [{"urlDefault": "https://img.example/1.jpg"}],
            "interactInfo": {"likedCount": "1.2万"},
        }}}}
        n2 = extract._find_xhs_note(mobile)
        self.assertIsNotNone(n2)
        self.assertEqual(n2["noteId"], "n2")
        self.assertEqual(extract.parse_count(n2["interactInfo"]["likedCount"]), 12000)

    def test_meta_tags(self):
        html = '''<html><head><title>备用标题</title>
        <meta property="og:title" content="标题 &amp; 副标题">
        <meta content="https://img.example/cover.jpg" property="og:image">
        <meta name="description" content="描述"></head></html>'''
        meta = extract._parse_meta_tags(html)
        self.assertEqual(meta["og:title"], "标题 & 副标题")
        self.assertEqual(meta["og:image"], "https://img.example/cover.jpg")
        self.assertEqual(meta["description"], "描述")


class DoubaoProbeTests(unittest.TestCase):
    def _payload(self):
        raw_url = "https://p26-flow-imagex-sign.byteimg.com/tos/a.jpeg~tplv-image_raw.png?x=1&amp;y=2"
        ori_url = "https://p3-flow-imagex-sign.byteimg.com/tos/a.jpeg~tplv-cgen_lwm3.png?x=1"
        thumb_url = "https://p11-flow-imagex-sign.byteimg.com/tos/a.jpeg~tplv-cthumb.png"
        creation = {
            "type": 1, "id": "c1", "image": {
                "key": "tos/a.jpeg",
                "image_ori_raw": {"url": raw_url, "width": 2048, "height": 2048},
                "image_ori": {"url": ori_url, "width": 2048, "height": 2048},
                "image_thumb": {"url": thumb_url, "width": 384, "height": 384},
                "gen_params": {"prompt": "清晨薄雾中的青绿色山谷"},
            },
        }
        second = {
            "type": 1, "id": "c2", "image": {
                "key": "tos/b.jpeg",
                "image_ori": {"url": "https://img.example/b.jpg", "width": 1440, "height": 1920},
                "image_preview": {"url": "https://img.example/b-preview.jpg"},
                "image_thumb": {"url": "https://img.example/b-thumb.jpg"},
                "gen_params": {"prompt": "城市夜景"},
            },
        }
        message = {
            "message_id": "m2", "user_type": 2,
            "content": json.dumps([
                {"block_type": 2074, "content": {"creation_block": {"creations": [creation, creation]}}},
            ]),
            "content_block": [
                {"block_type": 2074, "content": {"creation_block": {"creations": [creation, creation]}}},
                # Some SSR snapshots carry the block content as a JSON string.
                {"block_type": 2074, "content": json.dumps({"creation_block": {"creations": [second]}})},
            ],
        }
        user = {"message_id": "m1", "user_type": 1, "content_block": [{"block_type": 10000, "content": {"text_block": {"text": "帮我生成两张图"}}}]}
        return {
            "data": {
                "share_info": {"share_id": "abc", "share_name": "测试生图", "share_time": "1798355572000", "user": {"nick_name": "测试用户"}},
                "message_snapshot": {"message_list": [user, message], "thread_message_list": {}},
            }
        }

    def test_extract_from_script_attr(self):
        payload = self._payload()
        args = html_lib.escape(json.dumps(["thread_(token)/page", "shareInfo", payload]), quote=True)
        html = f"""<html><head></head><body><script async data-fn-name="r" data-script-src="modern-run-router-data-fn" data-fn-args='{args}'>runRouterDataFn();</script></body></html>"""
        got = extract._extract_doubao_share_payload(html)
        self.assertIsNotNone(got)
        self.assertEqual(got["data"]["share_info"]["share_name"], "测试生图")

    def test_build_probe_multi_images(self):
        p = extract._build_doubao_probe(self._payload(), "https://www.doubao.com/thread/abc")
        self.assertEqual(p["platform"], "doubao")
        self.assertEqual(p["platform_name"], "豆包")
        self.assertEqual(p["source"], "doubao-ssr")
        self.assertEqual(p["title"], "测试生图")
        self.assertEqual(p["author_name"], "测试用户")
        self.assertEqual(p["image_count"], 2)
        self.assertEqual(p["timestamp"], 1798355572.0)
        self.assertTrue(p["has_photos"])
        self.assertFalse(p["has_video"])
        self.assertFalse(p["has_audio"])
        self.assertEqual(p["kind"], "images")
        self.assertEqual(p["capabilities"], {"video": False, "cover": False, "photos": True, "audio": False, "caption": True, "subtitles": False})
        self.assertIn("清晨薄雾中的青绿色山谷", p["description"])
        self.assertIn("城市夜景", p["description"])
        self.assertEqual(p["_cover_remote"], "https://p11-flow-imagex-sign.byteimg.com/tos/a.jpeg~tplv-cthumb.png")
        lists = p["_media"]["doubao"]["images"]
        self.assertEqual(len(lists), 2)
        # raw first (and unescaped), then ori, then thumb; no HEIC variants.
        self.assertTrue(lists[0][0].endswith("image_raw.png?x=1&y=2"))
        self.assertIn("cgen_lwm3", lists[0][1])
        self.assertEqual(lists[1][0], "https://img.example/b.jpg")
        pub = extract.build_public_probe(p)
        self.assertNotIn("_media", pub)
        self.assertTrue(pub["cover"].startswith("/api/image?url="))
        self.assertIn("photos", pub["capabilities"])

    def test_no_generated_images_raises(self):
        payload = self._payload()
        payload["data"]["message_snapshot"]["message_list"] = [
            {"message_id": "u1", "user_type": 1, "content_block": [{"block_type": 10000, "content": {"text_block": {"text": "你好"}}}]}
        ]
        with self.assertRaises(AppError) as cm:
            extract._build_doubao_probe(payload, "https://www.doubao.com/thread/abc")
        self.assertEqual(cm.exception.code, "NO_MEDIA")
        self.assertIn("没有找到生成", cm.exception.message)


class CaptionTests(unittest.TestCase):
    def test_write_caption(self):
        with tempfile.TemporaryDirectory() as td:
            probe = {
                "title": "测试标题", "description": "这是作品文案\n第二行", "author_name": "作者",
                "author_handle": "@handle", "platform_name": "哔哩哔哩", "url": "https://example.com/1",
                "timestamp": 1700000000, "tags": ["标签一", "#标签二"],
                "stats": {"views": 1000, "likes": 12}, "platform": "bilibili",
            }
            path = extract.write_caption(probe, Path(td))
            self.assertEqual(path.name, "文案.txt")
            raw = path.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            text = raw.decode("utf-8-sig")
            self.assertIn("【标题】\n测试标题", text)
            self.assertIn("这是作品文案\n第二行", text)
            self.assertIn("作者（@handle）", text)
            self.assertIn("#标签一 #标签二", text)
            self.assertIn("播放 1000 · 点赞 12", text)
            self.assertIn("哔哩哔哩", text)


class CookieAndSettingsTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        root = Path(self.td.name)
        self.patches = [
            mock.patch.object(config, "DATA_DIR", root),
            mock.patch.object(config, "COOKIE_PATH", root / "cookies.txt"),
            mock.patch.object(config, "SETTINGS_PATH", root / "settings.json"),
            mock.patch.object(config, "JOBS_DIR", root / "jobs"),
            mock.patch.object(config, "CACHE_DIR", root / "cache"),
            mock.patch.object(config, "PROBE_DIR", root / "cache" / "probes"),
            mock.patch.object(config, "IMAGE_CACHE_DIR", root / "cache" / "images"),
            mock.patch.object(config, "TMP_DIR", root / "tmp"),
        ]
        for p in self.patches:
            p.start()
        config.ensure_dirs()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.td.cleanup()

    def test_cookie_roundtrip_and_domain_matching(self):
        text = (
            "# Netscape HTTP Cookie File\n"
            ".youtube.com\tTRUE\t/\tTRUE\t0\tSID\tabc123\n"
            "#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t0\tHSID\thttpOnlyVal\n"
            ".instagram.com\tTRUE\t/\tTRUE\t0\tsessionid\txyz\n"
        )
        info = config.cookie_info()
        self.assertFalse(info["present"])
        config.save_cookie_text(text)
        info = config.cookie_info()
        self.assertTrue(info["present"])
        self.assertEqual(info["count"], 3)
        self.assertIn("youtube.com", info["domains"])
        self.assertIn("instagram.com", info["domains"])
        hdr = config.cookie_header_for("https://www.youtube.com/watch?v=1")
        self.assertIn("SID=abc123", hdr)
        self.assertIn("HSID=httpOnlyVal", hdr)
        self.assertNotIn("sessionid", hdr)
        self.assertEqual(config.cookie_header_for("https://notyoutube.com/"), "")
        config.delete_cookies()
        self.assertFalse(config.cookie_info()["present"])

    def test_invalid_cookie_rejected(self):
        with self.assertRaises(ValueError):
            config.save_cookie_text("hello world")
        with self.assertRaises(ValueError):
            config.validate_cookie_text("")

    def test_proxy_validation(self):
        self.assertEqual(config.validate_proxy(""), "")
        self.assertEqual(config.validate_proxy("http://127.0.0.1:7890"), "http://127.0.0.1:7890")
        self.assertEqual(config.validate_proxy("socks5://127.0.0.1:1080"), "socks5://127.0.0.1:1080")
        with self.assertRaises(ValueError):
            config.validate_proxy("127.0.0.1:7890")
        with self.assertRaises(ValueError):
            config.validate_proxy("ftp://127.0.0.1:21")


class ThemeAssetTests(unittest.TestCase):
    """Static checks for the light / dark theme wiring in the web UI."""

    def setUp(self):
        self.web = ROOT / "web"
        self.html = (self.web / "index.html").read_text(encoding="utf-8")
        self.css = (self.web / "app.css").read_text(encoding="utf-8")
        self.js = (self.web / "app.js").read_text(encoding="utf-8")

    def test_theme_toggle_markup_and_bootstrap_script(self):
        self.assertIn('id="themeToggle"', self.html)
        self.assertIn('id="themeIconUse"', self.html)
        self.assertIn('href="#i-moon"', self.html)
        self.assertIn('id="i-sun"', self.html)
        self.assertIn('content="light dark"', self.html)
        self.assertIn('localStorage.getItem("linkpick-theme")', self.html)
        self.assertIn("dataset.theme", self.html)

    def test_dark_theme_css_uses_semantic_tokens(self):
        self.assertIn('html[data-theme="dark"]', self.css)
        self.assertIn("--on-ink:", self.css)
        self.assertIn("--on-accent:", self.css)
        self.assertIn("--shadow-color:", self.css)
        # Hard-coded ink shadows would turn into a pale glow in dark mode.
        self.assertNotRegex(self.css, r"box-shadow\s*:[^;{}]*var\(--ink\)")

    def test_theme_controller_and_shell_bridge(self):
        self.assertIn("function initTheme()", self.js)
        self.assertIn("function applyTheme(theme)", self.js)
        self.assertIn("prefers-color-scheme: dark", self.js)
        self.assertIn('postMessage("linkpick-theme:"', self.js)
        self.assertIn("initTheme();", self.js)

    def test_version_consistency(self):
        from app import __version__

        self.assertEqual(__version__, "1.0.8")
        self.assertEqual(config.APP_VERSION, "1.0.8")
        self.assertIn("LinkPick <em>v1.0.8</em>", self.html)


class AutoCookieTests(unittest.TestCase):
    """Static checks for the desktop shell's auto cookie-capture UI."""

    def setUp(self):
        self.web = ROOT / "web"
        self.html = (self.web / "index.html").read_text(encoding="utf-8")
        self.css = (self.web / "app.css").read_text(encoding="utf-8")
        self.js = (self.web / "app.js").read_text(encoding="utf-8")

    def test_auto_cookie_entry_and_platforms(self):
        self.assertIn('id="cookieAuto"', self.html)
        self.assertIn('id="autoCookieBtn"', self.html)
        self.assertIn('id="autoCookiePanel"', self.html)
        self.assertIn('id="clearCookieLogin"', self.html)
        self.assertIn('id="i-key"', self.html)
        for platform in (
            "youtube", "x", "instagram", "xiaohongshu", "bilibili",
            "douyin", "weibo", "tiktok", "doubao",
        ):
            self.assertIn('data-platform="%s"' % platform, self.html)
        self.assertIn(".auto-cookie-panel", self.css)

    def test_auto_cookie_bridge_messages(self):
        self.assertIn("function initCookieAuto()", self.js)
        self.assertIn('"linkpick-open-cookie-login:"', self.js)
        self.assertIn('"linkpick-cookies-updated"', self.js)
        self.assertIn('"linkpick-clear-cookie-login"', self.js)
        self.assertIn('"linkpick-cookie-login-cleared"', self.js)
        self.assertIn('"linkpick-cookie-login-clear-failed"', self.js)
        self.assertIn("initCookieAuto();", self.js)


if __name__ == "__main__":
    unittest.main(verbosity=2)
