import unittest

from tests.support import ROOT  # noqa: F401  (puts repo on sys.path)
from skilldock.catalog import Catalog
from skilldock.markdown import render_markdown
from tests.support import SKILLS_DIR


class MarkdownTests(unittest.TestCase):
    def test_basic_blocks(self):
        html = render_markdown(
            "# Title\n\nIntro with **bold** and `code`.\n\n- one\n- two\n\n1. first\n2. second\n\n> quote\n\n---\n"
        )
        self.assertIn("<h1>Title</h1>", html)
        self.assertIn("<strong>bold</strong>", html)
        self.assertIn("<code>code</code>", html)
        self.assertIn("<ul><li>one</li><li>two</li></ul>", html)
        self.assertIn("<ol><li>first</li><li>second</li></ol>", html)
        self.assertIn("<blockquote><p>quote</p></blockquote>", html)
        self.assertIn("<hr>", html)

    def test_ordered_numbering_continues_after_a_nested_bullet_block(self):
        html = render_markdown("1. first\n2. second\n   - nested a\n   - nested b\n3. third\n4. fourth\n")
        self.assertIn('<ol start="3"><li>third</li><li>fourth</li></ol>', html)
        self.assertIn("<ul><li>nested a</li><li>nested b</li></ul>", html)

    def test_table_and_alignment(self):
        html = render_markdown(
            "| 名称 | 数量 |\n|---|---:|\n| 苹果 | 3 |\n| **梨** | 5 |\n"
        )
        self.assertIn("<table>", html)
        self.assertIn('style="text-align:right"', html)
        self.assertIn("<strong>梨</strong>", html)
        self.assertEqual(html.count("<tr>"), 3)

    def test_fenced_code_is_escaped(self):
        html = render_markdown("```html\n<script>alert('x')</script>\n```")
        self.assertIn('<pre><code class="language-html">', html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)

    def test_raw_html_is_always_escaped(self):
        html = render_markdown('<img src=x onerror="alert(1)"> <script>alert(2)</script>')
        self.assertNotIn("<img", html)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;img", html)

    def test_javascript_links_are_not_clickable(self):
        html = render_markdown("[click](javascript:alert(1)) [more](data:text/html,<script>)")
        self.assertNotIn("href=", html)
        self.assertIn("javascript:alert(1)", html)

    def test_safe_links_escape_once(self):
        html = render_markdown("[docs](https://example.com/a?x=1&y=2)")
        self.assertIn('href="https://example.com/a?x=1&amp;y=2"', html)
        self.assertNotIn("&amp;amp;", html)
        self.assertIn('rel="noopener noreferrer"', html)

    def test_emphasis_and_strikethrough(self):
        html = render_markdown("这是 *斜体* 和 ~~删除~~，不是乘法 a * b * c。")
        self.assertIn("<em>斜体</em>", html)
        self.assertIn("<del>删除</del>", html)
        self.assertNotIn("<em> b </em>", html)

    def test_tilde_fence_with_nested_backticks(self):
        html = render_markdown(
            "~~~~markdown\n```text\nhello\n```\n\n**not bold**\n~~~~\n\n## After\n"
        )
        self.assertIn("<pre><code", html)
        self.assertIn("```text", html)
        self.assertNotIn("<strong>not bold</strong>", html)
        self.assertIn("<h2>After</h2>", html)

    def test_all_bundled_skills_render_cleanly(self):
        catalog = Catalog([SKILLS_DIR])
        for skill in catalog.all():
            with self.subTest(skill=skill.name):
                html = skill.detail()["html"]
                self.assertTrue(html.startswith("<h1>") or html.startswith("<p>"))
                self.assertGreater(len(html), 1500)
                self.assertEqual(html.count("<pre>"), html.count("</pre>"))
        promo = catalog.get("prompt-polish").detail()["html"]
        self.assertIn("可直接使用的提示词", promo)
        self.assertIn("各部分写法提示", promo)
        self.assertGreaterEqual(promo.count("<h2>"), 6)


if __name__ == "__main__":
    unittest.main()
