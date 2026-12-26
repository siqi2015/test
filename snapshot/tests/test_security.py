"""Path handling and upload limits.

Regression for a verified defect (2026-12-16): /api/load-jsonl and
/api/generate-report joined a query parameter onto OUTPUT_DIR with no check.
os.path.join drops the base for absolute paths and does not stop '..', so
'..\\README.md' returned 500 (file opened, JSON parse failed) instead of 404.
Both now go through safe_result_path.

The pure-function tests need no server. The HTTP tests run only when the
platform is already up, so this file never starts or disturbs a service.
"""
import importlib.util
import json
import os
import unittest
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

spec = importlib.util.spec_from_file_location("es_sec", os.path.join(ROOT, "eval_server.py"))
es = importlib.util.module_from_spec(spec)
spec.loader.exec_module(es)

BASE = "http://127.0.0.1:5050"


def server_up():
    try:
        urllib.request.urlopen(BASE + "/api/prompt-info", timeout=3).read()
        return True
    except Exception:
        return False


class TestSafeResultPath(unittest.TestCase):

    def test_plain_name_resolves_inside(self):
        p = es.safe_result_path("eval_detail_x.jsonl")
        self.assertIsNotNone(p)
        self.assertTrue(p.startswith(os.path.realpath(es.OUTPUT_DIR)))

    def test_parent_traversal_rejected(self):
        for name in ["../README.md", "..\\README.md", "../../etc/passwd",
                     "a/../../README.md", "./../README.md"]:
            self.assertIsNone(es.safe_result_path(name), f"accepted {name!r}")

    def test_absolute_path_rejected(self):
        for name in [os.path.join(ROOT, "README.md"), "C:\\Windows\\win.ini", "/etc/passwd"]:
            self.assertIsNone(es.safe_result_path(name), f"accepted {name!r}")

    def test_empty_and_null_rejected(self):
        for name in ["", None, "x\x00.jsonl", 123]:
            self.assertIsNone(es.safe_result_path(name), f"accepted {name!r}")

    def test_sibling_prefix_not_confused(self):
        """results_evil must not pass just because it starts with 'results'."""
        self.assertIsNone(es.safe_result_path("../results_evil/x.jsonl"))

    def test_subdirectory_inside_is_allowed(self):
        p = es.safe_result_path("sub/eval_detail_x.jsonl")
        self.assertIsNotNone(p)


class TestServerBinding(unittest.TestCase):

    def test_binds_loopback_only(self):
        src = open(os.path.join(ROOT, "eval_server.py"), encoding="utf-8").read()
        self.assertIn('host="127.0.0.1"', src)
        self.assertNotIn('host="0.0.0.0"', src)


@unittest.skipUnless(server_up(), "platform not running; HTTP checks skipped")
class TestHttpTraversal(unittest.TestCase):

    def status(self, route, name):
        url = f"{BASE}{route}?file=" + urllib.parse.quote(name, safe="")
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
        except Exception:
            return None

    def test_load_jsonl_rejects_traversal(self):
        for name in ["../README.md", "..\\README.md", os.path.join(ROOT, "README.md")]:
            self.assertEqual(self.status("/api/load-jsonl", name), 400,
                             f"{name!r} should be rejected with 400")

    def test_generate_report_rejects_traversal(self):
        for name in ["../README.md", os.path.join(ROOT, "README.md")]:
            self.assertEqual(self.status("/api/generate-report", name), 400)

    def test_missing_file_is_404_not_500(self):
        self.assertEqual(self.status("/api/load-jsonl", "__definitely_absent__.jsonl"), 404)


class TestUploadHardeningConfig(unittest.TestCase):
    """2026-12-17 三项加固：debug / MAX_CONTENT_LENGTH / secure_filename。"""

    def test_max_content_length_set_with_headroom(self):
        limit = es.app.config.get("MAX_CONTENT_LENGTH")
        self.assertIsInstance(limit, int)
        # 按历史最大合法上传留足余量
        self.assertGreaterEqual(limit, 128 * 1024 * 1024)

    def test_debug_disabled(self):
        src = open(os.path.join(ROOT, "eval_server.py"), encoding="utf-8").read()
        self.assertIn("debug=False", src)
        self.assertNotIn("debug=True", src)


