"""Build isolated Hugo fixtures: HUGO_BIN=/path/to/hugo python -m unittest discover -s tests."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import validate_knowledge_map


class HomeParser(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.stats = {}
        self.nodes = {}
        self.edges = set()
        self.coverage = {}
        self.mode = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "data-stat" in attrs:
            self.stats[attrs["data-stat"]] = int(attrs["data-count"])
        if "data-topic" in attrs:
            self.nodes[attrs["data-topic"]] = attrs["href"]
        if "data-from" in attrs:
            self.edges.add(frozenset((attrs["data-from"], attrs["data-to"])))
        if "data-map-posts" in attrs:
            self.mode = attrs.get("data-map-mode")
            self.coverage = {
                "posts": int(attrs["data-map-posts"]),
                "covered": int(attrs["data-map-covered"]),
            }


class HomeBuildTest(unittest.TestCase):
    def build_site(self, articles, config="", knowledge_map=None):
        temp = tempfile.TemporaryDirectory(prefix="hugo-home-")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        shutil.copytree(ROOT / "themes", root / "themes")
        (root / "hugo.toml").write_text(
            'baseURL = "https://example.org/"\ntheme = "kukudely"\n' + config, encoding="utf-8")
        if knowledge_map is not None:
            (root / "data").mkdir(parents=True, exist_ok=True)
            (root / "data/knowledge_map.json").write_text(
                json.dumps(knowledge_map, ensure_ascii=False, indent=2), encoding="utf-8")
        for name, metadata in articles.items():
            path = root / "content" / f"{name}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f'+++\ntitle = "{name}"\n{metadata}\n+++\nExample body.\n', encoding="utf-8")
        result = subprocess.run(
            [os.environ.get("HUGO_BIN", "hugo"), "--source", str(root)],
            capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return root, HomeParser((root / "public/index.html").read_text(encoding="utf-8"))

    def build_home(self, articles, config="", knowledge_map=None):
        _, home = self.build_site(articles, config=config, knowledge_map=knowledge_map)
        return home

    def test_counts_and_connections_only_use_published_posts(self):
        home = self.build_home({
            "posts/one": 'date = "2020-01-01"\ntags = ["Alpha", "Beta"]',
            "posts/two": 'date = "2020-01-02"\ntags = ["Beta", "Gamma"]',
            "posts/draft": 'draft = true\ntags = ["Secret"]',
            "posts/future": 'date = "2099-01-01"\ntags = ["Future"]',
            "about/index": 'tags = ["Profile"]',
        })
        self.assertEqual(home.stats, {"posts": 2, "topics": 3})
        self.assertEqual(set(home.nodes), {"Alpha", "Beta", "Gamma"})
        self.assertEqual(home.nodes["Alpha"], "/tags/alpha/")
        self.assertEqual(home.edges, {frozenset(("Alpha", "Beta")), frozenset(("Beta", "Gamma"))})

    def test_empty_site_has_zero_stats_and_no_graph_links(self):
        home = self.build_home({"about/index": 'tags = ["Profile"]'})
        self.assertEqual(home.stats, {"posts": 0, "topics": 0})
        self.assertEqual(home.nodes, {})
        self.assertEqual(home.edges, set())

    def test_graph_is_bounded_but_overview_counts_all_topics(self):
        home = self.build_home({
            "posts/many": 'date = "2020-01-01"\ntags = ["a", "b", "c", "d", "e", "f", "g", "h"]',
        })
        self.assertEqual(home.stats, {"posts": 1, "topics": 8})
        self.assertEqual(len(home.nodes), 6)

    def test_recent_topics_win_when_article_counts_tie(self):
        home = self.build_home({
            "posts/older": 'date = "2020-01-01"\ntags = ["a", "b", "c", "d", "e", "f"]',
            "posts/newer": 'date = "2020-01-02"\ntags = ["Fresh"]',
        })
        self.assertEqual(len(home.nodes), 6)
        self.assertIn("Fresh", home.nodes)

    def test_low_frequency_topics_keep_all_articles_represented(self):
        home = self.build_home({
            "posts/common-one": 'date = "2020-01-01"\ntags = ["a", "b", "c", "d", "e", "f"]',
            "posts/common-two": 'date = "2020-01-02"\ntags = ["a", "b", "c", "d", "e", "f"]',
            "posts/database": 'date = "2019-01-01"\ntags = ["MySQL"]',
            "posts/site": 'date = "2021-01-01"\ntags = ["Hugo"]',
        })
        self.assertIn("MySQL", home.nodes)
        self.assertIn("Hugo", home.nodes)
        self.assertEqual(home.nodes["MySQL"], "/tags/mysql/")
        self.assertEqual(home.coverage, {"posts": 4, "covered": 4})
        self.assertEqual(len(home.nodes), 6)
        self.assertFalse(any("MySQL" in edge or "Hugo" in edge for edge in home.edges))

    def test_independent_topics_expand_to_cover_every_article(self):
        home = self.build_home({
            f"posts/{topic}": f'date = "2020-01-01"\ntags = ["{topic}"]'
            for topic in ("a", "b", "c", "d", "e", "f", "g", "h")
        })
        self.assertEqual(set(home.nodes), {"A", "B", "C", "D", "E", "F", "G", "H"})
        self.assertEqual(home.coverage, {"posts": 8, "covered": 8})
        self.assertEqual(home.edges, set())

    def test_untagged_post_remains_reachable(self):
        home = self.build_home({
            "posts/untagged": 'date = "2020-01-01"',
            "posts/tagged": 'date = "2020-01-02"\ntags = ["Alpha"]',
        })
        self.assertIn("posts/untagged", home.nodes)
        self.assertEqual(home.nodes["posts/untagged"], "/posts/untagged/")
        self.assertEqual(home.coverage, {"posts": 2, "covered": 2})

    def test_excluded_topics_match_normalized_taxonomy_titles(self):
        home = self.build_home({
            "posts/welcome": 'date = "2020-01-01"\ntags = ["hello", "hugo"]',
        }, '[params.home]\ngraphExcludeTags = ["hello"]\n')
        self.assertEqual(set(home.nodes), {"Hugo"})
        self.assertEqual(home.stats, {"posts": 1, "topics": 2})
        self.assertEqual(home.coverage, {"posts": 1, "covered": 1})

    def test_ai_knowledge_map_builds_topic_pages_and_filters_unpublished(self):
        root, home = self.build_site(
            {
                "posts/api": 'date = "2026-01-01"',
                "posts/agent": 'date = "2026-01-02"',
                "posts/db": 'date = "2026-01-03"',
                "posts/draft": 'draft = true\ndate = "2026-01-04"',
                "posts/future": 'date = "2099-01-01"',
            },
            knowledge_map={
                "version": 1,
                "generated_at": "2026-12-29",
                "summary": "AI 主题测试",
                "nodes": [
                    {"id": "llm-api", "title": "大模型 API", "summary": "接口适配", "posts": ["api", "draft"]},
                    {"id": "agent-ctx", "title": "Agent 上下文", "summary": "长任务上下文", "posts": ["agent"]},
                    {"id": "db-lock", "title": "数据库并发", "summary": "索引锁", "posts": ["db"]},
                    {"id": "ghost", "title": "未发布主题", "summary": "应被过滤", "posts": ["draft", "future"]},
                ],
                "edges": [
                    {
                        "from": "llm-api",
                        "to": "agent-ctx",
                        "reason": "共享工具调用链路",
                        "evidence_posts": ["api", "agent"],
                    },
                    {
                        "from": "llm-api",
                        "to": "db-lock",
                        "reason": "无有效依据的边应被忽略",
                        "evidence_posts": ["draft"],
                    },
                ],
            },
        )
        self.assertEqual(home.mode, "ai")
        self.assertEqual(home.stats, {"posts": 3, "topics": 3})
        self.assertEqual(home.coverage, {"posts": 3, "covered": 3})
        self.assertEqual(
            home.nodes,
            {
                "大模型 API": "/topics/llm-api/",
                "Agent 上下文": "/topics/agent-ctx/",
                "数据库并发": "/topics/db-lock/",
            },
        )
        self.assertEqual(home.edges, {frozenset(("大模型 API", "Agent 上下文"))})
        self.assertTrue((root / "public/topics/index.html").exists())
        topic_html = (root / "public/topics/llm-api/index.html").read_text(encoding="utf-8")
        self.assertIn("大模型 API", topic_html)
        self.assertIn("共享工具调用链路", topic_html)
        self.assertNotIn("posts/draft", topic_html)

    def test_ai_knowledge_map_keeps_uncovered_posts_reachable(self):
        home = self.build_home(
            {
                "posts/covered": 'date = "2026-01-01"',
                "posts/new-post": 'date = "2026-01-02"',
            },
            knowledge_map={
                "version": 1,
                "generated_at": "2026-12-29",
                "nodes": [
                    {"id": "core", "title": "核心主题", "summary": "已有主题", "posts": ["covered"]},
                ],
                "edges": [],
            },
        )
        self.assertEqual(home.mode, "ai")
        self.assertEqual(home.stats, {"posts": 2, "topics": 1})
        self.assertEqual(home.coverage, {"posts": 2, "covered": 2})
        self.assertEqual(home.nodes["核心主题"], "/topics/core/")
        self.assertEqual(home.nodes["posts/new-post"], "/posts/new-post/")

    def test_repo_knowledge_map_matches_published_posts(self):
        self.assertEqual(validate_knowledge_map.validate(), [])


if __name__ == "__main__":
    unittest.main()
