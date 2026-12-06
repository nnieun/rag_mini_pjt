# 0003. 컴플라이언스 에이전트의 사람 승인을 LangGraph interrupt와 Postgres 체크포인터로 구현

- 상태: 채택 (M3, #23~#26)

## 맥락

고영향 AI 판정은 법적 의미가 있어 모델 판단만으로 보고서를 확정하면 안 된다. 승인은 몇 시간 뒤에 올 수 있고 그 사이 서버가 재시작될 수 있다.

## 결정

- 그래프: ingest → profile → agent⇄tools(최대 8회) → assess → validate(인용 재시도 1회) → human_review 또는 finalize.
- 고영향 해당이거나 신뢰도 0.7 미만이면 `interrupt()`로 멈추고 `awaiting_approval` 상태를 남긴다.
- 상태는 `AsyncPostgresSaver`에 thread_id 단위로 저장하고, 승인은 `Command(resume=...)`로 이어 간다.
- 실행 메타데이터(상태, 판정, 보고서 URL)는 `compliance_runs`에, 진행 이벤트는 SSE로 보낸다.

## 결과

- 재시작 후에도 승인할 수 있다(로컬 PostgreSQL로 확인).
- 인용 검증으로 근거 목록에 없는 출처를 쓰는 판정을 막는다.
- 대가: 체크포인트 테이블이 커지므로 보존 기간 정책이 필요하다(미구현).
