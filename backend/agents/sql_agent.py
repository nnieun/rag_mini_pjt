"""Natural-language usage analytics: question -> validated SELECT -> rows.

Safety is layered, so a wrong or hostile generated query cannot do damage:

1. The prompt shows the model only the four observability tables.
2. `validate_sql()` parses the query with sqlglot and accepts one read-only SELECT
   over those tables, with no system functions, and a LIMIT of at most 500.
3. `PostgresAnalyticsExecutor` runs it as the `analytics_ro` role
   (docker/postgres-init/007_analytics_ro.sql) inside a READ ONLY transaction
   with a 5 second statement timeout.

When validation or execution fails, the error is fed back to the model and the
query is regenerated, at most twice.
"""

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Literal, Protocol
from uuid import UUID

import sqlglot
from pydantic import BaseModel, Field
from sqlglot import exp

from common.telemetry import tool_call_scope
from rag.retry import is_rate_limit_error


logger = logging.getLogger(__name__)

MAX_LIMIT = 500
MAX_REGENERATIONS = 2
STATEMENT_TIMEOUT_MS = 5000

# 에이전트가 볼 수 있는 테이블과 컬럼 설명. 프롬프트와 검증이 같은 목록을 쓴다.
ALLOWED_TABLES: dict[str, dict[str, str]] = {
    "request_runs": {
        "id": "uuid PK",
        "request_id": "uuid, 요청 ID",
        "pipeline_version": "varchar, 파이프라인 버전 ('seed-observability'는 시드 데이터)",
        "endpoint": "varchar, '/ask', '/ask/stream', 'mcp:SearchLaw', 'compliance:run' 등",
        "status": "varchar, 'ok' | 'error' | 'invalid_request' 등",
        "cache_hit": "boolean, 답변 캐시 적중 여부",
        "elapsed_ms": "double, 요청 전체 소요 시간(ms)",
        "error_code": "varchar, 실패 원인 예외 이름",
        "created_at": "timestamptz",
    },
    "model_calls": {
        "id": "uuid PK",
        "request_run_id": "uuid FK -> request_runs.id",
        "purpose": "varchar, 호출한 그래프 노드 ('generate', 'validate', 'rewrite_query' 등)",
        "model_name": "varchar",
        "input_tokens": "int",
        "output_tokens": "int",
        "total_tokens": "int",
        "elapsed_ms": "double",
        "retry_number": "int",
        "error_code": "varchar",
        "created_at": "timestamptz",
    },
    "tool_calls": {
        "id": "uuid PK",
        "request_run_id": "uuid FK -> request_runs.id",
        "tool_name": "varchar, 'SearchLaw' | 'GetArticle' | 'GetRelatedArticles' | 'CreatePdf' 등",
        "channel": "varchar, 'api' | 'mcp' | 'mcp_client' | 'notify'",
        "arguments_hash": "char(64), 인자 SHA-256",
        "status": "varchar, 'ok' | 'error'",
        "elapsed_ms": "double",
        "error_code": "varchar",
        "created_at": "timestamptz",
    },
    "compliance_runs": {
        "id": "uuid PK",
        "thread_id": "varchar",
        "status": "varchar, 'queued' | 'running' | 'awaiting_approval' | 'completed' | 'rejected' | 'failed'",
        "source_type": "varchar, 'text' | 'pdf' | 'docx'",
        "high_impact": "varchar, 고영향 AI 해당 여부 'yes' | 'no' | 'unclear'",
        "confidence": "double, 0~1",
        "report_url": "text",
        "error_code": "varchar",
        "created_at": "timestamptz",
        "updated_at": "timestamptz",
    },
}

# 이름이 이렇게 시작하는 함수는 서버 상태를 읽거나 바꿀 수 있어 막는다.
BLOCKED_FUNCTION_PREFIXES = ("pg_", "lo_", "dblink", "txid_", "brin_", "gin_")
BLOCKED_FUNCTIONS = {
    "set_config",
    "current_setting",
    "query_to_xml",
    "query_to_xml_and_xmlschema",
    "table_to_xml",
    "cursor_to_xml",
    "database_to_xml",
    "schema_to_xml",
    "nextval",
    "setval",
    "currval",
    "lastval",
    "version",
    "inet_server_addr",
    "inet_client_addr",
    "current_user",
    "session_user",
    "current_database",
    "has_table_privilege",
    "to_regclass",
}

# current_* 중 시각 함수만 허용한다(current_user, current_setting, version() 등은 거부).
ALLOWED_CURRENT_FUNCTIONS = {"current_date", "current_time", "current_timestamp"}

