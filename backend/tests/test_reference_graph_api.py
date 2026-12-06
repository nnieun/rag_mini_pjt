import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import create_app
from rag.references import ReferenceGraph
from tests.test_article_references import law_chunks
from tests.test_compliance_api import ENV

CHUNKS = law_chunks()


class LawPipeline:
    def __init__(self):
        self.retriever = SimpleNamespace(chunks_by_key={c["chunk_key"]: dict(c) for c in CHUNKS})
        self.llm = None

    def close(self):
        pass


class AsGraphTest(unittest.TestCase):
    def setUp(self):
        self.graph = ReferenceGraph(CHUNKS).as_graph()

    def test_edges_match_related_articles(self):
        edges = {(edge["source"], edge["target"]) for edge in self.graph["edges"]}
        self.assertIn(("제43조", "제36조"), edges)
        self.assertIn(("제36조", "제34조"), edges)
        self.assertFalse(any(source == target for source, target in edges))

    def test_nodes_are_linked_articles_with_degrees_and_text(self):
        nodes = {node["id"]: node for node in self.graph["nodes"]}
        self.assertNotIn("제2조", nodes)  # 같은 법 안의 참조가 없는 조문은 기본 제외
        node = nodes["제36조"]
        self.assertEqual(node["title"], "국내대리인 지정")
        self.assertTrue(node["chapter"].startswith("제"))
        self.assertGreaterEqual(node["cited_by"], 1)
        self.assertTrue(node["text"].startswith("제36조"))
        endpoints = {e["source"] for e in self.graph["edges"]} | {e["target"] for e in self.graph["edges"]}
        self.assertEqual(endpoints, set(nodes))

    def test_include_isolated_adds_every_article(self):
        everything = ReferenceGraph(CHUNKS).as_graph(include_isolated=True)
        self.assertIn("제2조", {node["id"] for node in everything["nodes"]})
        self.assertGreater(len(everything["nodes"]), len(self.graph["nodes"]))

    def test_nodes_are_in_article_order(self):
        numbers = [int(node["id"][1:].split("조")[0]) for node in self.graph["nodes"]]
        self.assertEqual(numbers, sorted(numbers))


class ReferenceGraphApiTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ, {**ENV, "ANALYTICS_DATABASE_URL": ""})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_graph_endpoint(self):
        with TestClient(create_app(LawPipeline)) as client:
            body = client.get("/law/references/graph").json()
            everything = client.get("/law/references/graph", params={"include_isolated": "true"}).json()
        self.assertIn("인공지능", body["law_name"])
        self.assertTrue(body["edges"])
        self.assertGreater(len(everything["nodes"]), len(body["nodes"]))

    def test_unavailable_without_index(self):
        class Empty(LawPipeline):
            def __init__(self):
                self.retriever = SimpleNamespace(chunks_by_key={})
                self.llm = None

        with TestClient(create_app(Empty)) as client:
            self.assertEqual(client.get("/law/references/graph").status_code, 503)
