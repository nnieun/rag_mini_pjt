# 아키텍처

AI 기본법 근거 기반 RAG를 중심으로, 같은 도구 계층을 여러 채널(웹, MCP, Discord, Claude Code 플러그인)과 에이전트(법령 QA, 컴플라이언스 점검, 사용량 분석)가 함께 쓴다. 설계 결정의 이유는 [ADR](adr/README.md)에 있다.

## 1. 전체 구성

```mermaid
flowchart TB
    subgraph channels["접근 채널"]
        web["React UI<br/>질문 · 준수 점검 · 사용량 분석 · 조문 관계"]
        mcpc["MCP 클라이언트<br/>Claude Code 플러그인 · Desktop"]
        discord["Discord 봇<br/>/law · /compliance · /review"]
    end

    subgraph api["FastAPI (backend/app)"]
        ask["/ask"]
        comp["/agents/compliance/runs<br/>SSE · 승인"]
        analytics["/analytics/ask"]
        law["/law/references/graph"]
        mcp["/mcp (Streamable HTTP)"]
    end

    subgraph agents["에이전트 (LangGraph)"]
        qa["법령 QA 그래프<br/>rag/graph.py"]
        ca["컴플라이언스 에이전트<br/>agents/compliance_graph.py"]
        sql["SQL 에이전트<br/>agents/sql_agent.py"]
    end

    subgraph tools["공용 도구 계층 rag/tools.py (config/tools.json 허용 목록)"]
        search["SearchLaw"]
        article["GetArticle"]
        related["GetRelatedArticles"]
        pdf["CreatePdf"]
        ext["외부 MCP 도구<br/>rag/mcp_client.py"]
    end

    subgraph data["데이터"]
        qdrant[("Qdrant<br/>Dense + payload")]
        bm25["BM25 (메모리)"]
        pg[("PostgreSQL<br/>캐시 · 체크포인트 · 관측 · 실행 기록 · 조문 참조")]
        ro[("analytics_ro<br/>읽기 전용 역할")]
    end

    web --> ask & comp & analytics & law
    mcpc --> mcp
    discord --> comp
    mcp --> qa & ca & sql
    ask --> qa
    comp --> ca
    analytics --> sql
    law --> related
    qa & ca --> search & article & related & pdf & ext
    search --> qdrant & bm25
    sql --> ro --> pg
    qa & ca -. "체크포인트" .-> pg
    api -. "request_runs · model_calls · tool_calls" .-> pg
    ca -. "Notifier" .-> discord
```

## 2. 구성 요소

| 영역 | 위치 | 역할 |
|---|---|---|
| 검색 | `rag/retriever.py`, `rag/pipeline.py` | Dense(Qdrant) + BM25 + RRF, 정의형 질문만 Qwen 리랭킹 |
| 법령 QA | `rag/graph.py` | 후속 질문 재작성 → 의도 분석·도구 선택 → 도구 실행 → 답변 생성 → 인용 검증 |
| 도구 | `rag/tools.py`, `config/tools.json` | `ToolSpec` 레지스트리. 모든 채널이 같은 함수를 쓰고 `tool_call_scope`로 기록 |
| MCP 서버 | `mcp_server/` | search_law, get_article, get_related_articles, ask_law, create_compliance_report, query_usage, 리소스·프롬프트 |
| MCP 클라이언트 | `rag/mcp_client.py`, `config/mcp_servers.json` | 외부 MCP 도구를 그래프에 추가. 서버별로 실패를 격리 |
| 컴플라이언스 | `agents/compliance_*.py`, `app/compliance_api.py` | ReAct 조사 → 판정 → 인용 검증 → 사람 승인(interrupt) → PDF·알림 |
| 사용량 분석 | `agents/sql_agent.py`, `agents/analytics.py` | 자연어 → 검증된 SELECT → `analytics_ro` 실행 → 요약 |
| 조문 참조 | `rag/references.py`, `app/law_api.py` | 같은 법 안 인용 관계 그래프 |
| 관측 | `common/telemetry.py`, `common/trace_store.py` | 요청마다 `RequestTrace`. 토큰·지연·도구 호출(인자는 해시만) 저장 |
| 알림 | `common/notifier.py`, `bots/` | Discord 웹후크·봇 |
| 플러그인 | `plugin/ai-basic-act/` | Claude Code 플러그인(스킬 2개, 명령 2개, `/mcp` 연결) |

## 3. 요청 흐름

### 3.1 법령 질문 (`POST /ask`)

1. 미들웨어가 `RequestTrace`를 열고 `X-Request-ID`를 붙인다.
2. 답변 캐시(PostgreSQL)에 같은 질문이 있으면 바로 돌려준다.
3. 그래프가 도구를 고르고 실행한다. 근거가 부족하면 질의를 한 번 다시 쓴다.
4. 근거 원문만 넣어 답변을 만들고 `[S번호]` 인용을 검증한다. 실패하면 한 번 다시 생성한다.
5. 응답 후 트레이스를 `request_runs` 등에 비동기로 저장한다.

### 3.2 준수 점검 (`POST /agents/compliance/runs`)

1. 실행을 만들고 백그라운드 작업으로 그래프를 돌린다. 진행 이벤트는 `/events` SSE로 나간다.
2. 고영향 해당이거나 신뢰도가 낮으면 `awaiting_approval`에서 멈춘다(체크포인트에 상태 저장).
3. 웹, Discord 버튼, API 중 하나로 승인하면 이어서 PDF를 만들고 알림을 보낸다.

### 3.3 사용량 질문 (`POST /analytics/ask`, MCP `query_usage`)

1. 모델이 `SqlPlan`(sql, 설명, chart_hint)을 만든다.
2. `validate_sql` → `analytics_ro` 읽기 전용 트랜잭션 실행. 실패하면 오류를 돌려주고 최대 2번 다시 쓴다.
3. 결과 표를 근거로 2~3문장 요약을 만든다. 화면은 숫자 타일, 선, 막대 중 하나와 표를 함께 보여 준다.

## 4. 데이터

| 저장소 | 내용 | 정의 |
|---|---|---|
| Qdrant | 조·항·호 계층 청크와 임베딩, payload(조문 번호, 장, 인용 관계) | `scripts/index_law.py` |
| `answer_cache` | 질문별 완성 답변 | `002_answer_cache.sql` |
| `request_runs`, `model_calls`, `tool_calls` | 관측 기록. 채널(api/mcp/mcp_client/notify), 인자 해시 | `003`, `004` |
| `compliance_runs` | 점검 실행 상태, 판정, 승인, 보고서 URL | `005` |
| `article_references` | 조문 인용 관계 | `006` |
| LangGraph 체크포인트 | 대화·점검 그래프 상태 | `AsyncPostgresSaver.setup()` |
| `analytics_ro` 역할 | 관측 4개 테이블 SELECT 전용 | `007` |

## 5. 테스트와 CI

| 워크플로 | 언제 | 내용 |
|---|---|---|
| `backend.yml` | PR, main | ruff, 단위 테스트(LLM·Qdrant·DB 모킹), MCP 테스트 |
| `frontend.yml` | PR, main | tsc, vitest, 빌드 |
| `integration.yml` | PR, main | 실제 Qdrant·PostgreSQL + 고정 벡터. `/ask`, MCP, SQL 에이전트, 장애 주입 |
| `eval.yml` | 수동, 매주 월 09:00 KST | 실제 임베딩으로 Recall@5 회귀 게이트, SQL 평가셋 점검 |