BLOCKED_EXPRESSIONS = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.Command,
    exp.Copy,
    exp.Into,
    exp.Lock,
    exp.Set,
    exp.Use,
    exp.Grant,
    exp.TruncateTable,
)

ChartHint = Literal["table", "number", "bar", "line", "pie"]


class SqlValidationError(ValueError):
    """The generated SQL is not a safe read-only query over the allowed tables."""


class SqlPlan(BaseModel):
    sql: str = Field(description="PostgreSQL SELECT 문 하나. 세미콜론 없이")
    explanation: str = Field(description="쿼리가 무엇을 세는지 한두 문장으로 설명")
    chart_hint: ChartHint = Field(
        default="table",
        description="결과를 보여줄 형태. 값 하나면 number, 날짜별 추이는 line, 항목 비교는 bar, 비율은 pie",
    )


@dataclass
class SqlAnswer:
    question: str
    sql: str = ""
    explanation: str = ""
    chart_hint: str = "table"
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    attempts: int = 0
    errors: list[str] = field(default_factory=list)
    ok: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "sql": self.sql,
            "explanation": self.explanation,
            "chart_hint": self.chart_hint,
            "columns": self.columns,
            "rows": self.rows,
            "attempts": self.attempts,
            "errors": self.errors,
            "ok": self.ok,
        }


def schema_prompt() -> str:
    lines = []
    for table, columns in ALLOWED_TABLES.items():
        lines.append(f"TABLE {table}")
        lines.extend(f"  - {name}: {description}" for name, description in columns.items())
    return "\n".join(lines)


SYSTEM_PROMPT = """너는 AI 기본법 RAG 서비스의 사용량 데이터를 조회하는 PostgreSQL 분석가다.
아래 테이블만 쓸 수 있다. 다른 테이블, 시스템 카탈로그, 함수 호출로 서버 정보를 읽지 마라.

{schema}

규칙:
- SELECT 문 하나만 쓴다(WITH 사용 가능). INSERT/UPDATE/DELETE/DDL 금지.
- 결과는 최대 {limit}행. 목록 질문에는 ORDER BY와 LIMIT을 붙인다.
- 기간 조건은 created_at과 now()로 쓴다. 예: created_at >= now() - interval '7 days'
- 날짜별 집계는 date_trunc('day', created_at)::date AS day 를 쓴다.
- 비율은 0~1 소수 대신 백분율(round(100.0 * ..., 1))로 낸다.
- 컬럼에는 알아보기 쉬운 별칭을 붙인다.
"""


def _function_name(node: exp.Func) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name).lower()
    return node.sql_name().lower()


def validate_sql(sql: str, *, max_limit: int = MAX_LIMIT) -> str:
    """Return the query re-rendered with a LIMIT, or raise SqlValidationError."""
    text = (sql or "").strip().rstrip(";").strip()
    if not text:
        raise SqlValidationError("빈 쿼리")
    try:
        statements = sqlglot.parse(text, read="postgres")
    except sqlglot.errors.ParseError as error:
        raise SqlValidationError(f"SQL 구문 오류: {str(error).splitlines()[0]}") from error
    statements = [statement for statement in statements if statement is not None]
    if len(statements) != 1:
        raise SqlValidationError("SELECT 문은 하나만 허용")
    tree = statements[0]
    if not isinstance(tree, exp.Query):
        raise SqlValidationError(f"SELECT만 허용 ({tree.key.upper()} 거부)")

    for node in tree.walk():
        if isinstance(node, BLOCKED_EXPRESSIONS):
            raise SqlValidationError(f"허용되지 않는 구문: {node.key.upper()}")

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        schema = (table.db or "").lower()
        if not name:
            raise SqlValidationError("테이블이 아닌 FROM 대상은 허용하지 않음")
        if schema and schema != "public":
            raise SqlValidationError(f"허용되지 않는 스키마: {schema}")
        if name in cte_names and not schema:
            continue
        if name not in ALLOWED_TABLES:
            raise SqlValidationError(f"허용되지 않는 테이블: {name}")

    for function in tree.find_all(exp.Func):
        name = _function_name(function)
        session_info = name.startswith("current_") and name not in ALLOWED_CURRENT_FUNCTIONS
        if session_info or name in BLOCKED_FUNCTIONS or name.startswith(BLOCKED_FUNCTION_PREFIXES):
            raise SqlValidationError(f"허용되지 않는 함수: {name}")

    limit = tree.args.get("limit")
    if limit is None:
        tree = tree.limit(max_limit, copy=False)
    else:
        value = limit.expression
        if not isinstance(value, exp.Literal) or not value.is_int:
            raise SqlValidationError("LIMIT은 정수 상수만 허용")
        if int(value.this) > max_limit:
            tree = tree.limit(max_limit, copy=False)
    return tree.sql(dialect="postgres")


