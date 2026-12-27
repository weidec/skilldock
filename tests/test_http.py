import io
import json
import unittest
import urllib.parse
import zipfile

from tests.support import LiveServer


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live = LiveServer().__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.live.__exit__(None, None, None)

    def test_index_served_with_security_headers(self):
        status, headers, body = self.live.fetch("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["Content-Type"])
        self.assertIn("Content-Security-Policy", headers)
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        html = body.decode("utf-8")
        self.assertIn("通用技能库", html)
        self.assertIn("/assets/app.js", html)
        self.assertNotIn("https://cdn", html)
        self.assertNotIn('src="http', html)
        self.assertNotIn('href="http', html)

    def test_static_assets(self):
        for path, expected in [
            ("/assets/styles.css", "text/css"),
            ("/assets/app.js", "text/javascript"),
            ("/assets/logo.svg", "image/svg+xml"),
            ("/favicon.svg", "image/svg+xml"),
        ]:
            with self.subTest(path=path):
                status, headers, body = self.live.fetch(path)
                self.assertEqual(status, 200)
                self.assertIn(expected, headers["Content-Type"])
                self.assertGreater(len(body), 100)
        self.assertEqual(self.live.fetch("/assets/../app.py")[0], 404)

    def test_head_has_no_body(self):
        status, headers, body = self.live.fetch("/api/health", method="HEAD")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertGreater(int(headers["Content-Length"]), 0)

    def test_health_and_version(self):
        payload = self.live.json("/api/health")
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["service"], "skilldock")
        self.assertEqual(payload["version"], "1.0.0")
        self.assertEqual(payload["skills"], 12)
        self.assertEqual(payload["warnings"], 0)
        self.assertIsInstance(payload["uptime_seconds"], (int, float))

    def test_skills_list_shape(self):
        payload = self.live.json("/api/skills")
        self.assertEqual(payload["total"], 12)
        self.assertEqual(payload["skill_count"], 12)
        self.assertEqual(len(payload["skills"]), 12)
        self.assertEqual(payload["version"], "1.0.0")
        self.assertEqual([c["name"] for c in payload["categories"]], ["沟通表达", "思考分析", "产品与汇报", "效率方法"])
        first = payload["skills"][0]
        self.assertEqual(first["name"], "meeting-notes")
        for key in ("title", "description", "category", "tags", "version", "license", "icon", "file_count", "char_count"):
            self.assertIn(key, first)
        self.assertNotIn("raw", first)
        self.assertNotIn("html", first)

    def test_skills_search_and_filter(self):
        payload = self.live.json("/api/skills?" + urllib.parse.urlencode({"q": "会议"}))
        names = [s["name"] for s in payload["skills"]]
        self.assertIn("meeting-notes", names)
        self.assertEqual(payload["query"], "会议")
        payload = self.live.json("/api/skills?" + urllib.parse.urlencode({"category": "思考分析"}))
        self.assertEqual(payload["total"], 3)
        self.assertTrue(all(s["category"] == "思考分析" for s in payload["skills"]))
        payload = self.live.json("/api/skills?q=nothing-matches-this")
        self.assertEqual(payload["skills"], [])
        self.assertEqual(payload["total"], 0)
        # the unfiltered total is still reported for the count pill
        self.assertEqual(payload["skill_count"], 12)

    def test_skill_detail_and_reference_file(self):
        detail = self.live.json("/api/skills/meeting-notes")
        self.assertEqual(detail["name"], "meeting-notes")
        self.assertEqual(detail["title"], "会议纪要")
        self.assertTrue(detail["raw"].startswith("---\nname: meeting-notes\n"))
        self.assertIn("<h1>会议纪要</h1>", detail["html"])
        self.assertIn('<pre><code class="language-markdown">', detail["html"])
        self.assertEqual(detail["files"], [{"path": "references/follow-up-email-example.md", "size": 2080}])
        self.assertIn("metadata", detail["frontmatter"])

        status, headers, body = self.live.fetch("/api/skills/meeting-notes/files/references/follow-up-email-example.md")
        self.assertEqual(status, 200)
        self.assertIn("text/markdown", headers["Content-Type"])
        self.assertIn("会后跟进邮件范例", body.decode("utf-8"))

        contract = self.live.json("/api/skills/contract-review")
        self.assertIn("<table>", contract["html"])
        self.assertIn("常见风险类型速查", contract["html"])

    def test_skill_download_is_a_valid_zip(self):
        status, headers, body = self.live.fetch("/api/skills/meeting-notes/download")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/zip")
        self.assertIn('filename="meeting-notes.zip"', headers["Content-Disposition"])
        with zipfile.ZipFile(io.BytesIO(body)) as zf:
            self.assertIn("meeting-notes/SKILL.md", zf.namelist())
            self.assertIn("meeting-notes/references/follow-up-email-example.md", zf.namelist())
            self.assertIsNone(zf.testzip())

    def test_export_all(self):
        status, _headers, body = self.live.fetch("/api/export")
        self.assertEqual(status, 200)
        self.assertGreater(len(body), 40000)
        with zipfile.ZipFile(io.BytesIO(body)) as zf:
            names = zf.namelist()
            self.assertIn("skilldock-manifest.json", names)
            self.assertEqual(len([n for n in names if n.endswith("/SKILL.md")]), 12)
            manifest = json.loads(zf.read("skilldock-manifest.json"))
            self.assertIn("SkillDock", manifest["generator"])

    def test_unknown_routes_and_errors_are_json(self):
        for path in ["/api/skills/nope", "/api/skills/nope/download", "/api/skills/meeting-notes/files/nope.md", "/api/nope", "/nope"]:
            with self.subTest(path=path):
                status, headers, body = self.live.fetch(path)
                self.assertEqual(status, 404)
                self.assertIn("application/json", headers["Content-Type"])
                payload = json.loads(body)
                self.assertIn("error", payload)
                self.assertIn("message", payload)
        status, _headers, body = self.live.fetch("/api/skills")
        self.assertEqual(status, 200)
        self.assertNotIn("exception", body.decode("utf-8").lower())

    def test_path_traversal_is_not_served(self):
        candidates = [
            "/api/skills/meeting-notes/files/..%2F..%2Fpyproject.toml",
            "/api/skills/meeting-notes/files/references%2F..%2F..%2F..%2FREADME.md",
            "/api/skills/meeting-notes/files/%2Fetc%2Fpasswd",
            "/api/skills/meeting-notes/files/..%5C..%5CREADME.md",
            "/assets/..%2Fapp.py",
            "/api/skills/..%2F..%2Fsecret",
        ]
        for path in candidates:
            with self.subTest(path=path):
                status, _headers, body = self.live.fetch(path)
                self.assertIn(status, (400, 404))
                text = body.decode("utf-8", "replace")
                self.assertNotIn("root =", text)
                self.assertNotIn("requires-python", text)

    def test_read_only_api_rejects_writes(self):
        status, _headers, body = self.live.fetch("/api/skills", method="POST", body={"name": "evil"})
        self.assertEqual(status, 405)
        self.assertEqual(json.loads(body)["error"], "method_not_allowed")
        status, _headers, _body = self.live.fetch("/api/skills/meeting-notes", method="DELETE")
        self.assertEqual(status, 405)

    def test_options_cors_preflight(self):
        status, headers, body = self.live.fetch("/api/skills", method="OPTIONS")
        self.assertEqual(status, 204)
        self.assertEqual(body, b"")
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")
        self.assertIn("POST", headers.get("Access-Control-Allow-Methods", ""))

    def test_mcp_get_is_405_with_allow_post(self):
        status, headers, body = self.live.fetch("/mcp")
        self.assertEqual(status, 405)
        self.assertEqual(headers.get("Allow"), "POST")
        self.assertIn("Streamable HTTP", json.loads(body)["message"])
        status, headers, _body = self.live.fetch("/mcp", method="DELETE")
        self.assertEqual(status, 405)
        self.assertEqual(headers.get("Allow"), "POST")

    def test_head_mcp_is_not_500(self):
        status, _headers, _body = self.live.fetch("/mcp", method="HEAD")
        self.assertEqual(status, 405)


if __name__ == "__main__":
    unittest.main()
