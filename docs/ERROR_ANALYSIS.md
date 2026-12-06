# 오류 분석

이 문서는 두 가지를 정리한다.

1. **운영 데이터에서 도구 실패를 찾는 방법.** SQL 에이전트 경로로 `tool_calls`의 실패 상위 5개를 뽑는다.
2. **개발 중 실제로 겪은 오류.** M2~M4를 구현하면서 테스트와 로컬 검증에서 나온 오류를 증상, 원인, 해결, 교훈 순서로 기록했다.

법령 API 연동 초기 시행착오는 [TRIALS_AND_ERRORS.md](TRIALS_AND_ERRORS.md)에 따로 있다.

---

## 1. 도구 실패 상위 5개 뽑기

```bash
cd backend
uv run python scripts/tool_failure_report.py --days 7          # 고정 쿼리, analytics_ro로 실행
uv run python scripts/tool_failure_report.py --days 7 --llm    # SQL 에이전트가 쿼리를 직접 작성
```

두 모드 모두 `validate_sql`을 통과한 SELECT만 `analytics_ro` 계정, 읽기 전용 트랜잭션, 5초 제한으로 실행한다. 대시보드의 "사용량 분석" 탭이나 MCP `query_usage` 도구에 같은 질문을 넣어도 된다.

### 예시 결과 (시드 데이터)

> 아래 표는 `scripts/seed_observability.py`로 만든 **가짜 7일치 데이터**에서 뽑은 결과다. 실제 트래픽이 아니므로 수치 자체에는 의미가 없고, 보고서 형식과 분류 방법을 보여 주는 용도다. 실제 수치는 로컬이나 운영 DB에서 같은 명령으로 다시 뽑는다.

| tool_name | error_code | channel | failures | share_pct | avg_ms | last_seen |
|---|---|---|---|---|---|---|
| CreatePdf | FontNotFound | api | 6 | 21.4 | 955.4 | 2026-12-05 |
| GetArticle | ArticleNotFound | api | 6 | 21.4 | 34.6 | 2026-12-06 |
| CreatePdf | OSError | api | 4 | 14.3 | 905.3 | 2026-12-06 |
| GetArticle | ArticleNotFound | mcp | 4 | 14.3 | 30.2 | 2026-12-04 |
| GetRelatedArticles | ArticleNotFound | api | 4 | 14.3 | 54.7 | 2026-12-04 |

### 오류 코드별 대응

`error_code`는 예외 클래스 이름이다(`common/telemetry.py`의 `tool_call_scope`). 자주 나오는 코드와 대응은 다음과 같다.

| 오류 코드 | 뜻 | 대응 |
|---|---|---|
| `FontNotFound` / `OSError` (CreatePdf) | 한글 글꼴을 못 찾거나 보고서 폴더에 쓰지 못함 | `fonts-nanum` 설치 또는 `RAG_PDF_FONT` 지정, `generated_reports/` 권한 확인 |
| `ArticleNotFound` (GetArticle, GetRelatedArticles) | 없는 조 번호 요청. 대부분 모델이 조 번호를 잘못 추출 | 사용자 오류에 가까움. 비율이 갑자기 늘면 도구 선택 프롬프트 회귀를 의심 |
| `ReadTimeout` / `ResponseHandlingException` (SearchLaw) | Qdrant 응답 지연이나 연결 실패 | `/ask`는 502로 끝난다. Qdrant 상태와 컬렉션 존재 여부 확인 |
| `RateLimitError` (model_calls) | LLM 429 | `retry_rate_limit`가 `RAG_RETRY_WAIT_SECONDS` 간격으로 재시도. 소진되면 502 |

---

## 2. 개발 중 겪은 오류

### 2.1 외부 법률 인용을 지우는 정규식이 같은 법의 조문 참조까지 지움

**증상.** 조문 참조 그래프에서 제36조가 제32조, 제33조를 인용한다는 관계가 빠졌다. 단위 테스트의 기대값과 실제 관계 수가 달랐다.

**원인.** 「다른 법률」 제2조제1호 같은 외부 법률 인용을 지우려고 `「...」 제...` 뒤를 넓게 지우는 정규식을 썼다. 원문이 "「교통안전법」 제2조제1호부터 제3호까지, 제32조제2항에 따른"처럼 이어져 있어서 뒤따르는 같은 법의 `제32조제2항`까지 지워졌다.