def to_json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return value.total_seconds()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (bytes, memoryview)):
        return None
    return value


class SqlExecutor(Protocol):
    async def execute(self, sql: str) -> tuple[list[str], list[list[Any]]]: ...


class PostgresAnalyticsExecutor:
    """Runs validated queries on a pool connected as `analytics_ro`."""

    def __init__(self, pool, *, max_rows: int = MAX_LIMIT, timeout_ms: int = STATEMENT_TIMEOUT_MS):
        self.pool = pool
        self.max_rows = max_rows
        self.timeout_ms = timeout_ms

    async def open(self) -> None:
        await self.pool.open(wait=True, timeout=5.0)

    async def close(self) -> None:
        await self.pool.close()

    async def execute(self, sql: str) -> tuple[list[str], list[list[Any]]]:
        async with self.pool.connection() as connection:
            async with connection.transaction():
                # 역할 설정과 별개로 이 트랜잭션도 읽기 전용, 시간 제한을 건다.
                await connection.execute("SET TRANSACTION READ ONLY")
                await connection.execute(f"SET LOCAL statement_timeout = {int(self.timeout_ms)}")
                cursor = await connection.execute(sql)
                columns = [column.name for column in cursor.description or []]
                rows = await cursor.fetchmany(self.max_rows)
        return columns, [[to_json_value(value) for value in row] for row in rows]


def create_analytics_pool(connection_string: str):
    from psycopg_pool import AsyncConnectionPool

    return AsyncConnectionPool(
        conninfo=connection_string,
        min_size=1,
        max_size=3,
        open=False,
        kwargs={"autocommit": False},
    )


class SqlAgent:
    def __init__(self, llm, executor: SqlExecutor, *, max_regenerations: int = MAX_REGENERATIONS):
        self.llm = llm
        self.executor = executor
        self.max_regenerations = max_regenerations

    def _messages(self, question: str, errors: list[tuple[str, str]]) -> list[tuple[str, str]]:
        messages = [
            ("system", SYSTEM_PROMPT.format(schema=schema_prompt(), limit=MAX_LIMIT)),
            ("human", question),
        ]
        if errors:
            feedback = "\n".join(f"- SQL: {sql}\n  오류: {error}" for sql, error in errors)
            messages.append(
                ("human", f"이전 쿼리가 실패했다. 원인을 고쳐 다시 작성하라.\n{feedback}")
            )
        return messages

    async def plan(self, question: str, errors: list[tuple[str, str]]) -> SqlPlan:
        structured = self.llm.with_structured_output(SqlPlan)
        result = await structured.ainvoke(self._messages(question, errors))
        return result if isinstance(result, SqlPlan) else SqlPlan.model_validate(result)

    async def ask(self, question: str, *, channel: str = "api") -> SqlAnswer:
        answer = SqlAnswer(question=question)
        failures: list[tuple[str, str]] = []
        for attempt in range(1, self.max_regenerations + 2):
            answer.attempts = attempt
            try:
                plan = await self.plan(question, failures)
            except Exception as error:  # 모델 출력이 스키마에 안 맞는 경우
                if is_rate_limit_error(error):
                    raise  # 재생성해도 소용없다. API가 429로 돌려준다.
                logger.warning("SQL plan failed: %s", error)
                answer.errors.append(f"계획 생성 실패: {type(error).__name__}")
                failures.append(("", f"구조화 출력 실패: {type(error).__name__}"))
                continue
            answer.sql, answer.explanation, answer.chart_hint = plan.sql, plan.explanation, plan.chart_hint
            try:
                safe_sql = validate_sql(plan.sql)
            except SqlValidationError as error:
                answer.errors.append(f"검증 실패: {error}")
                failures.append((plan.sql, str(error)))
                continue
            answer.sql = safe_sql
            try:
                async with tool_call_scope("AnalyticsSQL", channel=channel, arguments={"sql": safe_sql}):
                    answer.columns, answer.rows = await self.executor.execute(safe_sql)
            except Exception as error:
                message = str(error).splitlines()[0] if str(error) else type(error).__name__
                answer.errors.append(f"실행 실패: {message}")
                failures.append((safe_sql, message))
                continue
            answer.ok = True
            return answer
        return answer
