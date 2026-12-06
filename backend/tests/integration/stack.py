"""Shared pieces for the integration suite: fixed vectors, a scripted LLM, the indexed law.

Real services: Qdrant (INTEGRATION_QDRANT_URL, or ":memory:" for qdrant-client's
local mode) and PostgreSQL (DATABASE_URL with docker/postgres-init applied,
ANALYTICS_DATABASE_URL for analytics_ro). The embedding model and the chat model
are replaced by deterministic fakes, so the suite needs no API key and gives the
same result on every run.
"""

import hashlib
import math
import os
import re
from types import SimpleNamespace

from agents.sql_agent import SqlPlan

COLLECTION = "integration_ai_basic_act"
DIMENSIONS = 128
QDRANT_URL = os.getenv("INTEGRATION_QDRANT_URL", "")
ENABLED = os.getenv("INTEGRATION") == "1" and bool(QDRANT_URL)
SKIP_REASON = "INTEGRATION=1과 INTEGRATION_QDRANT_URL이 있을 때만 실행 (.github/workflows/integration.yml)"


def fixed_vector(text: str) -> list[float]:
    """Hashed character-bigram vector: the same text always maps to the same vector."""
    vector = [0.0] * DIMENSIONS
    compact = re.sub(r"\s+", "", text)
    for index in range(len(compact) - 1):
        digest = hashlib.md5(compact[index : index + 2].encode("utf-8")).digest()
        vector[digest[0] % DIMENSIONS] += 1.0 if digest[1] % 2 else -1.0
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


class FixedEmbedding:
    async def aembed_documents(self, texts):
        return [fixed_vector(text) for text in texts]

    async def aembed_query(self, text):
        return fixed_vector(text)

    def embed_documents(self, texts):
        return [fixed_vector(text) for text in texts]

    def embed_query(self, text):
        return fixed_vector(text)


class RateLimitError(Exception):
    pass


class ScriptedLLM:
    """Answers with the first source; can fail with 429 a set number of times."""

    def __init__(self, fail_with_429: int = 0):
        self.fail_with_429 = fail_with_429
        self.calls = 0

    async def ainvoke(self, messages):
        self.calls += 1
        if self.fail_with_429 > 0:
            self.fail_with_429 -= 1
            raise RateLimitError("Error code: 429 - rate limit exceeded")
        return SimpleNamespace(
            content="질문과 관련된 조문은 다음과 같습니다. [S1]",
            usage_metadata={"input_tokens": 100, "output_tokens": 12, "total_tokens": 112},
        )

    def with_structured_output(self, schema):
        if schema is not SqlPlan:
            raise NotImplementedError(schema)

        class Planner:
            async def ainvoke(self, messages):
                return SqlPlan(
                    sql="SELECT channel, count(*) AS calls FROM tool_calls GROUP BY channel ORDER BY channel",
                    explanation="채널별 도구 호출 수",
                    chart_hint="bar",
                )

        return Planner()


def qdrant_client(url: str = QDRANT_URL):
    from qdrant_client import QdrantClient

    if url == ":memory:":
        return QdrantClient(location=":memory:")
    return QdrantClient(url=url, timeout=10)


_SHARED = {}


def shared_client():
    """One client for the whole run (needed for ':memory:', harmless for a server)."""
    if "client" not in _SHARED:
        _SHARED["client"] = qdrant_client()
    return _SHARED["client"]


async def index_law(client) -> int:
    from rag.chunker import AdaptiveLawChunker
    from rag.loader import LawXMLLoader
    from rag.references import attach_references
    from rag.vectorstore import QdrantLawStore

    loader = LawXMLLoader("data/ai_basic_law/ai_basic_law.xml")
    root = loader.load()
    chunks = attach_references(AdaptiveLawChunker().chunk(root, loader.metadata(root)))
    store = QdrantLawStore(client, COLLECTION, FixedEmbedding(), retry_wait_seconds=0)
    return await store.index(chunks, recreate=True)


def make_pipeline(client, llm=None):
    from rag.pipeline import RAGPipeline
    from rag.retriever import HybridRetriever

    retriever = HybridRetriever(
        qdrant_client=client,
        embedding_client=FixedEmbedding(),
        collection_name=COLLECTION,
        max_retries=2,
        retry_wait_seconds=0,
    )
    pipeline = RAGPipeline(
        retriever=retriever,
        llm=llm or ScriptedLLM(),
        max_retries=2,
        retry_wait_seconds=0,
    )
    pipeline.close = lambda: None
    return pipeline
