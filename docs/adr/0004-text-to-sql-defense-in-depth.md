# 0004. Text-to-SQL은 검증기, 읽기 전용 역할, 트랜잭션 제한의 3중 방어

- 상태: 채택 (M4, #33~#35)

## 맥락

운영자가 "지난주 실패율이 높은 도구는?"처럼 물으면 모델이 SQL을 쓴다. 모델 출력은 신뢰할 수 없고, 프롬프트 주입으로 쓰기 쿼리나 시스템 정보 조회가 나올 수 있다.

## 결정

1. 프롬프트에는 관측 테이블 4개(request_runs, model_calls, tool_calls, compliance_runs)만 보여 준다.
2. `validate_sql`(sqlglot): SELECT 하나, 허용 테이블만(CTE 이름 제외), `pg_*`·`current_*`(시각 제외)·`set_config` 등 금지, INTO·FOR UPDATE·쓰기 CTE 금지, LIMIT 500 이하로 강제.
3. 실행은 `analytics_ro` 역할: 네 테이블 SELECT 권한만, 세션 기본 읽기 전용, `statement_timeout=5s`.
4. 실행 트랜잭션도 `READ ONLY`, `SET LOCAL statement_timeout`.
5. 검증·실행 오류는 모델에 돌려줘 최대 2번 다시 쓰게 하고, 생성 SQL은 항상 응답에 함께 보여 준다.

## 결과

- 검증기를 우회해도 DB 권한에서 막힌다(테스트로 확인).
- 30문항 평가셋으로 실행 성공률과 Execution Accuracy를 잰다(실제 LLM 측정은 로컬에서).
- 한계: 결과가 맞는지(의미적 정확성)는 사람이 SQL을 보고 판단해야 한다.
