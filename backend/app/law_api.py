"""GET /law/references/graph: in-law article cross-references for visualisation.

Built from the indexed chunks (rag/references.py), the same data the
GetRelatedArticles tool uses.
"""

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from rag.references import graph_for_retriever

router = APIRouter(prefix="/law", tags=["law"])


class ArticleNode(BaseModel):
    id: str
    title: str
    chapter: str
    cites: int
    cited_by: int
    text: str
    known: bool


class ReferenceEdge(BaseModel):
    source: str
    target: str
    paragraphs: list[str]


class ReferenceGraphResponse(BaseModel):
    law_name: str
    nodes: list[ArticleNode]
    edges: list[ReferenceEdge]


@router.get("/references/graph", response_model=ReferenceGraphResponse)
async def reference_graph(
    request: Request,
    include_isolated: bool = Query(False, description="참조 관계가 없는 조문도 포함"),
) -> ReferenceGraphResponse:
    pipeline = getattr(request.app.state, "pipeline", None)
    retriever = getattr(pipeline, "retriever", None)
    if retriever is None or not getattr(retriever, "chunks_by_key", None):
        raise HTTPException(status_code=503, detail="법령 인덱스를 불러오지 못했습니다.")
    graph = graph_for_retriever(retriever)
    data = graph.as_graph(include_isolated=include_isolated)
    first = next(iter(retriever.chunks_by_key.values()), {})
    return ReferenceGraphResponse(law_name=str(first.get("law_name") or ""), **data)
