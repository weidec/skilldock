import re
import tomllib
import unittest
from pathlib import Path

from skilldock import __version__
from skilldock.catalog import Catalog
from tests.support import ROOT, SKILLS_DIR


class DeploymentAssetTests(unittest.TestCase):
    def test_dockerfile_is_unprivileged_and_self_contained(self):
        text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^FROM python:3\.12-slim\s*$")
        self.assertRegex(text, r"(?m)^USER 10001:10001\s*$")
        self.assertRegex(text, r"(?m)^EXPOSE 8787\s*$")
        self.assertIn("HEALTHCHECK", text)
        self.assertIn('CMD ["python", "-m", "skilldock", "healthcheck"]', text)
        self.assertIn('ENTRYPOINT ["python", "-m", "skilldock"]', text)
        self.assertIn('CMD ["serve"]', text)
        self.assertIn("COPY --chown=10001:10001 skilldock ./skilldock", text)
        self.assertIn("SKILLDOCK_HOST=0.0.0.0", text)
        self.assertIn("SKILLDOCK_PORT=8787", text)
        self.assertIn("SKILLDOCK_EXTRA_SKILLS_DIR=/data/skills", text)
        self.assertNotIn("pip install", text)
        self.assertNotIn(":latest", text)
        self.assertNotRegex(text, r"(?m)^USER\s+(root|0)\s*$")

    def test_compose_defaults_are_locked_down(self):
        text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn('"127.0.0.1:${SKILLDOCK_HOST_PORT:-8787}:8787"', text)
        self.assertIn("read_only: true", text)
        self.assertIn("cap_drop:", text)
        self.assertIn("- ALL", text)
        self.assertIn("no-new-privileges:true", text)
        self.assertIn("./extra-skills:/data/skills:ro", text)
        self.assertIn("image: skilldock:1.0.0", text)
        self.assertIn("restart: unless-stopped", text)
        self.assertIn("tmpfs:", text)
        self.assertIn("test: [\"CMD\", \"python\", \"-m\", \"skilldock\", \"healthcheck\"]", text)
        self.assertNotIn("privileged: true", text)
        self.assertNotIn("network_mode: host", text)
        self.assertNotIn(":latest", text)

    def test_dockerignore_and_extra_skills(self):
        dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
        for entry in ["tests", "docs", "scripts", "**/__pycache__", "*.zip", ".env"]:
            self.assertIn(entry, dockerignore.splitlines())
        extra_readme = (ROOT / "extra-skills" / "README.md").read_text(encoding="utf-8")
        self.assertIn("SKILL.md", extra_readme)
        self.assertIn("docker compose restart skilldock", extra_readme)

    def test_pyproject_metadata(self):
        data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        project = data["project"]
        self.assertEqual(project["name"], "skilldock")
        self.assertEqual(project["version"], __version__)
        self.assertEqual(project["requires-python"], ">=3.10")
        self.assertEqual(project["dependencies"], [])
        self.assertEqual(project["scripts"]["skilldock"], "skilldock.cli:main")
        self.assertEqual(project["license"]["text"], "MIT")
        package_data = data["tool"]["setuptools"]["package-data"]["skilldock"]
        self.assertIn("web/*", package_data)
        self.assertIn("skills/*/SKILL.md", package_data)
        self.assertIn("skills/*/references/*", package_data)

    def test_web_assets_have_no_external_dependencies(self):
        index = (ROOT / "skilldock" / "web" / "index.html").read_text(encoding="utf-8")
        self.assertNotRegex(index, r'(?:src|href)="https?://')
        self.assertNotIn("@import", index)
        app_js = (ROOT / "skilldock" / "web" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("fetch(\"http", app_js)
        self.assertNotIn("import ", app_js.splitlines()[0])
        self.assertIn("/api/skills", app_js)
        self.assertIn("/api/skills/${encodeURIComponent(name)}", app_js)
        styles = (ROOT / "skilldock" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertNotRegex(styles, r"url\(\s*['\"]?https?://")
        self.assertIn("prefers-reduced-motion", styles)
        svg = (ROOT / "skilldock" / "web" / "logo.svg").read_text(encoding="utf-8")
        self.assertNotIn("<script", svg.lower())
        self.assertTrue(svg.lstrip().startswith("<svg"))

    def test_versions_and_licenses_are_consistent(self):
        self.assertEqual(__version__, "1.0.0")
        catalog = Catalog([SKILLS_DIR])
        self.assertEqual(len(catalog), 12)
        for skill in catalog.all():
            self.assertEqual(skill.license, "MIT")
            self.assertEqual(skill.version, "1.0.0")
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("1.0.0", changelog)

    def test_no_credentials_or_large_files_committed(self):
        forbidden_suffixes = {".env", ".pem", ".p12", ".key"}
        scanned = 0
        for path in ROOT.rglob("*"):
            if not path.is_file():
                continue
            if any(part in {"__pycache__", ".git", "node_modules"} for part in path.parts):
                continue
            scanned += 1
            self.assertNotIn(path.name, forbidden_suffixes, str(path))
            self.assertLess(path.stat().st_size, 2 * 1024 * 1024, f"{path} is unexpectedly large")
            if path.suffix in {".py", ".md", ".toml", ".yml", ".js", ".css", ".html"}:
                text = path.read_text(encoding="utf-8")
                self.assertNotRegex(text, r"ghp_[A-Za-z0-9]{20,}")
                self.assertNotRegex(text, r"github_pat_[A-Za-z0-9_]{20,}")
                self.assertNotRegex(text, r"sk-[A-Za-z0-9]{32,}")
        self.assertGreater(scanned, 40)


if __name__ == "__main__":
    unittest.main()
