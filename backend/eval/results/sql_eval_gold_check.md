# Text-to-SQL 평가셋 점검 (gold)

> gold SQL을 예측으로 넣어 평가셋 자체가 검증기를 통과하고 시드 데이터(`scripts/seed_observability.py`)에서 실행되는지 확인한 결과예요. 모델 성능이 아니라서 100%가 정상입니다. 실제 LLM 결과는 `uv run python eval/run_sql_eval.py`로 만듭니다.

- 실행 시각: 2026-12-06T08:11:48
- 모드: gold, 모델: gold
- 문항: 30개
- 실행 성공률: 100.0%
- Execution Accuracy: 100.0%
- 평균 시도 횟수: 1.0 (재생성 0건)

| 분류 | 문항 | 실행 성공 | EX |
|---|---:|---:|---:|
| cache | 1 | 100% | 100% |
| compliance | 4 | 100% | 100% |
| errors | 6 | 100% | 100% |
| latency | 5 | 100% | 100% |
| tokens | 6 | 100% | 100% |
| volume | 8 | 100% | 100% |