class TestSafeUploadName(unittest.TestCase):

    def test_traversal_stripped(self):
        for name in ["../../evil.csv", "..\\..\\evil.csv", "a/../../b.csv",
                     "C:\\Windows\\win.ini", "/etc/passwd"]:
            out = es.safe_upload_name(name)
            self.assertNotIn("/", out)
            self.assertNotIn("\\", out)
            self.assertNotIn("..", out)

    def test_unicode_preserved(self):
        # secure_filename 只留 ASCII 会剥没中文名，自写净化必须保留
        self.assertEqual(es.safe_upload_name("璇玑feed评测Prompt_feed.md"),
                         "璇玑feed评测Prompt_feed.md")

    def test_windows_reserved_names_prefixed(self):
        for name in ["CON.csv", "nul", "COM1.txt", "LPT9.md", "aux.csv"]:
            out = es.safe_upload_name(name)
            self.assertNotIn(out.split(".")[0].upper(), es._WIN_RESERVED)

    def test_control_and_reserved_chars_removed(self):
        for bad in ["\x00", "\n", "\r", "<", ">", ":", '"', "|", "?", "*"]:
            self.assertNotIn(bad, es.safe_upload_name(f"a{bad}b.csv"))

    def test_trailing_dots_spaces_stripped(self):
        self.assertEqual(es.safe_upload_name("name. "), "name")
        self.assertEqual(es.safe_upload_name("..name.."), "name")

    def test_empty_and_non_string_fallback(self):
        for name in ["", None, "   ", 123, "..", "/"]:
            self.assertEqual(es.safe_upload_name(name), "unknown")
        self.assertEqual(es.safe_upload_name("", fallback="prompt.md"), "prompt.md")

    def test_length_capped(self):
        self.assertLessEqual(len(es.safe_upload_name("x" * 300 + ".csv")), 120)
        out = es.safe_upload_name("y" * 300 + ".jsonl")
        self.assertLessEqual(len(out), 120)
        self.assertTrue(out.endswith(".jsonl"))


class TestUploadWiring(unittest.TestCase):

    def test_both_upload_sites_sanitized(self):
        src = open(os.path.join(ROOT, "eval_server.py"), encoding="utf-8").read()
        self.assertIn("_CSV_TAG = safe_upload_name(", src)
        self.assertIn("_PROMPT_OVERRIDE_NAME = safe_upload_name(", src)

    def test_report_html_escapes_tag(self):
        src = open(os.path.join(ROOT, "eval_server.py"), encoding="utf-8").read()
        self.assertGreaterEqual(src.count("esc_html(_CSV_TAG)"), 2,
                                "报告标题与数据行的 tag 都要转义")


class TestUploadLimitBehavior(unittest.TestCase):
    """用 Flask test client 在本进程验证 413 与净化接线，不碰运行中的服务。"""

    def test_oversize_upload_rejected_413(self):
        import io as _io
        old = es.app.config["MAX_CONTENT_LENGTH"]
        es.app.config["MAX_CONTENT_LENGTH"] = 1024
        try:
            client = es.app.test_client()
            r = client.post("/api/upload-prompt",
                            data={"file": (_io.BytesIO(b"x" * 4096), "big.md")},
                            content_type="multipart/form-data")
            self.assertEqual(r.status_code, 413)
        finally:
            es.app.config["MAX_CONTENT_LENGTH"] = old

    def test_prompt_upload_name_sanitized_and_reset(self):
        import io as _io
        client = es.app.test_client()
        try:
            r = client.post("/api/upload-prompt",
                            data={"file": (_io.BytesIO("# test".encode("utf-8")),
                                           "../../璇玑 test.md")},
                            content_type="multipart/form-data")
            self.assertEqual(r.status_code, 200)
            name = r.get_json()["name"]
            self.assertNotIn("/", name)
            self.assertNotIn("\\", name)
            self.assertNotIn("..", name)
            self.assertIn("璇玑", name)
        finally:
            es._PROMPT_OVERRIDE = None
            es._PROMPT_OVERRIDE_NAME = None


@unittest.skipUnless(server_up(), "platform not running; HTTP checks skipped")
class TestHttpUploadHardening(unittest.TestCase):

    def test_prompt_upload_traversal_name_sanitized(self):
        import io as _io
        import urllib.request
        boundary = "----secboundary123"
        body = (f"--{boundary}\r\n"
                'Content-Disposition: form-data; name="file"; filename="../../evil.md"\r\n'
                "Content-Type: text/markdown\r\n\r\n# x\r\n"
                f"--{boundary}--\r\n").encode("utf-8")
        req = urllib.request.Request(
            BASE + "/api/upload-prompt", data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                name = json.loads(r.read())["name"]
            self.assertNotIn("/", name)
            self.assertNotIn("\\", name)
            self.assertNotIn("..", name)
        finally:
            urllib.request.urlopen(
                urllib.request.Request(BASE + "/api/reset-prompt", data=b""),
                timeout=20).read()


if __name__ == "__main__":
    unittest.main(verbosity=2)
