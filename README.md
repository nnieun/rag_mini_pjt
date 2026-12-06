# AI 기본법 근거 기반 RAG

[![backend](https://github.com/nnieun/rag_mini_pjt/actions/workflows/backend.yml/badge.svg)](https://github.com/nnieun/rag_mini_pjt/actions/workflows/backend.yml)
[![frontend](https://github.com/nnieun/rag_mini_pjt/actions/workflows/frontend.yml/badge.svg)](https://github.com/nnieun/rag_mini_pjt/actions/workflows/frontend.yml)
[![integration](https://github.com/nnieun/rag_mini_pjt/actions/workflows/integration.yml/badge.svg)](https://github.com/nnieun/rag_mini_pjt/actions/workflows/integration.yml)
[![eval](https://github.com/nnieun/rag_mini_pjt/actions/workflows/eval.yml/badge.svg)](https://github.com/nnieun/rag_mini_pjt/actions/workflows/eval.yml)

AI 기본법(인공지능 발전과 신뢰 기반 조성 등에 관한 기본법)을 묻고, 점검하고, 그 사용 기록까지 분석할 수 있는 에이전트 서비스다.

처음에는 "법을 잘 몰라도 질문하면 조문을 근거로 답해 주는 RAG"로 시작했다. 만들다 보니 실제로 필요한 건 답변 하나가 아니었다. 우리 서비스가 고영향 AI에 해당하는지 판단해야 했고, 그 판단을 사람이 승인해야 했고, 팀이 이걸 얼마나 쓰는지도 궁금해졌다. 그래서 지금은 세 개의 에이전트가 같은 도구를 나눠 쓰는 구조가 됐다.

- **법령 QA**: 질문하면 원문 조문을 찾아 `[S1]`처럼 출처를 달아 답한다. 법에 없는 내용은 지어내지 않고 모른다고 한다.
- **준수 점검**: 서비스 설명서를 넣으면 고영향 AI 해당 여부와 지켜야 할 의무를 조문 근거와 함께 정리한다. 위험한 판정은 사람이 승인해야 PDF 보고서가 나온다.
- **사용량 분석**: "지난주 오류가 제일 많았던 도구는?" 같은 질문을 안전한 읽기 전용 SQL로 바꿔 답한다.

이 기능들은 웹 화면, Claude Code(MCP 플러그인), Discord에서 똑같이 쓸 수 있다.

> 대상 법령: 인공지능 발전과 신뢰 기반 조성 등에 관한 기본법 · 법률 제21311호 · 2026년 7월 21일 시행 · 법령 일련번호(MST) `282791`

---

## 목차

1. [화면으로 보기](#1-화면으로-보기)
2. [무엇이 들어 있나](#2-무엇이-들어-있나)
3. [바로 실행해 보기](#3-바로-실행해-보기)
4. [전체 구조](#4-전체-구조)
5. [법령 QA는 어떻게 답을 찾나](#5-법령-qa는-어떻게-답을-찾나)
6. [준수 점검 에이전트](#6-준수-점검-에이전트)
7. [사용량 분석 (Text-to-SQL)](#7-사용량-분석-text-to-sql)
8. [조문 관계 그래프](#8-조문-관계-그래프)
9. [MCP 서버와 Claude Code 플러그인](#9-mcp-서버와-claude-code-플러그인)
10. [Discord 연동](#10-discord-연동)
11. [기록과 관측](#11-기록과-관측) · [과부하 보호](#과부하-보호)
12. [품질은 어떻게 확인하나](#12-품질은-어떻게-확인하나)
13. [API 한눈에 보기](#13-api-한눈에-보기)
14. [프로젝트 폴더](#14-프로젝트-폴더)
15. [최근 추가·수정된 것](#15-최근-추가수정된-것)
16. [남은 일](#16-남은-일)
17. [더 읽을 문서](#17-더-읽을-문서)

---

## 1. 화면으로 보기

### 법령 질문과 근거 원문

![AI 기본법 법령 검색 서비스 화면](docs/assets/service-screen.png)

질문을 하면 답변이 왼쪽에, 답변에 쓰인 조문 원문이 오른쪽에 나온다. 답변 속 `[S1]`을 누르면 해당 원문으로 바로 이동한다. 이전 답변의 `[S1]`을 눌러도 그 답변의 원문이 열린다.

같은 대화 안에서 "그럼 그건 누가 해야 해?", "방금 거 중복이야?"처럼 이어서 물어도 된다. 후속 질문은 두 단계로 처리한다. 먼저 이전 대화를 보고 검색용 질의로 바꿔 조문을 다시 찾고, 답변을 쓸 때는 사용자가 실제로 쓴 문장과 이전 질문·답변을 같이 넘겨서 그 질문에 먼저 답하게 한다.

### 범위 밖 질문은 거절

![AI 기본법 범위 밖 질문 거절 화면](docs/assets/out-of-scope-after.png)

"AI가 사고를 내면 손해배상은?"처럼 이 법에 없는 질문에는 일반 상식으로 그럴듯하게 답하지 않는다. "제공된 AI 기본법 근거에서는 확인할 수 없습니다."라는 한 문장만 돌려주고, 상관없는 조문도 띄우지 않는다.

### 조문 관계

![조문 참조 관계 그래프](docs/assets/reference-graph.png)

법 안에서 어떤 조문이 어떤 조문을 인용하는지 장별로 그린 그래프다. 조문 하나를 고르면 그 조문이 인용하는 쪽(파랑)과 그 조문을 인용하는 쪽(주황)이 강조되고 본문이 함께 뜬다.

### 사용량 분석

![사용량 분석 대시보드](docs/assets/usage-dashboard.png)

자연어로 물으면 SQL을 만들어 실행하고, 요약 문장과 차트, 실제로 실행된 SQL, 결과 표를 같이 보여 준다. 스크린샷 속 숫자는 예시 데이터다.

---

## 2. 무엇이 들어 있나

| 기능 | 한 줄 설명 | 어디서 쓰나 |
|---|---|---|
| 법령 QA | Dense + BM25 하이브리드 검색으로 조문을 찾고 출처를 달아 답한다 | 웹 "질문", `POST /ask`, MCP `ask_law`, Discord `/law` |
| 후속 대화 | 이전 3턴 맥락으로 질문을 다시 쓰고, 대화 상태는 PostgreSQL에 저장한다 | 웹, `POST /ask` |
| 문서 추출·요약 | TXT·XML·PDF·이미지(OCR)에서 글을 뽑고 요약한다 | `POST /documents/extract`, `/documents/summarize` |
| PDF 보고서 | "방금 답변 PDF로 저장해줘"라고 하면 보고서를 만든다 | 웹, `/reports/*.pdf` |
| 준수 점검 에이전트 | 서비스 설명서로 고영향 AI 해당 여부와 의무 체크리스트를 만든다. 위험하면 사람 승인 | 웹 "준수 점검", MCP `create_compliance_report`, Discord `/compliance` `/review` |
| 사용량 분석 | 자연어 질문을 검증된 읽기 전용 SQL로 바꿔 사용 기록을 분석한다 | 웹 "사용량 분석", `POST /analytics/ask`, MCP `query_usage` |
| 조문 관계 | 같은 법 안의 조문 인용 관계를 그래프로 보여 준다 | 웹 "조문 관계", `GET /law/references/graph`, MCP `get_related_articles` |
| MCP 서버 | 위 도구들을 MCP로 연다 (HTTP `/mcp`, stdio) | Claude Code, Claude Desktop 등 |
| MCP 클라이언트 | 반대로 외부 MCP 서버의 도구를 우리 에이전트가 가져다 쓴다 | `config/mcp_servers.json` |
| Claude Code 플러그인 | MCP 연결 + 스킬 2개 + 명령 2개를 한 번에 설치 | `plugin/ai-basic-act` |
| Discord | 점검 결과 알림(웹후크)과 질문·점검·승인 봇 | `common/notifier.py`, `bots/discord_bot.py` |
| 관측 기록 | 요청·LLM 호출·도구 호출마다 토큰, 지연, 오류를 저장한다 | PostgreSQL `request_runs` 외 |
| 평가와 CI | 검색 회귀, 답변 품질, 준수 점검, SQL 정확도 평가 + 통합 테스트 | `backend/eval/`, `.github/workflows/` |

### 지금까지 잰 숫자

실제로 측정한 것만 적었다. 실제 LLM 키가 필요한 새 평가들은 스크립트는 준비됐지만 아직 돌리지 않았다.

| 지표 | 값 | 비고 |
|---|---|---|
| 검색 Recall@5 / Hit@5 (45문항, Hybrid) | 0.8929 / 0.9286 | 주간 평가에서 0.02 넘게 떨어지면 실패 처리 |
| 정의형 질문 리랭킹 후 MRR@5 (5문항) | 1.000 | 리랭커 설정 비교는 5.4절 |
| 환각 비율 (10문항, LLM Judge) | 0% | 30문항 × 5회 반복 평가로 확대 예정 |
| 범위 밖 질문 거절 | 5/5 | |
| 준수 점검 판정 정확도 (20건, 목표 85%) | 측정 전 | `eval/run_compliance.py` |
| 사용량 질문 실행 정확도 (30문항) | 측정 전 | 평가셋 정답 SQL 자체는 30/30 검증 |
| SQL 안전장치 | 위험 쿼리 24종 차단 테스트 | 검증기 + DB 권한 이중 차단 |

---

## 3. 바로 실행해 보기

필요한 것: Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 22 + pnpm, Docker, OpenAI API 키, 국가법령정보센터 Open API 키(OC).

### 3.1 환경 변수

```bash
cd backend
cp .env.example .env
```

`.env`에서 최소한 이 두 개는 채운다.

```dotenv
OPENAI_API_KEY=sk-...
LAW_API_OC=발급받은_OC
```

LLM과 임베딩 모두 `OPENAI_API_KEY` 하나로 동작한다. OpenAI 호환 게이트웨이를 쓸 때만 `OPENAI_API_KEY`를 비우고 `LLM_API_KEY`·`LLM_BASE_URL`을 넣으면 된다. 나머지 값(캐시, 리랭커, MCP, Discord 등)은 `.env.example`에 주석과 함께 기본값이 들어 있다. `.env`는 커밋하지 않는다.

### 3.2 Qdrant·PostgreSQL 띄우기

```bash
cd backend/docker
docker compose up -d
```

PostgreSQL은 볼륨을 처음 만들 때 `postgres-init/001~007` 스크립트로 테이블과 분석용 읽기 전용 계정(`analytics_ro`)까지 만든다. 이미 볼륨이 있는 상태라면 새로 추가된 SQL만 직접 실행하면 된다.

```bash
docker compose exec -T postgres psql -U aiuser -d ai_basic_law -f /docker-entrypoint-initdb.d/007_analytics_ro.sql
```

### 3.3 법령 색인

```bash
cd backend
uv sync
uv run python scripts/index_law.py --collection ai_basic_law_adaptive_anchor_v1 --recreate
```

`--recreate`는 기존 컬렉션을 지우고 다시 만든다. 처음 한 번이나 청킹을 바꿨을 때만 붙인다.

### 3.4 서버와 화면

```bash
# 터미널 1
cd backend
uv run python -m app --port 8000 --reload

# 터미널 2
cd frontend
pnpm install
pnpm dev
```

브라우저에서 `http://localhost:8443`을 연다. Swagger 문서는 `http://127.0.0.1:8000/docs`에 있다.

사용량 분석 화면에 보여 줄 데이터가 없다면 시드 데이터를 넣어 볼 수 있다. 시드 데이터는 표식이 붙어 있어서 `--clear`로 깔끔하게 지워진다.

```bash
uv run python scripts/seed_observability.py          # 넣기
uv run python scripts/seed_observability.py --clear  # 지우기
```

### 3.5 Windows에서 실행할 때

- 서버는 `uvicorn app.main:app` 대신 꼭 `uv run python -m app`으로 띄운다. Windows 기본 이벤트 루프(Proactor)에서는 psycopg 비동기 연결이 실패하는데, `python -m app`은 Selector 루프로 바꿔서 띄운다. 색인·평가 스크립트도 같은 처리가 들어 있다.
- PowerShell에서는 `<` 리다이렉트가 안 되므로 SQL 파일은 위처럼 `psql -f`로 실행한다.
- MCP 설정에서 `npx`를 쓰는 외부 서버는 `npx.cmd`로 적어야 한다.

---

## 4. 전체 구조

```mermaid
flowchart LR
    subgraph clients["쓰는 곳"]
        web["React 웹"]
        cc["Claude Code<br/>(플러그인)"]
        dc["Discord 봇"]
    end

    subgraph api["FastAPI"]
        ask["/ask<br/>법령 QA 그래프"]
        comp["/agents/compliance<br/>준수 점검 그래프"]
        ana["/analytics/ask<br/>SQL 에이전트"]
        law["/law/references/graph"]
        mcp["/mcp<br/>MCP 서버"]
    end

    tools["공용 도구 레지스트리<br/>SearchLaw · GetArticle<br/>GetRelatedArticles · CreatePdf"]

    web --> ask & comp & ana & law
    cc --> mcp
    dc --> ask & comp
    mcp --> tools
    ask --> tools
    comp --> tools

    tools --> qdrant[("Qdrant<br/>법령 청크")]
    ask & comp --> llm["OpenAI LLM"]
    ana -->|"analytics_ro<br/>읽기 전용"| pg[("PostgreSQL")]
    ask & comp & mcp -->|"요청·모델·도구 기록<br/>캐시·체크포인트"| pg
    comp -->|"완료·승인 대기"| hook["Discord 웹후크"]
```

핵심은 **도구를 한 곳에서 관리한다**는 점이다. 법령 검색, 조문 조회, 관련 조문, PDF 생성 같은 도구는 `rag/tools.py`에 한 번만 정의하고, `config/tools.json`의 허용 목록에 있는 것만 LLM과 MCP에 노출한다. 그래서 웹에서 부르든 Claude Code에서 부르든 같은 인자 검증을 거치고, 같은 테이블에 호출 기록이 남는다.

더 자세한 그림과 설계 이유는 [아키텍처 문서](docs/ARCHITECTURE.md)와 [ADR](docs/adr/README.md)에 정리했다.

---

## 5. 법령 QA는 어떻게 답을 찾나

### 5.1 한 번의 질문이 지나가는 길

`POST /ask`는 LangGraph로 만든 그래프를 실행한다.

```text
질문
 ├─ 후속 질문이면 → 앞 대화를 보고 독립된 검색 문장으로 다시 쓰기
 ├─ LLM이 의도를 보고 도구 선택: SearchLaw / GetArticle / CreatePdf
 ├─ 도구 실행
 │    └─ 근거가 부족하면 질의를 바꿔 한 번 더 검색
 ├─ 검색된 조각을 전체 조문으로 넓혀서 답변 생성
 ├─ 인용 [S번호]와 필수 항목 검증
 │    └─ 틀리면 근거를 보강해 한 번 더 생성
 └─ 답변 캐시 저장 후 반환
```

"제33조 보여줘"처럼 조문 번호가 있으면 검색 대신 `GetArticle`로 정확히 가져오고, "방금 답변 PDF로 만들어줘"면 `CreatePdf`를 부른다. 도구 호출을 지원하지 않는 LLM 엔드포인트에서는 규칙으로 같은 도구를 고른다. 같은 질문은 PostgreSQL 캐시에서 바로 돌려주고(기본 30일), `refresh: true`면 새로 만든다.

### 5.2 법령 데이터와 청킹

국가법령정보센터 Open API에서 AI 기본법 XML을 받아 장·절·조·항·호·목 구조를 그대로 파싱한다.

청킹은 다섯 번 바꿨다. 조 단위로만 자르면 제2조(정의)처럼 긴 조문이 한 덩어리가 돼서 "고영향 인공지능이란?"에 제2조보다 다른 조문이 먼저 나왔다. 반대로 모든 계층을 다 자르면 400개가 넘는 조각이 생기고 같은 문장이 여러 번 검색됐다. 최종적으로 정착한 규칙은 이렇다.

1. 조문이 800자 이하면 통째로 하나의 조각으로 둔다.
2. 길면 전체 조문은 `parent`로 보관만 하고(검색 제외), 항 → 호 → 목 순으로 800자 이하가 될 때까지 내려가 `child`를 만든다.
3. 긴 항·호의 도입 문장("고영향 인공지능이란 다음 각 목의…")은 `anchor`로 따로 저장해 정의 질문에 잘 걸리게 한다.
4. 장·절 제목은 조각으로 만들지 않고 메타데이터로만 붙인다.
5. 검색은 `child`·`anchor`로 하고, 답변을 만들 때는 `parent`로 전체 조문을 붙인다.

결과는 118개 조각(검색 대상 111개, 부모 7개)이다. 실험 과정은 `backend/notebook/`과 [시행착오 기록](docs/TRIALS_AND_ERRORS.md)에 있다.

### 5.3 검색: Hybrid가 기본, 리랭킹은 정의 질문에만

질문 임베딩으로 찾는 Dense 검색과 단어로 찾는 BM25를 RRF로 섞는다. BM25에는 장·조·항 번호와 제목도 같이 넣어서 "제31조" 같은 질문에도 강하다.

45문항 골든셋으로 비교한 결과다.

| 방법 | Hit@5 | Recall@5 | MRR@5 |
|---|---:|---:|---:|
| Dense | 0.8095 | 0.7738 | 0.6702 |
| **Hybrid** | **0.9286** | **0.8929** | 0.7210 |
| Hybrid + Qwen 리랭킹 | 0.9048 | 0.8810 | **0.8452** |

리랭킹은 정답을 1위로 끌어올리는 데는 좋았지만(MRR 최고), 몇몇 질문에서 정답을 5위 밖으로 밀어냈다. 법률 QA에서는 근거를 놓치는 게 더 치명적이라 **기본은 Hybrid**로 두고, 순위가 특히 중요한 정의형 질문("~란 무엇인가요?")에만 `Qwen3-Reranker-0.6B`를 적용한다.

"관련 조문 전부 정리해줘"처럼 목록을 원하는 질문은 후보를 20개까지 넓혀서 관련 있는 조문 수를 세고, 화면에는 5개를 먼저 보여 준 뒤 "나머지 N개 조문 보기"로 펼친다.

### 5.4 리랭커 속도 맞추기

정의형 질문 5개로 후보 수·입력 길이·배치 크기를 바꿔 봤다. 정확도는 셋 다 같았고 속도만 달랐다.

| 설정 | 후보 | 길이 | 배치 | MRR@5 | 워밍 후 평균 |
|---|---:|---:|---:|---:|---:|
| 처음 설정 | 20 | 2048 | 1 | 1.0 | 608ms |
| 중간 | 10 | 768 | 4 | 1.0 | 258ms |
| **채택** | **5** | **512** | **5** | **1.0** | **160ms** |

모델 첫 로딩(약 5초)은 서버 시작 때 미리 해 두기 때문에 첫 사용자가 기다리지 않는다.

### 5.5 답변 규칙

- 검색된 법령 원문만 쓴다. 조문 내용이나 번호를 추측하지 않는다.
- 핵심 문장마다 `[S1]` 형식으로 출처를 단다. 존재하지 않는 출처 번호를 쓰면 검증에서 걸러 다시 만든다.
- 근거가 일부라도 있으면 확인되는 부분까지 답한다.
- 근거가 전혀 없으면 정해진 거절 문장 하나만 돌려주고 `sources`는 비운다.

---

## 6. 준수 점검 에이전트

"우리 채용 서비스가 AI 기본법상 뭘 해야 하지?"에 답하는 에이전트다. 서비스 설명을 글로 붙여 넣거나 파일(TXT, PDF, 이미지)로 올리면 된다.

```text
설명서 읽기 → 서비스 특징 추출 → (도구로 조문 찾기)×최대 8회 → 의무별 판정 → 인용 검증
                                                                     ├─ 위험·불확실 → 사람 승인 대기
                                                                     └─ 그 외 → 완료 + PDF
```

1. **서비스 특징 추출**: 이름, 활용 영역(채용·의료 등), 개인을 평가하는지, 생성형인지, 딥페이크 같은 결과물을 만드는지, 개발사인지 이용사인지, 국내 영업소가 있는지 등을 뽑는다. 설명서에 없는 정보는 "판단 정보 부족"으로 따로 표시한다.
2. **조문 조사**: ReAct 방식으로 LLM이 `SearchLaw`, `GetArticle`, `GetRelatedArticles`를 필요한 만큼(최대 8번) 부른다.
3. **판정**: 제2조제4호의 고영향 영역 11개(가~카목)에 해당하는지, 그리고 제31~36조의 주요 의무 9개 각각이 "해당 / 해당 가능 / 해당 없음 / 판단 정보 부족" 중 무엇인지, 해야 할 일과 근거 출처를 정리한다.
4. **인용 검증**: 해당한다고 한 의무에는 반드시 실제 검색된 출처가 붙어 있어야 한다. 틀리면 오류를 알려 주고 한 번 다시 만든다.
5. **사람 승인**: 고영향 AI로 판정됐거나, 확신도가 0.7보다 낮거나, 인용 오류가 끝내 안 고쳐졌으면 LangGraph `interrupt()`로 멈춘다. 담당자가 승인하면 그때 PDF 보고서가 나오고, 반려하면 사유가 기록된다.

LLM 판정이 실패하면(출력 한도 초과, 429 등) 키워드와 프로필로 판정하는 규칙 기반 판정으로 대신하고, 그 원인을 보고서의 "판단에 쓴 가정"과 서버 로그에 남긴다. 점검 결과는 길어서 QA보다 큰 출력 한도(`RAG_COMPLIANCE_MAX_TOKENS`, 기본 4096)를 쓴다.

웹 "준수 점검" 탭에서는 진행 단계가 SSE로 실시간 표시되고, 승인 대기 상태면 승인·반려 버튼이 뜬다. 실행 기록은 `compliance_runs` 테이블에 남아서 서버를 재시작해도 이어서 승인할 수 있다. 결과에는 "법률 자문이 아님"이라는 고지가 항상 붙는다.

설계 이유: [ADR 0003 사람 승인](docs/adr/0003-compliance-human-in-the-loop.md)

---

## 7. 사용량 분석 (Text-to-SQL)

운영하다 보면 "이번 주 평균 응답 시간은?", "어떤 도구가 제일 많이 실패해?", "승인 대기 중인 점검이 몇 건이지?" 같은 질문이 생긴다. 이걸 SQL 없이 물어볼 수 있게 했다.

LLM이 SQL을 만들고, 실행 전에 몇 겹으로 막는다.

1. **SQL 검증기 (sqlglot)**: `SELECT` 한 문장만 허용한다. 볼 수 있는 테이블은 `request_runs`, `model_calls`, `tool_calls`, `compliance_runs` 네 개뿐이고, `pg_*` 시스템 함수, `dblink`, `version()`·`current_user` 같은 정보 노출 함수, `INTO`, `FOR UPDATE`, 쓰기 CTE는 거부한다. `LIMIT`이 없거나 500을 넘으면 500으로 맞춘다.
2. **DB 권한**: 실행은 `analytics_ro` 계정으로 한다. 이 계정은 위 네 테이블 `SELECT` 권한만 있고, 기본이 읽기 전용 트랜잭션이며, 쿼리 하나에 5초 제한이 걸려 있다. 검증기를 뚫더라도 DB가 한 번 더 막는다.
3. **재시도**: 검증이나 실행에서 실패하면 오류 내용을 알려 주고 최대 2번 다시 만든다.

결과는 요약 문장, 차트(시간이면 선, 범주면 막대), 실행된 SQL, 표로 돌아온다. 웹 "사용량 분석" 탭, `POST /analytics/ask`, MCP `query_usage`에서 같은 서비스를 쓴다.

평가셋 30문항(`eval/sql_set.jsonl`)은 정답 SQL의 결과와 행 단위로 비교해서 실행 정확도를 잰다.

설계 이유: [ADR 0004 Text-to-SQL 다중 방어](docs/adr/0004-text-to-sql-defense-in-depth.md)

---

## 8. 조문 관계 그래프

법 조문은 "제33조에 따른…", "제34조제1항의…"처럼 서로를 자주 인용한다. 이 관계를 법령 XML에서 뽑아 그래프로 만들었다.

- 같은 법 안의 인용만 잡는다. "「개인정보 보호법」 제2조" 같은 다른 법 인용은 걸러낸다.
- 어느 항에서 인용했는지까지 기록해 둔다 (`article_references` 테이블).
- `GetRelatedArticles` 도구로 에이전트가 "이 조문과 같이 봐야 할 조문"을 찾을 때 쓴다. 준수 점검 에이전트가 의무 조문의 예외·절차 조문을 따라갈 때 특히 유용하다.
- 웹 "조문 관계" 탭은 `GET /law/references/graph` 결과를 장별로 배치해서 보여 준다.

설계 이유: [ADR 0005 조문 참조 그래프](docs/adr/0005-article-reference-graph.md)

---

## 9. MCP 서버와 Claude Code 플러그인

### MCP 서버

법령 도구를 MCP로 열어 두어서 Claude Code나 Claude Desktop에서 바로 쓸 수 있다.

| 종류 | 이름 | 하는 일 |
|---|---|---|
| 도구 | `search_law` | 하이브리드 검색으로 조문 조각 찾기 |
| 도구 | `get_article` | 조문 번호로 원문 가져오기 |
| 도구 | `get_related_articles` | 인용 관계로 연결된 조문 찾기 |
| 도구 | `ask_law` | 법령 QA 그래프 전체 실행 (답변 + 출처) |
| 도구 | `create_compliance_report` | 준수 점검 실행, 결과·보고서 링크 반환 |
| 도구 | `query_usage` | 사용량 분석 질문 |
| 리소스 | `law://ai-basic-act/toc`, `law://ai-basic-act/articles/{번호}` | 목차와 조문 원문 |
| 프롬프트 | `compliance_check` | 준수 점검용 질문 틀 |

두 가지 방식으로 띄울 수 있다.

```bash
# 1) FastAPI에 붙어 있는 HTTP 엔드포인트 (서버를 띄우면 자동으로 열림)
http://localhost:8000/mcp        # RAG_MCP_TOKEN을 설정하면 Bearer 토큰 필요

# 2) stdio
cd backend && uv run python -m mcp_server
```

MCP로 들어온 호출도 웹 요청과 같은 도구 실행 경로를 지나고, `tool_calls.channel = 'mcp'`와 인자 해시로 기록된다.

### MCP 클라이언트 (외부 도구 가져오기)

반대 방향도 된다. `backend/config/mcp_servers.json`에 외부 MCP 서버를 적어 두면 그 서버의 도구가 `서버명_도구명`으로 LLM의 도구 목록에 추가된다. 기본값은 비어 있고, 예시는 `mcp_servers.example.json`(파일시스템 서버)에 있다. 연결에 실패한 서버만 빼고 나머지는 정상 동작한다.

### Claude Code 플러그인

```text
/plugin marketplace add nnieun/rag_mini_pjt
/plugin install ai-basic-act@rag-mini-pjt
```

설치하면 들어오는 것:

- **MCP 연결**: 위 서버(`http://localhost:8000/mcp`)
- **스킬 `law-citation`**: 조문을 인용하기 전에 반드시 원문을 다시 확인하도록 절차를 고정한다
- **스킬 `compliance-check`**: 서비스 설명을 받아 점검 에이전트를 호출하고 결과를 정리한다
- **명령 `/law`, `/compliance`**

자세한 내용: [MCP 서버 README](backend/mcp_server/README.md) · [플러그인 README](plugin/ai-basic-act/README.md) · [데모 시나리오](docs/PLUGIN_DEMO.md) · [ADR 0001](docs/adr/0001-mcp-server-in-fastapi.md)

---

## 10. Discord 연동

### 웹후크 알림

`.env`에 `DISCORD_WEBHOOK_URL`을 넣으면 준수 점검이 끝나거나, 승인을 기다리거나, 반려·실패했을 때 채널에 알림이 간다. 판정 요약과 보고서 링크가 같이 붙는다. 알림이 실패해도 점검 자체는 영향을 받지 않는다. 비워 두면 아무것도 보내지 않는다.

### 봇

```bash
cd backend
uv sync --extra discord
uv run python -m bots.discord_bot
```

| 명령 | 하는 일 |
|---|---|
| `/law <질문>` | 법령 QA 결과를 출처와 함께 보여 준다 |
| `/compliance <서비스 설명>` | 준수 점검을 시작하고 판정을 알려 준다 |
| `/review <run_id>` | 승인 대기 중인 점검을 승인·반려 버튼과 함께 띄운다 |

승인 버튼은 `DISCORD_APPROVER_ROLE_ID` 역할이 있는 사람만(역할을 안 정했으면 서버 관리 권한이 있는 사람만) 누를 수 있다. 봇을 재시작해도 이전 버튼이 계속 동작한다.

설계 이유: [ADR 0002](docs/adr/0002-discord-notifier.md)

---

## 11. 기록과 관측

모든 요청에 `request_id`가 붙고 응답 헤더 `X-Request-ID`로도 돌아온다. 이 아이디로 다음 기록을 따라갈 수 있다.

| 테이블 | 담는 것 |
|---|---|
| `request_runs` | 요청 단위: 엔드포인트, 상태, 전체 지연 시간, 오류 |
| `model_calls` | LLM 호출마다 모델, 입력·출력 토큰, 지연 시간 |
| `tool_calls` | 도구 호출마다 이름, 채널(api/mcp), 인자 해시, 성공 여부, 오류 코드 |
| `compliance_runs` | 준수 점검 실행 상태, 판정, 승인자, 보고서 경로 |
| `answer_cache` | 질문별 답변 캐시 |
| LangGraph 체크포인트 | `thread_id`별 대화 상태 |
| `article_references` | 조문 인용 관계 |

이 테이블들이 그대로 사용량 분석(7절)의 재료가 된다. 도구 실패 상위 5개는 `scripts/tool_failure_report.py`로 뽑을 수 있고, 그 결과와 대응 방법은 [오류 분석 문서](docs/ERROR_ANALYSIS.md)에 정리했다.

### 과부하 보호

몇 명이 연달아 질문을 쏟아 내면 OpenAI 쪽 한도에 걸려서 모두가 한참 기다리다 실패하게 된다. 그래서 LLM을 쓰는 요청은 미리 막는다.

- **사람마다 횟수 제한**: 같은 클라이언트(IP)는 60초에 10번까지. 넘으면 바로 429와 함께 "현재 사용량이 많습니다. 잠시 뒤에 다시 시도해 주세요."를 돌려주고, `Retry-After` 헤더로 몇 초 뒤에 다시 하면 되는지 알려 준다.
- **전체 동시 실행 제한**: 서버 전체에서 동시에 LLM을 돌리는 요청은 4개까지. 다섯 번째 요청은 기다리게 하지 않고 같은 안내로 바로 돌려보낸다.
- **OpenAI가 429를 줄 때**: 먼저 기다렸다가 재시도하고, 그래도 안 되면 502 오류 대신 위와 같은 안내(429)로 바꿔 준다. 준수 점검이 이 이유로 실패하면 `error_code`가 `rate_limited`로 남는다.

적용 대상은 `/ask`, `/documents/summarize`, 준수 점검 시작, `/analytics/ask`, 그리고 MCP 도구 호출이다(MCP는 모든 클라이언트가 한 묶음으로 세어진다). 조회나 승인처럼 LLM을 안 쓰는 요청은 제한하지 않는다. 웹 화면에서는 빨간 오류 대신 "잠시만 기다려 주세요" 안내가 뜨고, Discord 봇도 같은 문장을 보여 준다.

숫자는 `.env`에서 바꾼다.

```dotenv
RAG_RATE_LIMIT_ENABLED=true
RAG_RATE_LIMIT_REQUESTS=10        # 클라이언트당 횟수
RAG_RATE_LIMIT_WINDOW_SECONDS=60  # 몇 초 동안
RAG_MAX_CONCURRENT_LLM=4          # 서버 전체 동시 실행
RAG_BUSY_RETRY_AFTER_SECONDS=5    # 동시 실행이 꽉 찼을 때 안내할 대기 시간
RAG_TRUST_FORWARDED_FOR=false     # 리버스 프록시 뒤라면 true
```

제한은 서버 프로세스 메모리에서 센다. 서버를 여러 대 띄우면 서버마다 따로 세므로, 그때는 Redis 같은 공유 저장소로 옮겨야 한다. Discord 봇은 서버 입장에서 한 클라이언트라 봇 사용자 전원이 한 묶음으로 세어진다.

---

## 12. 품질은 어떻게 확인하나

### 테스트

| 종류 | 규모 | 실행 |
|---|---|---|
| 백엔드 단위 테스트 | 246개 (LLM·Qdrant·DB는 모킹, 키 없이 실행) | `cd backend && uv run python -m unittest discover -s tests` |
| 통합 테스트 | 실제 Qdrant + PostgreSQL에 고정 벡터·스크립트 LLM으로 전체 흐름 확인, 장애 주입 포함 | `INTEGRATION=1 ... -s tests/integration` |
| 프론트엔드 | vitest 19개 + 타입 검사 + 빌드 | `cd frontend && pnpm exec vitest run` |
| MCP | stdio 서브프로세스로 실제 MCP 왕복 | 단위 테스트에 포함 |

통합 테스트의 장애 주입은 LLM이 429를 돌려줄 때(재시도, 끝내 실패), Qdrant가 죽었을 때, 외부 MCP 서버가 죽었을 때 서비스가 어떻게 버티는지 확인한다. 결과는 [오류 분석 3절](docs/ERROR_ANALYSIS.md)에 있다.

### CI (GitHub Actions)

| 워크플로 | 언제 | 무엇을 |
|---|---|---|
| `backend.yml` | backend·plugin 변경 PR | ruff + 단위 테스트 + MCP stdio 테스트 |
| `frontend.yml` | frontend 변경 PR | 타입 검사 + 테스트 + 빌드 |
| `integration.yml` | backend 변경 PR | Qdrant·PostgreSQL 서비스 컨테이너로 통합 테스트 |
| `eval.yml` | 매주 월요일 + 수동 | 검색 Recall@5 회귀 확인 (기준 0.8929에서 0.02 넘게 떨어지면 실패) |

### 평가 스크립트 (`backend/eval/`)

| 스크립트 | 재는 것 |
|---|---|
| `retrieval_regression.py` | 45문항 검색 Recall@5 회귀 |
| `evaluate_quality.py` | 답변 정답성·관련성·근거 충실성(0~2점), 환각, 범위 밖 거절. 30문항 × 5회 반복하고 Wilson 신뢰구간으로 보고 |
| `agreement.py` | LLM 채점과 사람 채점이 얼마나 일치하는지 (Cohen's kappa, 0~2점이라 가중 kappa) |
| `run_compliance.py` / `score_compliance.py` | 준수 점검 20건 판정 정확도 |
| `run_sql_eval.py` | 사용량 질문 30문항 실행 정확도 |
| `related_articles_eval.py` | 여러 조문이 필요한 질문에서 인용 관계로 조문을 넓히면 Recall@5가 얼마나 오르는지 |

"LLM 채점이 0% 환각이라고 했다"만으로는 믿기 어렵다. 그래서 반복 측정으로 신뢰구간을 붙이고, 사람이 같은 답변을 채점해서 LLM 채점과의 일치도를 함께 보고하도록 만들었다. 이유는 [ADR 0006](docs/adr/0006-evaluation-statistics.md), 실행 방법은 [평가 가이드](backend/eval/EVALUATION_GUIDE.md)에 있다.

---

## 13. API 한눈에 보기

| Method | Path | 설명 |
|---|---|---|
| `GET` | `/health` | Qdrant 컬렉션과 청크 로딩 상태 |
| `POST` | `/ask` | 법령 질문 (후속 질문, PDF 저장 요청 포함) |
| `POST` | `/documents/extract` | 문서에서 텍스트 추출 |
| `POST` | `/documents/summarize` | 추출 + 요약 + 토큰 사용량 |
| `GET` | `/reports/{파일}.pdf` | 생성된 보고서 다운로드 |
| `POST` | `/agents/compliance/runs` | 준수 점검 시작 (텍스트) |
| `POST` | `/agents/compliance/runs/upload` | 준수 점검 시작 (파일) |
| `GET` | `/agents/compliance/runs` | 최근 점검 목록 (사이드바) |
| `GET` | `/agents/compliance/runs/{id}` | 점검 상태·결과 |
| `DELETE` | `/agents/compliance/runs/{id}` | 끝난 점검 기록 삭제 |
| `GET` | `/agents/compliance/runs/{id}/events` | 진행 상황 SSE |
| `POST` | `/agents/compliance/runs/{id}/approve` | 승인·반려 |
| `POST` | `/analytics/ask` | 사용량 분석 질문 |
| `GET` | `/law/references/graph` | 조문 인용 관계 그래프 |
| — | `/mcp` | MCP Streamable HTTP |

질문 예시:

```bash
curl -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"고영향 인공지능이란 무엇인가요?"}'
```

응답에는 `answer`, `sources`(전체 조문 원문), `status`(`answered` / `insufficient_evidence`), `request_id`, 토큰 사용량, 실제 검색에 쓴 질문(`resolved_question`) 등이 들어 있다. 필드 전체와 문서 업로드 예시는 [API 가이드](docs/API_GUIDE.md)를 보면 된다.

---

## 14. 프로젝트 폴더

```text
rag_mini_pjt/
├── backend/
│   ├── app/            # FastAPI 진입점과 라우터 (ask, compliance, analytics, law)
│   ├── rag/            # 청킹, 검색, 리랭커, LangGraph QA 그래프, 도구 레지스트리, MCP 클라이언트
│   ├── agents/         # 준수 점검 그래프, SQL 에이전트, 사용량 분석 서비스
│   ├── mcp_server/     # MCP 서버 (stdio, HTTP)
│   ├── bots/           # Discord 봇
│   ├── documents/      # 문서 추출, PDF 보고서
│   ├── common/         # 설정, DB, 캐시, 관측 기록, 알림, Windows 이벤트 루프
│   ├── config/         # tools.json, mcp_servers.json
│   ├── docker/         # Qdrant·PostgreSQL compose, 초기화 SQL 001~007
│   ├── scripts/        # 색인, 시드 데이터, 도구 실패 보고, MCP 데모
│   ├── eval/           # 평가셋과 평가 스크립트
│   ├── tests/          # 단위 테스트, integration/ 통합 테스트
│   └── notebook/       # 청킹·검색 실험 기록
├── frontend/           # React 19 + Vite (질문, 준수 점검, 사용량 분석, 조문 관계)
├── plugin/ai-basic-act/ # Claude Code 플러그인
├── .claude-plugin/     # 플러그인 마켓플레이스 정의
├── agent-api/          # TypeScript 문서 분류·추출 에이전트 (별도 서브프로젝트)
└── docs/               # 아키텍처, ADR, 오류 분석, 업무 분석 등
```

`agent-api/`는 Python 백엔드와 별개로 만든 TypeScript 에이전트다. Claude와 OpenAI를 같은 인터페이스로 쓰고, Zod로 출력을 검증하고, LLM 채점과 사람 채점을 비교하는 실험이 들어 있다. 자세한 건 [agent-api/README.md](agent-api/README.md)에 있다.

---

## 15. 최근 추가·수정된 것

단계별로 크게 네 묶음을 더했다. 이슈 번호는 GitHub 이슈와 연결된다.

**M1. 기반 다지기**
CI 워크플로, 요청·모델·도구 호출 기록(`request_runs` 등)과 `X-Request-ID`, 대화 상태를 PostgreSQL 체크포인터로 저장, 도구 레지스트리(`tools.json`). 후속 질문 맥락은 최근 3턴까지만 넘긴다. (#5~#14)

**M2. MCP와 플러그인**
MCP 서버(stdio, HTTP `/mcp`, 토큰·호스트 제한), MCP 호출 기록, 외부 MCP 도구 사용, Claude Code 플러그인과 데모. (#15~#22)

**M3. 준수 점검 에이전트**
점검 스키마와 ReAct 에이전트, 인용 검증, 사람 승인, 점검 API와 SSE, PDF 보고서, Discord 웹후크·봇, 웹 "준수 점검" 탭, 조문 인용 관계 추출, MCP 점검 도구. (#23~#32)

**M4. 데이터 분석과 품질**
읽기 전용 분석 계정과 시드 데이터, Text-to-SQL 에이전트, 사용량 분석 API·화면·MCP 도구, 조문 관계 그래프 API·화면, SQL·답변 품질 평가와 통계, 주간 평가와 통합 테스트 CI, 오류 분석, 아키텍처·ADR 문서. (#33~#44)

**최근 수정**
- API 키를 `OPENAI_API_KEY` 하나로 통일했다. 예전 `LLM_API_KEY`는 호환용으로만 남겼다. (#45)
- Windows에서 PostgreSQL 비동기 연결이 실패하던 문제를 고쳤다. 서버는 `uv run python -m app`으로 띄운다. (#45)
- PowerShell에서 안 되던 `analytics_ro` 생성 명령을 `psql -f` 방식으로 바꿨다. (#45)
- 답변을 만드는 중에도 사이드바의 최근 질문을 눌러 바로 넘어갈 수 있게 했다. 하던 답변은 뒤에서 계속 만들어지고 끝나면 알림으로 뜬다. (#46)
- 후속 질문을 한 뒤 이전 답변의 `[S1]`을 눌러도 근거 패널이 안 뜨던 문제를 고쳤다. 이제 이전 답변의 출처도 패널에 열린다. (#47)
- 요청이 몰릴 때 "현재 사용량이 많습니다" 안내로 막는 과부하 보호를 넣었다. (#48)
- 후속 질문에 검색 결과만 다시 늘어놓던 문제를 고쳤다. 이제 답변 모델이 사용자가 실제로 쓴 후속 질문과 이전 대화를 함께 보고, "네/아니요, 이전 답변과 이런 점이 다릅니다"부터 답한다. 답변 속 `**굵게**`도 기호 그대로가 아니라 굵은 글씨로 보인다. (#49) 다른 대화에 갔다가 돌아와도 후속 질문까지 그대로 남는다. (#49)
- 준수 점검이 출력 길이 한도에 걸려 규칙 기반 판정으로 떨어지던 문제를 고쳤다. 점검 전용 한도 `RAG_COMPLIANCE_MAX_TOKENS`(기본 4096)를 두고, 그래도 규칙 기반으로 떨어지면 보고서와 서버 로그에 원인을 남긴다. (#51)
- 사이드바 목록을 탭별로 나눴다. 질문 기록 탭에는 최근 질문, 준수 점검 탭에는 최근 점검이 보이고, 지난 점검을 눌러 결과·승인·PDF를 다시 볼 수 있다. (#52)
- 질문을 보내자마자 사이드바 최근 질문에 "답변 작성 중…"으로 올라간다. 다른 질문을 보다가 다시 눌러도 요청을 또 보내지 않고 진행 중인 답변을 이어서 기다린다. (#50)

전체 목록은 [CHANGELOG](CHANGELOG.md)에 있다.

---

## 16. 남은 일

- 실제 LLM 키로 새 평가들(답변 품질 30×5회, 준수 점검 20건, SQL 30문항) 돌리고 숫자 채우기
- 승인 API(`/approve`)에 인증 붙이기. 지금은 누구나 호출할 수 있다
- 목록형 질문을 주체·의무 유형 메타데이터 필터로 고도화
- 스캔 PDF(이미지로 된 PDF) OCR 지원. 지금은 텍스트 PDF만 되고 스캔본은 422를 돌려준다
- GPU 리랭킹을 별도 작업 스레드로 빼고 동시 실행 수 제한
- 저장된 토큰 기록으로 비용 집계

---

## 17. 더 읽을 문서

| 문서 | 내용 |
|---|---|
| [아키텍처](docs/ARCHITECTURE.md) | 구성 요소와 데이터 흐름 |
| [현업 업무 분석](docs/BUSINESS_ANALYSIS.md) | 누가 왜 쓰는지, 도입 전후 비교, KPI |
| [ADR](docs/adr/README.md) | 주요 설계 결정 6건과 그 이유 |
| [오류 분석](docs/ERROR_ANALYSIS.md) | 도구 실패 상위 5개, 개발 중 겪은 오류 10건, 장애 주입 결과 |
| [시행착오 기록](docs/TRIALS_AND_ERRORS.md) | 청킹·검색을 바꿔 온 과정 |
| [평가 가이드](backend/eval/EVALUATION_GUIDE.md) | 평가 스크립트 실행법과 지표 해석 |
| [API 가이드](docs/API_GUIDE.md) | 요청·응답 상세와 문서 업로드 |
| [PostgreSQL ERD](docs/POSTGRES_ERD.md) | 전체 스키마 설계 (일부 테이블은 설계만 존재) |
| [변경 이력](CHANGELOG.md) | 버전별 변경 사항 |
