# 0001. MCP 서버를 FastAPI `/mcp`와 stdio 두 경로로 제공

- 상태: 채택 (M2, #15~#17)

## 맥락

법령 도구(SearchLaw, GetArticle 등)를 Claude Code, Claude Desktop 같은 MCP 클라이언트에서 쓰게 하려고 했다. 별도 MCP 서버 프로세스를 두면 Qdrant 연결, 임베딩 클라이언트, 답변 그래프를 한 벌 더 띄워야 하고, 호출 기록도 두 곳으로 갈라진다.

## 결정

- `mcp_server/server.py`의 `build_server()` 하나로 서버를 만든다.
- FastAPI 앱 안에 Streamable HTTP(`/mcp`, stateless, JSON 응답)로 붙여 앱의 파이프라인, 답변 그래프, 컴플라이언스 서비스를 그대로 쓴다.
- 로컬 데스크톱 클라이언트용으로 stdio 진입점(`python -m mcp_server`)도 둔다.
- 외부에 열 때를 대비해 bearer 토큰(`RAG_MCP_TOKEN`)과 Host/Origin 허용 목록(DNS rebinding 방지)을 둔다.
- 모든 MCP 호출은 `channel='mcp'`로 `tool_calls`에 기록한다.

## 결과

- 장점: 리소스 한 벌, 기록 한 곳. API와 MCP의 검색 품질이 같다.
- 단점: 세션 매니저가 앱 수명에 묶여 테스트마다 앱을 새로 만들어야 한다(ERROR_ANALYSIS 2.3). `/mcp`는 정확한 경로 매칭이 필요하다(2.4).