**해결.** "제n조/항/호(의m)" 단위가 연속된 구조만 외부 인용으로 보는 정규식(`_UNIT` 반복)으로 바꿨다. 실제 원문 문장을 그대로 넣은 회귀 테스트(`test_external_laws_and_self_are_ignored`)를 추가했다.

**교훈.** 법령 문장은 인용이 쉼표로 길게 이어진다. "넓게 지우기"보다 인용 문법을 그대로 따라가는 패턴이 안전하고, 테스트 문장은 실제 조문에서 가져와야 한다.

### 2.2 색인 스크립트가 메타데이터 없이 청킹을 호출

**증상.** `scripts/index_law.py`를 실행하면 `chunk()` 인자 개수 오류로 바로 멈췄다.

**원인.** 청커 시그니처가 `chunk(root, metadata)`로 바뀌었는데 스크립트는 예전처럼 `chunk(root)`를 호출하고 있었다. 스크립트를 실행하는 테스트가 없어서 드러나지 않았다.

**해결.** `loader.metadata(root)`를 넘기도록 고쳤다. 이후 통합 테스트(`tests/integration`)가 같은 경로(로더, 청커, 인용 부착, Qdrant 색인)를 매번 실행한다.

**교훈.** 스크립트도 코드 경로다. CI에서 한 번은 실제로 돌려야 시그니처 변경을 잡는다.

### 2.3 MCP Streamable HTTP 세션 매니저를 두 번 실행할 수 없음

**증상.** `/mcp` 테스트를 두 개 이상 돌리면 두 번째부터 `StreamableHTTPSessionManager.run() can only be called once per instance`로 실패했다.

**원인.** FastMCP의 세션 매니저는 인스턴스당 한 번만 `run()`할 수 있다. 테스트들이 같은 FastAPI 앱 객체의 lifespan을 반복해서 열었다.

**해결.** 테스트마다 `create_app()`으로 앱을 새로 만든다. 앱 코드는 lifespan 안에서 세션 매니저를 한 번만 연다.

**교훈.** 라이브러리 객체의 수명 규칙(한 번만 실행 가능 등)은 테스트 고정물 설계에 그대로 반영해야 한다.

### 2.4 `/mcp`가 `/mcp/`로 리다이렉트되어 클라이언트가 실패

**증상.** Claude Code 플러그인이 `http://localhost:8000/mcp`에 연결하면 307 리다이렉트 후 실패했다.

**원인.** Starlette `Mount("/mcp")`는 끝에 슬래시를 붙인 경로로 리다이렉트한다. MCP 클라이언트는 POST 리다이렉트를 따라가지 않는다.

**해결.** `Mount` 대신 정확히 `/mcp`에 매칭되는 `Route`를 라우터에 직접 추가했다(`mcp_server/http.py`의 `mcp_route`).

**교훈.** 프로토콜 클라이언트는 브라우저처럼 관대하지 않다. 엔드포인트 경로는 문서에 적힌 그대로 테스트한다.

### 2.5 통합 테스트에서 MCP 호출이 421로 거절

**증상.** 실제 앱에 HTTP로 MCP `search_law`를 호출하는 통합 테스트가 `421 Misdirected Request`로 실패했다.

**원인.** DNS rebinding 방지 설정(`RAG_MCP_ALLOWED_HOSTS=localhost:*` 등)은 `Host` 헤더에 포트가 있어야 매칭된다. 테스트 클라이언트의 base URL이 포트 없는 `http://localhost`였다.

**해결.** 테스트 base URL을 `http://localhost:8000`으로 바꿨다. 보안 설정은 그대로 두었다.

**교훈.** 보안 검사에 걸린 테스트는 검사를 끄지 말고 요청을 실제 클라이언트처럼 만든다. 421은 Host/Origin 허용 목록부터 본다.

### 2.6 SQL 검증기가 `version()`을 통과시킴

**증상.** SQL 에이전트 차단 테스트를 쓰다가 `SELECT version()`과 `SELECT current_user`가 검증을 통과하는 것을 발견했다.

**원인.** 함수 이름 차단 목록에 `version`, `current_user`를 넣었지만 sqlglot은 이 함수들을 `CurrentVersion`, `CurrentUser` 같은 전용 노드로 파싱한다. 이름이 `current_version`이 되어 목록과 맞지 않았다.

**해결.** `current_*` 함수는 `current_date`, `current_time`, `current_timestamp`만 허용하고 나머지는 모두 거부하도록 바꿨다. 차단 쿼리 24종을 단위 테스트로 고정했다(`tests/test_sql_agent.py`). DB 쪽에서도 `analytics_ro` 역할이 네 테이블 SELECT만 가능해서, 검증을 우회해도 쓰기와 다른 테이블 접근은 거부된다는 것을 별도 테스트로 확인한다.

