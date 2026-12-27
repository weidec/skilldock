import json
import unittest

from skilldock.mcp import LATEST_PROTOCOL
from tests.support import LiveServer, rpc


class McpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live = LiveServer().__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.live.__exit__(None, None, None)

    def call(self, payload):
        status, headers, body = self.live.mcp(payload)
        self.assertEqual(status, 200, (status, body[:400]))
        self.assertIn("application/json", headers["Content-Type"])
        return json.loads(body.decode("utf-8"))

    def test_initialize_and_version_negotiation(self):
        response = self.call(rpc("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "tests", "version": "1"},
        }, request_id=101))
        self.assertEqual(response["id"], 101)
        result = response["result"]
        self.assertEqual(result["protocolVersion"], "2025-03-26")
        self.assertEqual(result["serverInfo"]["name"], "skilldock")
        self.assertEqual(result["serverInfo"]["version"], "1.0.0")
        self.assertIn("tools", result["capabilities"])
        self.assertIn("resources", result["capabilities"])
        self.assertIn("search_skills", result["instructions"])
        # Unknown requested version falls back to the latest supported one.
        response = self.call(rpc("initialize", {"protocolVersion": "1999-01-01"}))
        self.assertEqual(response["result"]["protocolVersion"], LATEST_PROTOCOL)

    def test_notifications_get_202_with_empty_body(self):
        status, _headers, body = self.live.mcp(rpc("notifications/initialized", request_id=None))
        self.assertEqual(status, 202)
        self.assertEqual(body, b"")
        status, _headers, body = self.live.mcp({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 9}})
        self.assertEqual(status, 202)
        self.assertEqual(body, b"")

    def test_ping(self):
        self.assertEqual(self.call(rpc("ping", {}, 2))["result"], {})

    def test_tools_list(self):
        response = self.call(rpc("tools/list", {}, 3))
        tools = response["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], ["search_skills", "list_skills", "get_skill", "read_skill_file"])
        for tool in tools:
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertTrue(tool["description"])
            self.assertEqual(tool["annotations"], {"readOnlyHint": True, "openWorldHint": False})
        search_schema = tools[0]["inputSchema"]
        self.assertEqual(search_schema["required"], ["query"])
        self.assertEqual(search_schema["additionalProperties"], False)

    def test_tool_list_skills(self):
        response = self.call(rpc("tools/call", {"name": "list_skills", "arguments": {}}, 4))
        result = response["result"]
        self.assertFalse(result["isError"])
        self.assertIn("12 个技能", result["content"][0]["text"])
        self.assertEqual(result["structuredContent"]["total"], 12)
        self.assertEqual(len(result["structuredContent"]["skills"]), 12)
        response = self.call(rpc("tools/call", {"name": "list_skills", "arguments": {"category": "效率方法"}}, 5))
        self.assertEqual(response["result"]["structuredContent"]["total"], 2)

    def test_tool_search_skills(self):
        response = self.call(rpc("tools/call", {"name": "search_skills", "arguments": {"query": "会议", "limit": 1}}, 6))
        result = response["result"]
        self.assertFalse(result["isError"])
        self.assertIn("meeting-notes", result["content"][0]["text"])
        self.assertEqual(result["structuredContent"]["returned"], 1)
        self.assertGreaterEqual(result["structuredContent"]["total"], 2)
        response = self.call(rpc("tools/call", {"name": "search_skills", "arguments": {"query": "合同"}}, 7))
        self.assertEqual(response["result"]["structuredContent"]["skills"][0]["name"], "contract-review")
        response = self.call(rpc("tools/call", {"name": "search_skills", "arguments": {"query": "zzzz"}}, 8))
        self.assertFalse(response["result"]["isError"])
        self.assertEqual(response["result"]["structuredContent"]["total"], 0)
        response = self.call(rpc("tools/call", {"name": "search_skills", "arguments": {"query": ""}}, 9))
        self.assertTrue(response["result"]["isError"])

    def test_tool_get_skill(self):
        response = self.call(rpc("tools/call", {"name": "get_skill", "arguments": {"name": "meeting-notes"}}, 10))
        result = response["result"]
        self.assertFalse(result["isError"])
        text = result["content"][0]["text"]
        self.assertTrue(text.startswith("---\nname: meeting-notes\n"))
        self.assertIn("# 会议纪要", text)
        self.assertEqual(result["structuredContent"]["files"], ["references/follow-up-email-example.md"])
        response = self.call(rpc("tools/call", {"name": "get_skill", "arguments": {"name": "nope"}}, 11))
        self.assertTrue(response["result"]["isError"])
        self.assertIn("not found", response["result"]["content"][0]["text"])

    def test_tool_read_skill_file_and_traversal(self):
        response = self.call(rpc("tools/call", {
            "name": "read_skill_file",
            "arguments": {"name": "data-analysis", "path": "references/analysis-playbook.md"},
        }, 12))
        result = response["result"]
        self.assertFalse(result["isError"])
        self.assertIn("数据分析检查手册", result["content"][0]["text"])
        for bad in ["../../pyproject.toml", "C:/Windows/win.ini", "../meeting-notes/SKILL.md", "references/../../x"]:
            with self.subTest(path=bad):
                response = self.call(rpc("tools/call", {
                    "name": "read_skill_file",
                    "arguments": {"name": "data-analysis", "path": bad},
                }, 13))
                self.assertTrue(response["result"]["isError"])
        response = self.call(rpc("tools/call", {"name": "unknown_tool", "arguments": {}}, 14))
        self.assertTrue(response["result"]["isError"])
        self.assertIn("Unknown tool", response["result"]["content"][0]["text"])

    def test_resources_list_templates_and_read(self):
        response = self.call(rpc("resources/list", {}, 15))
        resources = response["result"]["resources"]
        self.assertEqual(len(resources), 12)
        self.assertEqual(resources[0]["uri"], "skilldock://skills/meeting-notes")
        self.assertEqual(resources[0]["mimeType"], "text/markdown")
        self.assertIn("description", resources[0])
        templates = self.call(rpc("resources/templates/list", {}, 16))["result"]["resourceTemplates"]
        self.assertEqual(templates[0]["uriTemplate"], "skilldock://skills/{name}")
        self.assertIn("{name}/files/{path}", templates[1]["uriTemplate"])

        response = self.call(rpc("resources/read", {"uri": "skilldock://skills/contract-review"}, 17))
        text = response["result"]["contents"][0]["text"]
        self.assertIn("# 合同风险审阅", text)
        response = self.call(rpc("resources/read", {
            "uri": "skilldock://skills/slide-outline/files/references/story-arcs.md",
        }, 18))
        self.assertIn("SCQA", response["result"]["contents"][0]["text"])
        response = self.call(rpc("resources/read", {"uri": "skilldock://skills/nope"}, 19))
        self.assertIn("error", response)
        self.assertEqual(response["error"]["code"], -32002)
        response = self.call(rpc("resources/read", {"uri": "skilldock://skills/data-analysis/files/../../pyproject.toml"}, 20))
        self.assertIn("error", response)

    def test_prompts_list_and_unknown_method(self):
        self.assertEqual(self.call(rpc("prompts/list", {}, 21))["result"], {"prompts": []})
        response = self.call(rpc("does/not/exist", {}, 22))
        self.assertEqual(response["error"]["code"], -32601)

    def test_batch_requests(self):
        status, _headers, body = self.live.mcp([
            rpc("ping", {}, 30),
            rpc("tools/list", {}, 31),
            rpc("notifications/initialized", request_id=None),
        ])
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertIsInstance(payload, list)
        self.assertEqual([item["id"] for item in payload], [30, 31])
        self.assertEqual(len(payload[1]["result"]["tools"]), 4)

    def test_http_error_paths(self):
        status, headers, body = self.live.mcp(b"{not json")
        self.assertEqual(status, 400)
        payload = json.loads(body)
        self.assertEqual(payload["error"]["code"], -32700)
        self.assertIsNone(payload["id"])
        self.assertIn("application/json", headers["Content-Type"])

        status, _headers, body = self.live.mcp({"jsonrpc": "2.0", "id": 40, "method": "ping"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["id"], 40)

        payload = json.dumps(rpc("ping", {}, 41)).encode()
        status, _headers, body = self.live.fetch("/mcp", method="POST", body=payload, headers={"Content-Type": "text/plain"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["id"], 41)

        status, _headers, body = self.live.fetch("/mcp", method="POST", body=b"")
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
