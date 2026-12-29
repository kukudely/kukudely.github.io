"""Browser checks for interactive AI knowledge map and topic pages."""
import functools
import http.server
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class KnowledgeMapUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="blog-knowledge-map-")
        root = Path(cls.temp.name)
        shutil.copytree(ROOT / "themes", root / "themes")
        (root / "hugo.toml").write_text('baseURL = "/"\ntheme = "kukudely"\n', encoding="utf-8")
        posts = root / "content/posts"
        posts.mkdir(parents=True)
        (posts / "api.md").write_text('+++\ntitle = "API 适配"\ndescription = "协议与参数适配"\ndate = "2026-12-29"\n+++\nBody\n', encoding="utf-8")
        (posts / "agent.md").write_text('+++\ntitle = "Agent 上下文"\ndescription = "长任务压缩"\ndate = "2026-10-27"\n+++\nBody\n', encoding="utf-8")
        (root / "data").mkdir()
        (root / "data/knowledge_map.json").write_text(json.dumps({
            "version": 1,
            "generated_at": "2026-12-29",
            "summary": "测试知识星图",
            "nodes": [
                {"id": "llm-api", "title": "大模型 API", "summary": "模型接口实践", "posts": ["api"]},
                {"id": "agent-ctx", "title": "Agent 上下文", "summary": "长任务上下文治理", "posts": ["agent"]},
            ],
            "edges": [
                {
                    "from": "llm-api",
                    "to": "agent-ctx",
                    "reason": "Agent 请求依赖底层模型协议",
                    "evidence_posts": ["api", "agent"],
                }
            ],
        }, ensure_ascii=False), encoding="utf-8")
        subprocess.run([os.environ.get("HUGO_BIN", "hugo"), "--source", str(root)], check=True, capture_output=True)
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(
            http.server.SimpleHTTPRequestHandler, directory=str(root / "public")))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()
        cls.temp.cleanup()

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1440, "height": 900})
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.goto(self.url + "/", wait_until="networkidle")

    def tearDown(self):
        self.page.close()
        self.assertEqual(self.errors, [])

    def test_click_node_previews_topic_and_navigates_to_topic_page(self):
        node = self.page.locator('.map-node[data-node-id="llm-api"]')
        node.click()
        self.assertEqual(node.get_attribute("aria-expanded"), "true")
        detail = self.page.locator("#map-detail-llm-api")
        detail.wait_for(state="visible")
        self.assertIn("模型接口实践", detail.inner_text())
        self.assertIn("Agent 请求依赖底层模型协议", detail.inner_text())
        self.assertEqual(self.page.locator('.map-lines path.is-active').count(), 1)

        detail.locator('[data-jump-node="agent-ctx"]').click()
        self.page.locator("#map-detail-agent-ctx").wait_for(state="visible")

        self.page.locator("#map-detail-agent-ctx .map-detail-link").click()
        self.assertTrue(self.page.url.endswith("/topics/agent-ctx/"))
        self.assertIn("Agent 上下文", self.page.locator("h1").inner_text())
        self.assertIn("Agent 请求依赖底层模型协议", self.page.locator("main").inner_text())

    def test_mobile_preview_and_topics_index_no_overflow(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.locator('.map-node[data-node-id="llm-api"]').click()
        self.page.locator("#map-detail-llm-api").wait_for(state="visible")
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        self.page.keyboard.press("Escape")
        self.assertEqual(self.page.locator("#map-detail-llm-api").is_visible(), False)

        self.page.goto(self.url + "/topics/", wait_until="networkidle")
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        self.assertIn("知识主题", self.page.locator("h1").inner_text())


if __name__ == "__main__":
    unittest.main()
