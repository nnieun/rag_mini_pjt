"""POST /analytics/ask: natural-language questions about service usage.

The question becomes one validated SELECT over request_runs, model_calls,
tool_calls and compliance_runs, run as the read-only analytics_ro role.
"""

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from common.rate_limit import BUSY_MESSAGE
from rag.retry import is_rate_limit_error
from pydantic import BaseModel, Field

router = APIRouter(prefix="/analytics", tags=["analytics"])


class AnalyticsQuestion(BaseModel):
    question: str = Field(min_length=2, max_length=500, description="사용량에 대한 질문")


class AnalyticsAnswer(BaseModel):
    question: str
    ok: bool
    sql: str
    explanation: str
    summary: str
    chart_hint: str
    columns: list[str]
    rows: list[list[Any]]
    attempts: int
    errors: list[str]


@router.post("/ask", response_model=AnalyticsAnswer)
async def ask_analytics(body: AnalyticsQuestion, request: Request) -> AnalyticsAnswer:
    service = getattr(request.app.state, "analytics_service", None)
    if service is None:
        raise HTTPException(
            status_code=503,
            detail="사용량 분석을 사용할 수 없습니다. ANALYTICS_DATABASE_URL과 LLM 설정을 확인하세요.",
        )
    try:
        result = await service.ask(body.question.strip(), channel="api")
    except Exception as error:
        if not is_rate_limit_error(error):
            raise
        limiter = getattr(request.app.state, "usage_limiter", None)
        retry_after = str(getattr(limiter, "busy_retry_after", 30))
        raise HTTPException(
            status_code=429, detail=BUSY_MESSAGE, headers={"Retry-After": retry_after}
        ) from error
    return AnalyticsAnswer(**result)
