import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from skilldock.cli import (
    AGENT_DIRS,
    _bridge_endpoint,
    _safe_extract,
    resolve_install_dir,
)
from tests.support import LiveServer, ROOT


def run_cli(*args, cwd=None, input_text=None, timeout=30):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    # `python -m skilldock` should resolve from the repo even when the test
    # changes cwd to a temporary project directory.
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "skilldock", *args],
        cwd=str(cwd or ROOT),
        input=input_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
    )


class CliBrowseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live = LiveServer().__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.live.__exit__(None, None, None)

    def test_validate_bundled(self):
        result = run_cli("validate")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS", result.stdout)
        self.assertIn("12 skills validated", result.stdout)
        self.assertNotIn("warning", result.stderr.lower())

    def test_list_text_and_json(self):
        result = run_cli("list", "--url", self.live.base)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("meeting-notes", result.stdout)
        self.assertIn("12 skill(s)", result.stdout)
        result = run_cli("list", "--json", "--url", self.live.base)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(len(payload), 12)
        self.assertEqual(payload[0]["name"], "meeting-notes")

    def test_search_and_show(self):
        result = run_cli("search", "合同", "--url", self.live.base)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("contract-review", result.stdout)
        result = run_cli("search", "zzzz-nothing", "--url", self.live.base)
        self.assertEqual(result.returncode, 1)
        result = run_cli("show", "meeting-notes", "--url", self.live.base)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("---\nname: meeting-notes"))
        self.assertIn("references/follow-up-email-example.md", result.stdout)
        result = run_cli("show", "missing", "--url", self.live.base)
        self.assertEqual(result.returncode, 1)
        self.assertIn("404", result.stderr)

    def test_healthcheck(self):
        result = run_cli("healthcheck", "--url", self.live.base)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ok", result.stdout)
        self.assertIn("12 skills", result.stdout)
        result = run_cli("healthcheck", "--url", "http://127.0.0.1:9")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unhealthy", result.stderr)

    def test_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "bundle.zip"
            result = run_cli("export", "--url", self.live.base, "-o", str(out))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(out.is_file())
            with zipfile.ZipFile(out) as zf:
                self.assertEqual(len([n for n in zf.namelist() if n.endswith("/SKILL.md")]), 12)
            result = run_cli("export", "--url", self.live.base, "-o", str(out))
            self.assertEqual(result.returncode, 1)
            self.assertIn("already exists", result.stderr)
            result = run_cli("export", "--url", self.live.base, "-o", str(out), "--force")
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_install_single_skip_and_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            skills_root = Path(tmp) / "agent-skills"
            result = run_cli("install", "meeting-notes", "--dir", str(skills_root), "--url", self.live.base)
            self.assertEqual(result.returncode, 0, result.stderr)
            target = skills_root / "meeting-notes"
            skill_md = target / "SKILL.md"
            reference = target / "references" / "follow-up-email-example.md"
            self.assertTrue(skill_md.is_file())
            self.assertTrue(reference.is_file())
            self.assertTrue(skill_md.read_text(encoding="utf-8").startswith("---\nname: meeting-notes"))
            self.assertIn("Installing into", result.stdout)
            self.assertIn("Done. 1 installed, 0 skipped.", result.stdout)

            skill_md.write_text("tampered", encoding="utf-8")
            result = run_cli("install", "meeting-notes", "--dir", str(skills_root), "--url", self.live.base)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("skip", result.stdout)
            self.assertEqual(skill_md.read_text(encoding="utf-8"), "tampered")

            result = run_cli("install", "meeting-notes", "--dir", str(skills_root), "--url", self.live.base, "--force")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(skill_md.read_text(encoding="utf-8").startswith("---\nname: meeting-notes"))
            self.assertEqual(len(list(skills_root.iterdir())), 1)
            self.assertEqual(list(skills_root.glob(".skilldock-*")), [])

    def test_install_all_and_project_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_cli("install", "--all", "--dir", str(Path(tmp) / "all"), "--url", self.live.base)
            self.assertEqual(result.returncode, 0, result.stderr)
            installed = sorted(p.name for p in (Path(tmp) / "all").iterdir() if p.is_dir())
            self.assertEqual(len(installed), 12)
            self.assertIn("prompt-polish", installed)

            project = Path(tmp) / "project"
            project.mkdir()
            result = run_cli("install", "meeting-notes", "--project", "--agent", "universal", "--url", self.live.base, cwd=project)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((project / ".agents" / "skills" / "meeting-notes" / "SKILL.md").is_file())

    def test_install_rejects_unknown_and_bad_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_cli("install", "no-such-skill", "--dir", tmp, "--url", self.live.base)
            self.assertEqual(result.returncode, 1)
            self.assertIn("404", result.stderr)
            result = run_cli("install", "../evil", "--dir", tmp, "--url", self.live.base)
            self.assertEqual(result.returncode, 1)
            self.assertIn("Invalid skill name", result.stderr)
            result = run_cli("install", "--dir", tmp, "--url", self.live.base)
            self.assertEqual(result.returncode, 1)
            self.assertIn("Specify one or more skill names", result.stderr)

    def test_unreachable_server_is_a_clean_error(self):
        result = run_cli("list", "--url", "http://127.0.0.1:9")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Cannot reach SkillDock", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_mcp_stdio_bridge(self):
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "bridge-test", "version": "1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_skill", "arguments": {"name": "contract-review"}}},
        ]
        input_text = "\n".join(json.dumps(m) for m in messages) + "\n"
        result = run_cli("mcp-stdio", "--url", self.live.base, input_text=input_text, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual([line["id"] for line in lines], [1, 2, 3])
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "skilldock")
        self.assertEqual(len(lines[1]["result"]["tools"]), 4)
        self.assertIn("合同风险审阅", lines[2]["result"]["content"][0]["text"])

    def test_mcp_stdio_bridge_reports_connection_errors_as_jsonrpc(self):
        result = run_cli(
            "mcp-stdio", "--url", "http://127.0.0.1:9",
            input_text='{"jsonrpc":"2.0","id":7,"method":"ping"}\n',
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout.splitlines()[0])
        self.assertEqual(payload["id"], 7)
        self.assertEqual(payload["error"]["code"], -32000)
        self.assertIn("Cannot reach SkillDock", payload["error"]["message"])