**교훈.** 파서 기반 차단 목록은 파서가 실제로 만드는 노드 이름으로 테스트해야 한다. 검증기 하나에 기대지 않고 DB 권한으로 한 번 더 막는다.

### 2.7 FastAPI 업그레이드 후 라우트 목록 테스트 실패

**증상.** 라우트 경로를 모아 확인하는 테스트가 `'_IncludedRouter' object has no attribute 'path'`로 실패했다.

**원인.** FastAPI 0.142부터 `include_router`가 `path` 속성이 없는 내부 라우트 객체를 남긴다.

**해결.** 테스트에서 `getattr(route, "path", "")`로 읽는다.

**교훈.** 프레임워크 내부 구조에 기대는 테스트는 업그레이드 때 깨진다. 가능하면 실제 요청으로 확인한다.

### 2.8 도구를 하나 추가하면 무관한 테스트가 깨짐

**증상.** `GetRelatedArticles`, `create_compliance_report`를 추가할 때마다 MCP 도구 목록을 고정한 테스트 여러 개가 함께 실패했다.

**원인.** 테스트가 "노출된 도구 전체 목록"을 그대로 비교했다.

**해결.** 도구 노출을 `config/tools.json` 허용 목록과 환경 변수(`RAG_MCP_*_ENABLED`)로 제어하고, 숨김 테스트는 해당 플래그를 명시적으로 끈다.

**교훈.** 목록 전체를 비교하는 테스트는 기능 추가 비용을 키운다. 확인하려는 성질(숨김, 허용 목록 밖 도구 거부)만 검사한다.

### 2.9 Discord 알림 임베드에 빈 필드와 이중 공백

**증상.** 판정 정보가 비어 있는 실행의 알림에서 라벨만 있고 값이 빈 필드와 "판정:  " 같은 이중 공백이 보였다.

**원인.** 선택 필드를 값 확인 없이 모두 넣었다.

**해결.** 빈 값 필드를 거르고 문자열을 조합하기 전에 정리한다(`tests/test_notifier.py`).

**교훈.** 사람에게 보내는 메시지는 "값이 없을 때"를 따로 테스트한다.

### 2.10 Windows에서 PostgreSQL 비동기 연결 실패

**증상.** Windows PowerShell에서 `scripts/index_law.py`를 실행하면 Qdrant 색인은 끝나지만 `Psycopg cannot use the 'ProactorEventLoop' to run in async mode`가 반복되고 `article_references` 저장을 건너뛰었다.

**원인.** Windows의 기본 asyncio 루프는 ProactorEventLoop인데 psycopg 비동기 모드는 이 루프를 지원하지 않는다. uvicorn 0.54도 Windows에서는 ProactorEventLoop를 쓴다. 개발과 CI가 Linux라서 드러나지 않았다.

**해결.** `common/event_loop.py`에 `run_async()`(Windows에서 `loop_factory=asyncio.SelectorEventLoop`)를 두고 스크립트·평가 스크립트 12개가 이것으로 시작하게 했다. API 서버는 `python -m app`으로 띄우면 Windows에서 uvicorn에 SelectorEventLoop 팩토리를 넘긴다. stdio MCP 서버는 시작할 때 Selector 정책을 설정한다.

**교훈.** 사용자가 쓰는 OS에서 한 번은 실행해 봐야 한다. 진입점마다 `asyncio.run`을 직접 부르지 말고 공용 함수 하나로 모으면 이런 플랫폼 차이를 한 곳에서 고칠 수 있다.

---

## 3. 장애 주입으로 확인한 동작

`.github/workflows/integration.yml`(로컬: `tests/integration`)에서 실제 Qdrant, PostgreSQL과 함께 확인한다.

| 장애 | 기대 동작 | 테스트 |
|---|---|---|
| LLM 429 한 번 | 재시도 후 200 | `test_llm_429_is_retried` |
| LLM 429 계속 | 502, `request_runs.status = 'error'` 기록 | `test_llm_429_exhausted_returns_502_and_is_traced` |
| Qdrant 연결 불가 | 502, 오류 메시지 | `test_qdrant_down_returns_502` |
| 외부 MCP 서버 다운 | 시작할 때 그 서버만 건너뛰고 `/ask` 정상 | `test_external_mcp_server_down_is_skipped` |
