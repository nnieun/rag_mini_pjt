# 아키텍처 결정 기록 (ADR)

중요한 설계 결정마다 맥락, 결정, 결과를 한 장으로 남긴다. 결정이 바뀌면 기존 문서를 고치지 않고 새 ADR을 추가하고 이전 문서 상태를 "대체됨"으로 바꾼다.

| 번호 | 제목 | 상태 |
|---|---|---|
| [0001](0001-mcp-server-in-fastapi.md) | MCP 서버를 FastAPI `/mcp`와 stdio 두 경로로 제공 | 채택 |
| [0002](0002-discord-notifier.md) | 알림 채널로 Slack 대신 Discord, `Notifier` 인터페이스 뒤에 둠 | 채택 |
| [0003](0003-compliance-human-in-the-loop.md) | 컴플라이언스 에이전트의 사람 승인을 LangGraph interrupt와 Postgres 체크포인터로 구현 | 채택 |
| [0004](0004-text-to-sql-defense-in-depth.md) | Text-to-SQL은 검증기, 읽기 전용 역할, 트랜잭션 제한의 3중 방어 | 채택 |
| [0005](0005-article-reference-graph.md) | 조문 참조 관계는 그래프 DB 없이 청크에서 계산 | 채택 |
| [0006](0006-evaluation-statistics.md) | 평가 수치에 Wilson 신뢰구간과 kappa를 붙이고 Recall@5를 CI 게이트로 | 채택 |
