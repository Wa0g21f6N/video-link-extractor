from __future__ import annotations

import hashlib
import http.client
import json
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, quote, urlparse

import requests

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import config, httpkit  # noqa: E402
from app.httpkit import AppError  # noqa: E402
from app.server import create_server  # noqa: E402
from app.store import public_job  # noqa: E402

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24


class _IsolatedConfig(unittest.TestCase):
    """Point every mutable config path at a throw-away directory."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        self._patches = [
            mock.patch.object(config, "DATA_DIR", self.root),
            mock.patch.object(config, "JOBS_DIR", self.root / "jobs"),
            mock.patch.object(config, "CACHE_DIR", self.root / "cache"),
            mock.patch.object(config, "PROBE_DIR", self.root / "cache" / "probes"),
            mock.patch.object(config, "IMAGE_CACHE_DIR", self.root / "cache" / "images"),
            mock.patch.object(config, "TMP_DIR", self.root / "tmp"),
            mock.patch.object(config, "SETTINGS_PATH", self.root / "settings.json"),
            mock.patch.object(config, "COOKIE_PATH", self.root / "cookies.txt"),
        ]
        for p in self._patches:
            p.start()
        config.ensure_dirs()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        self._td.cleanup()


class CookieMatchingTests(_IsolatedConfig):
    def _write(self, lines: list[str]) -> str:
        path = self.root / "cookies.txt"
        path.write_text("# Netscape HTTP Cookie File\n" + "\n".join(lines) + "\n", encoding="utf-8")
        return str(path)

    def test_host_only_cookie_is_not_sent_to_subdomains(self):
        path = self._write(["example.com\tFALSE\t/\tFALSE\t0\tHOSTONLY\t1"])
        self.assertIn("HOSTONLY=1", config.cookie_header_for("https://example.com/", path))
        self.assertEqual(config.cookie_header_for("https://sub.example.com/", path), "")
        self.assertEqual(config.cookie_header_for("https://notexample.com/", path), "")
        self.assertEqual(config.cookie_header_for("https://example.com.evil.test/", path), "")

    def test_include_subdomains_flag_is_honored(self):
        path = self._write([
            "example.com\tTRUE\t/\tFALSE\t0\tSUBDOMAINS\t1",
            ".example.org\tTRUE\t/\tFALSE\t0\tDOTTED\t1",
            ".example.net\tFALSE\t/\tFALSE\t0\tDOTTEDFALSE\t1",
        ])
        header = config.cookie_header_for("https://a.b.example.com/", path)
        self.assertIn("SUBDOMAINS=1", header)
        header = config.cookie_header_for("https://badexample.com/", path)
        self.assertNotIn("SUBDOMAINS=1", header)
        header = config.cookie_header_for("https://www.example.org/", path)
        self.assertIn("DOTTED=1", header)
        header = config.cookie_header_for("https://www.example.net/", path)
        self.assertNotIn("DOTTEDFALSE=1", header)
        header = config.cookie_header_for("https://example.net/", path)
        self.assertIn("DOTTEDFALSE=1", header)

    def test_cookie_path_boundaries(self):
        path = self._write([
            "example.com\tFALSE\t/foo\tFALSE\t0\tFOO\t1",
            "example.com\tFALSE\t/\tFALSE\t0\tROOT\t1",
            "example.com\tFALSE\t/bar/\tFALSE\t0\tBAR\t1",
        ])
        header = config.cookie_header_for("https://example.com/foo", path)
        self.assertIn("FOO=1", header)
        self.assertIn("ROOT=1", header)
        header = config.cookie_header_for("https://example.com/foo/bar", path)
        self.assertIn("FOO=1", header)
        header = config.cookie_header_for("https://example.com/foobar", path)
        self.assertNotIn("FOO=1", header)
        self.assertIn("ROOT=1", header)
        header = config.cookie_header_for("https://example.com/bar/x", path)
        self.assertIn("BAR=1", header)
        header = config.cookie_header_for("https://example.com/bar", path)
        self.assertNotIn("BAR=1", header)

    def test_secure_cookies_need_https(self):
        path = self._write(["example.com\tFALSE\t/\tTRUE\t0\tSEC\t1"])
        self.assertEqual(config.cookie_header_for("http://example.com/", path), "")
        self.assertIn("SEC=1", config.cookie_header_for("https://example.com/", path))


class ImageTargetValidationTests(_IsolatedConfig):
    def test_rejects_non_http_and_private_targets(self):
        blocked = [
            "file:///etc/passwd",
            "ftp://example.com/a.png",
            "http://127.0.0.1/a.png",
            "http://127.0.0.2:8080/a.png",
            "http://localhost/a.png",
            "http://foo.localhost/a.png",
            "http://10.0.0.1/a.png",
            "http://172.16.0.1/a.png",
            "http://192.168.1.1/a.png",
            "http://169.254.169.254/latest/meta-data/",
            "http://[::1]/a.png",
            "http://[::ffff:127.0.0.1]/a.png",
            "http://0.0.0.0/a.png",
            "http://100.64.0.1/a.png",
            "http://user:pass@example.com/a.png",
            "https://example.com:notaport/a.png",
        ]
        for url in blocked:
            with self.subTest(url=url):
                with self.assertRaises(AppError) as cm:
                    httpkit.validate_remote_target(url)
                self.assertEqual(cm.exception.code, "BAD_URL")

    def test_allows_public_ip_literal(self):
        httpkit.validate_remote_target("https://93.184.216.34/a.png")

    def _public_dns(self, host, port, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    def test_dns_results_are_all_checked(self):
        with mock.patch.object(httpkit.socket, "getaddrinfo", side_effect=self._public_dns) as gi:
            httpkit.validate_remote_target("https://cdn.example.test/a.png")
        self.assertTrue(gi.called)
        mixed = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
        ]
        with mock.patch.object(httpkit.socket, "getaddrinfo", return_value=mixed):
            with self.assertRaises(AppError):
                httpkit.validate_remote_target("https://mixed.example.test/a.png")
        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", 443))]
        with mock.patch.object(httpkit.socket, "getaddrinfo", return_value=private):
            with self.assertRaises(AppError):
                httpkit.validate_remote_target("https://internal.example.test/a.png")


class _FakeResponse:
    def __init__(self, status=200, headers=None, chunks=(PNG_BYTES,)):
        self.status_code = status
        self.headers = headers or {}
        self._chunks = list(chunks)
        self.closed = False

    def iter_content(self, size):
        for chunk in self._chunks:
            yield chunk

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class _FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class ImageProxyNetworkTests(_IsolatedConfig):
    def _public_dns(self, host, port, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    def test_redirect_to_private_target_is_blocked_before_second_request(self):
        session = _FakeSession([_FakeResponse(302, {"Location": "http://127.0.0.1:9/secret"})])
        with mock.patch.object(httpkit.socket, "getaddrinfo", side_effect=self._public_dns), \
                mock.patch.object(httpkit, "_session", return_value=session):
            with self.assertRaises(AppError) as cm:
                httpkit._request_remote_image("https://cdn.example.test/a.png", {})
        self.assertEqual(cm.exception.code, "BAD_URL")
        self.assertEqual(len(session.calls), 1)
        self.assertEqual(session.calls[0][0], "https://cdn.example.test/a.png")
        self.assertFalse(session.calls[0][1]["allow_redirects"])

    def test_public_image_is_fetched_then_cached(self):
        session = _FakeSession([_FakeResponse(200, {"Content-Type": "image/png"})])
        with mock.patch.object(httpkit.socket, "getaddrinfo", side_effect=self._public_dns), \
                mock.patch.object(httpkit, "_session", return_value=session):
            data, ctype = httpkit.fetch_remote_image("https://cdn.example.test/a.png")
        self.assertEqual(data, PNG_BYTES)
        self.assertEqual(ctype, "image/png")
        self.assertEqual(len(session.calls), 1)
        with mock.patch.object(httpkit.socket, "getaddrinfo", side_effect=self._public_dns), \
                mock.patch.object(httpkit, "_session", return_value=session):
            data2, ctype2 = httpkit.fetch_remote_image("https://cdn.example.test/a.png")
        self.assertEqual(data2, PNG_BYTES)
        self.assertEqual(ctype2, "image/png")
        self.assertEqual(len(session.calls), 1)

    def test_blocked_target_is_not_served_from_old_cache(self):
        url = "http://127.0.0.1:9/secret.png"
        key = hashlib.sha1((url + "|").encode("utf-8")).hexdigest()
        (config.IMAGE_CACHE_DIR / f"{key}.bin").write_bytes(PNG_BYTES)
        (config.IMAGE_CACHE_DIR / f"{key}.json").write_text(json.dumps({"content_type": "image/png"}), encoding="utf-8")
        with self.assertRaises(AppError) as cm:
            httpkit.fetch_remote_image(url)
        self.assertEqual(cm.exception.code, "BAD_URL")


class ImageSignatureTests(_IsolatedConfig):
    def test_signature_roundtrip_and_tampering(self):
        url = "https://cdn.example.com/a.jpg?x=1"
        ref = "https://example.com/post/1"
        sig = config.sign_image_url(url, ref)
        self.assertTrue(config.verify_image_signature(url, ref, sig))
        self.assertFalse(config.verify_image_signature(url + "x", ref, sig))
        self.assertFalse(config.verify_image_signature(url, ref + "x", sig))
        flipped = sig[:-1] + ("0" if sig[-1] != "0" else "1")
        self.assertFalse(config.verify_image_signature(url, ref, flipped))
        self.assertFalse(config.verify_image_signature(url, ref, ""))
        proxy = httpkit.image_proxy_url(url, ref)
        qs = parse_qs(urlparse(proxy).query)
        self.assertEqual(qs["url"][0], url)
        self.assertEqual(qs["ref"][0], ref)
        self.assertTrue(config.verify_image_signature(url, ref, qs["sig"][0]))

    def test_key_is_persisted_in_data_dir(self):
        key = config.image_sign_key()
        path = config.DATA_DIR / "image-signing.key"
        self.assertTrue(path.is_file())
        with mock.patch.dict(config._image_keys, clear=True):
            self.assertEqual(config.image_sign_key(), key)

    def test_legacy_job_cover_url_is_resigned(self):
        url = "https://cdn.example.com/a.jpg"
        ref = "https://example.com/post/1"
        legacy = "/api/image?url=" + quote(url, safe="") + "&ref=" + quote(ref, safe="")
        job = {"id": "a" * 12, "status": "done", "cover": legacy, "results": []}
        out = public_job(job)
        qs = parse_qs(urlparse(out["cover"]).query)
        self.assertEqual(qs["url"][0], url)
        self.assertEqual(qs["ref"][0], ref)
        self.assertTrue(config.verify_image_signature(url, ref, qs["sig"][0]))


class ApiSecurityTests(_IsolatedConfig):
    def setUp(self):
        super().setUp()
        self.httpd = create_server("127.0.0.1", 0)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True,
        )
        self.thread.start()
        self.token = self.httpd.state.csrf_token
        self.origin = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=3)
        super().tearDown()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)
        h = dict(headers or {})
        payload = None
        if body is not None:
            if isinstance(body, str):
                payload = body.encode("utf-8")
            else:
                payload = json.dumps(body).encode("utf-8")
                h.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=payload, headers=h)
        resp = conn.getresponse()
        data = resp.read()
        status = resp.status
        resp_headers = dict(resp.getheaders())
        conn.close()
        return status, resp_headers, data

    def json_error(self, data):
        return json.loads(data.decode("utf-8"))["error"]["code"]

    def test_index_injects_random_token_and_version(self):
        status, _, data = self.request("GET", "/")
        body = data.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn(f'<meta name="linkpick-token" content="{self.token}">', body)
        self.assertNotIn("__CSRF_TOKEN__", body)
        self.assertIn("LinkPick <em>v1.0.8</em>", body)

    def test_api_token_and_content_type(self):
        status, _, data = self.request("POST", "/api/parse", {"input": ""})
        self.assertEqual(status, 403)
        self.assertEqual(self.json_error(data), "FORBIDDEN")

        status, _, data = self.request(
            "POST", "/api/parse", '{"input": ""}',
            {"X-LinkPick-Token": self.token, "Content-Type": "text/plain"},
        )
        self.assertEqual(status, 415)
        self.assertEqual(self.json_error(data), "UNSUPPORTED_MEDIA_TYPE")

        status, _, data = self.request(
            "POST", "/api/parse", {"input": ""},
            {"X-LinkPick-Token": self.token, "Origin": self.origin},
        )
        self.assertEqual(status, 400)
        self.assertEqual(self.json_error(data), "NO_URL")

        status, _, data = self.request("GET", "/api/settings")
        self.assertEqual(status, 403)
        status, _, data = self.request("GET", "/api/settings", headers={"X-LinkPick-Token": self.token})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["version"], "1.0.8")
        self.assertFalse((self.root / "cookies.txt").exists())

    def test_cross_origin_cross_site_and_null_origin_rejected(self):
        headers = {"X-LinkPick-Token": self.token}
        for origin in ("http://evil.example", "null"):
            with self.subTest(origin=origin):
                status, _, _ = self.request("GET", "/api/jobs", headers={**headers, "Origin": origin})
                self.assertEqual(status, 403)
                status, _, _ = self.request(
                    "PUT", "/api/settings", {"proxy": ""},
                    {**headers, "Origin": origin},
                )
                self.assertEqual(status, 403)
        status, _, _ = self.request(
            "GET", "/api/jobs", headers={**headers, "Sec-Fetch-Site": "cross-site"},
        )
        self.assertEqual(status, 403)
        status, _, _ = self.request(
            "GET", "/api/jobs", headers={**headers, "Sec-Fetch-Site": "same-origin", "Origin": self.origin},
        )
        self.assertEqual(status, 200)

    def test_dns_rebinding_host_header_is_rejected(self):
        for host in ("evil.example", f"evil.example:{self.port}", "attacker.test"):
            with self.subTest(host=host):
                status, _, _ = self.request("GET", "/api/health", headers={"Host": host})
                self.assertEqual(status, 403)
                status, _, _ = self.request("GET", "/", headers={"Host": host})
                self.assertEqual(status, 403)
        status, _, data = self.request("GET", "/api/health", headers={"Host": f"localhost:{self.port}"})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(data)["ok"])

    def test_health_is_public_and_media_routes_skip_token(self):
        status, _, _ = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        # A valid-looking job id with a download suffix must not be rejected
        # by the token guard; it reaches the route and returns 404 instead.
        status, _, data = self.request("GET", "/api/jobs/deadbeef/zip")
        self.assertEqual(status, 404)
        self.assertEqual(self.json_error(data), "NOT_FOUND")
        status, _, _ = self.request("GET", "/api/jobs")
        self.assertEqual(status, 403)

    def test_settings_update_requires_token(self):
        status, _, _ = self.request("PUT", "/api/settings", {"proxy": ""}, {"Origin": self.origin})
        self.assertEqual(status, 403)
        status, _, data = self.request(
            "PUT", "/api/settings", {"proxy": ""},
            {"X-LinkPick-Token": self.token, "Origin": self.origin},
        )
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(data)["ok"])

    def test_rejected_post_does_not_desync_keep_alive_connection(self):
        session = requests.Session()
        try:
            first = session.post(
                f"http://127.0.0.1:{self.port}/api/parse",
                json={"input": "https://example.com/"}, timeout=8,
            )
            self.assertEqual(first.status_code, 403)
            self.assertIn("close", (first.headers.get("Connection") or "").lower())
            second = session.get(f"http://127.0.0.1:{self.port}/api/health", timeout=8)
            self.assertEqual(second.status_code, 200)
            self.assertTrue(second.json()["ok"])
        finally:
            session.close()

    def test_image_proxy_requires_signature_and_blocks_private_targets(self):
        public_url = "https://cdn.example.test/a.png"
        unsigned = "/api/image?url=" + quote(public_url, safe="")
        status, _, data = self.request("GET", unsigned)
        self.assertEqual(status, 403)
        self.assertEqual(self.json_error(data), "FORBIDDEN")

        signed = httpkit.image_proxy_url(public_url)
        tampered = signed[:-1] + ("0" if signed[-1] != "0" else "1")
        status, _, _ = self.request("GET", tampered)
        self.assertEqual(status, 403)

        internal_url = "http://127.0.0.1:9/secret.png"
        signed_internal = httpkit.image_proxy_url(internal_url)
        status, _, data = self.request("GET", signed_internal)
        self.assertEqual(status, 400)
        self.assertEqual(self.json_error(data), "BAD_URL")

        with mock.patch.object(httpkit, "fetch_remote_image", return_value=(PNG_BYTES, "image/png")) as fetch:
            status, headers, data = self.request("GET", signed)
        self.assertEqual(status, 200)
        self.assertEqual(data, PNG_BYTES)
        self.assertEqual(headers.get("Content-Type"), "image/png")
        self.assertTrue(headers.get("Cache-Control", "").startswith("private"))
        fetch.assert_called_once_with(public_url, "")


class FrontendSecurityAssetTests(unittest.TestCase):
    def test_token_meta_and_header_wiring(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn('<meta name="linkpick-token" content="__CSRF_TOKEN__">', html)
        self.assertIn("function csrfToken()", js)
        self.assertIn("X-LinkPick-Token", js)
        self.assertIn("document.querySelector('meta[name=\"linkpick-token\"]')", js)


if __name__ == "__main__":
    unittest.main(verbosity=2)
