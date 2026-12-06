"""Usage analytics service: SQL agent result plus a short natural-language summary.

Used by POST /analytics/ask and the MCP `query_usage` tool.
"""

import json
import logging
import os
from typing import Any

from agents.sql_agent import (
    PostgresAnalyticsExecutor,
    SqlAgent,
    SqlAnswer,
    create_analytics_pool,
)


logger = logging.getLogger(__name__)

SUMMARY_ROWS = 30

SUMMARY_PROMPT = """너는 서비스 운영 지표를 설명하는 분석가다.
질문, 실행한 SQL, 결과 표를 보고 한국어 2~3문장으로 답하라.
- 결과 표에 있는 숫자만 쓴다. 추측하거나 표에 없는 수치를 만들지 마라.
- 가장 중요한 값이나 추세를 먼저 말한다.
- 결과가 비어 있으면 데이터가 없다고만 말한다."""


def basic_summary(answer: SqlAnswer) -> str:
    """Summary without an LLM, used when the model is unavailable or fails."""
    if not answer.ok:
        return "질문을 안전한 조회 쿼리로 바꾸지 못했어요. 질문을 더 구체적으로 적어 주세요."
    if not answer.rows:
        return "조건에 맞는 데이터가 없어요."
    if len(answer.rows) == 1 and len(answer.columns) == 1:
        return f"{answer.columns[0]}: {answer.rows[0][0]}"
    first = ", ".join(f"{column}={value}" for column, value in zip(answer.columns, answer.rows[0]))
    return f"{len(answer.rows)}행을 찾았어요. 첫 행은 {first}입니다."


class AnalyticsService:
    def __init__(self, agent: SqlAgent, *, llm: Any = None, executor: Any = None):
        self.agent = agent
        self.llm = llm
        self.executor = executor

    @classmethod
    def from_url(cls, database_url: str, llm: Any) -> "AnalyticsService":
        executor = PostgresAnalyticsExecutor(create_analytics_pool(database_url))
        return cls(SqlAgent(llm, executor), llm=llm, executor=executor)

    async def open(self) -> None:
        if self.executor is not None and hasattr(self.executor, "open"):
            await self.executor.open()

    async def close(self) -> None:
        if self.executor is not None and hasattr(self.executor, "close"):
            await self.executor.close()

    async def summarize(self, answer: SqlAnswer) -> str:
        if not answer.ok or self.llm is None or not hasattr(self.llm, "ainvoke"):
            return basic_summary(answer)
        table = json.dumps(
            {"columns": answer.columns, "rows": answer.rows[:SUMMARY_ROWS], "row_count": len(answer.rows)},
            ensure_ascii=False,
            default=str,
        )
        try:
            message = await self.llm.ainvoke(
                [
                    ("system", SUMMARY_PROMPT),
                    ("human", f"질문: {answer.question}\nSQL: {answer.sql}\n결과: {table}"),
                ]
            )
        except Exception as error:
            logger.warning("analytics summary failed: %s", error)
            return basic_summary(answer)
        text = str(getattr(message, "content", message) or "").strip()
        return text or basic_summary(answer)

    async def ask(self, question: str, *, channel: str = "api") -> dict[str, Any]:
        answer = await self.agent.ask(question, channel=channel)
        result = answer.as_dict()
        result["summary"] = await self.summarize(answer)
        return result


async def open_analytics_service(llm: Any) -> AnalyticsService | None:
    """Analytics over ANALYTICS_DATABASE_URL (the analytics_ro account), or None."""
    database_url = os.getenv("ANALYTICS_DATABASE_URL", "").strip()
    if not database_url or llm is None:
        logger.info("ANALYTICS_DATABASE_URL이나 LLM이 없어 사용량 분석을 끕니다.")
        return None
    service = AnalyticsService.from_url(database_url, llm)
    try:
        await service.open()
    except Exception as error:
        logger.warning("사용량 분석 DB에 연결하지 못해 분석 기능 없이 시작합니다: %s", error)
        await service.close()
        return None
    return service