class CliUnitTests(unittest.TestCase):
    def test_agent_directories_and_resolution(self):
        for agent, parts in AGENT_DIRS.items():
            with self.subTest(agent=agent):
                resolved = resolve_install_dir(agent, None, False)
                self.assertEqual(resolved.name, "skills")
                self.assertEqual(resolved.parent.name, parts[0])
        explicit = resolve_install_dir("claude", "relative-dir", True)
        self.assertEqual(explicit, (Path.cwd() / "relative-dir").resolve())
        self.assertEqual(resolve_install_dir("claude", None, True).name, "skills")

    def test_bridge_endpoint_normalization(self):
        self.assertEqual(_bridge_endpoint("http://x:1"), "http://x:1/mcp")
        self.assertEqual(_bridge_endpoint("http://x:1/"), "http://x:1/mcp")
        self.assertEqual(_bridge_endpoint("http://x:1/mcp"), "http://x:1/mcp")
        self.assertEqual(_bridge_endpoint("http://x:1/mcp/"), "http://x:1/mcp")

    def test_safe_extract_rejects_zip_slip_and_symlinks(self):
        def make_zip(entries):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                for name, data in entries:
                    zf.writestr(name, data)
            return buf.getvalue()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good = make_zip([("demo/SKILL.md", "---\nname: demo\ndescription: x\n---\n\nHi\n")])
            tempdir = _safe_extract(good, "demo", root)
            self.assertTrue((tempdir / "demo" / "SKILL.md").is_file())
            import shutil
            shutil.rmtree(tempdir)

            bad_zips = [
                make_zip([("../evil.txt", "x")]),
                make_zip([("demo/../../evil.txt", "x")]),
                make_zip([("other/SKILL.md", "x")]),
                make_zip([("/abs/SKILL.md", "x")]),
                make_zip([("demo\\evil.txt", "x")]),
                make_zip([("demo/C:/evil.txt", "x")]),
                make_zip([("demo/readme.txt", "x")]),
            ]
            for index, bad in enumerate(bad_zips):
                with self.subTest(case=index):
                    with self.assertRaises(Exception):
                        _safe_extract(bad, "demo", root)
            self.assertEqual(list(root.glob(".skilldock-*")), [])
            self.assertFalse((Path(tmp).parent / "evil.txt").exists())


if __name__ == "__main__":
    unittest.main()
