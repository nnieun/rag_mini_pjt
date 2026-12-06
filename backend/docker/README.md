# Qdrant + PostgreSQL

이 Compose 프로젝트는 법령 벡터 검색용 Qdrant와 서비스 데이터 저장용 PostgreSQL을 실행한다.

## 실행

```bash
cd backend/docker
docker compose up -d
docker compose ps
```

Qdrant가 이미 실행 중이면 PostgreSQL만 추가할 수 있다.

```bash
docker compose up -d postgres
```

이 명령은 기존 Qdrant 컨테이너와 `qdrant_storage` 볼륨을 삭제하지 않는다.

## 접속 정보

| 서비스 | 주소 |
|---|---|
| Qdrant API | `http://localhost:6333` |
| Qdrant Dashboard | `http://localhost:6333/dashboard` |
| PostgreSQL | `localhost:5432` |
| Database | `ai_basic_law` |
| User | `aiuser` |

기본 비밀번호는 로컬 개발 전용 `local_dev_password`다. 실제 배포에서는 Compose 실행 전 `POSTGRES_PASSWORD`와 `DATABASE_URL`을 반드시 변경한다.

## PostgreSQL 확인

```bash
cd backend
uv sync
uv run python scripts/check_postgres.py
```

또는 컨테이너에서 직접 확인한다.

```bash
docker compose exec postgres psql -U aiuser -d ai_basic_law -c '\dt'
```

## 초기 SQL 주의사항

`postgres-init/001_schema.sql`은 `postgres_storage` 볼륨이 비어 있는 최초 실행 때만 자동 실행된다. SQL을 수정해도 이미 생성된 DB에는 자동으로 다시 적용되지 않는다. 운영 단계에서는 Alembic 같은 마이그레이션 도구를 사용해야 한다.

PostgreSQL 데이터만 초기화해야 할 때는 Qdrant 볼륨을 건드리지 말고 PostgreSQL 볼륨만 명시적으로 삭제한다. 데이터가 모두 삭제되는 작업이므로 백업 후 실행한다.

```bash
docker compose down
docker volume rm docker-qdrant_postgres_storage
docker compose up -d postgres
```

`docker compose down -v`는 Qdrant 데이터 볼륨까지 함께 삭제하므로 사용하지 않는다.

## 사용량 분석용 읽기 전용 계정 (analytics_ro)

`postgres-init/007_analytics_ro.sql`은 SQL 에이전트가 쓰는 `analytics_ro` 역할을 만든다.

- `request_runs`, `model_calls`, `tool_calls`, `compliance_runs` 네 테이블만 SELECT 할 수 있다.
- 세션은 항상 읽기 전용(`default_transaction_read_only=on`)이고 쿼리는 5초가 지나면 취소된다.
- 비밀번호 기본값(`analytics_ro_local_password`)은 로컬 개발용이다. 외부에 여는 DB에서는 `ALTER ROLE analytics_ro PASSWORD '...'`로 바꾸고 `.env`의 `ANALYTICS_DATABASE_URL`도 맞춘다.

이미 만들어진 볼륨에는 자동으로 적용되지 않으므로 한 번 직접 실행한다. 여러 번 실행해도 안전하다.

```bash
# postgres-init은 컨테이너의 /docker-entrypoint-initdb.d에 연결돼 있다 (bash, PowerShell 공통)
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /docker-entrypoint-initdb.d/007_analytics_ro.sql'
```

대시보드를 실제 트래픽 없이 확인하려면 7일치 가짜 관측 데이터를 넣는다. `--clear`는 시드한 행만 지운다.

```bash
uv run python scripts/seed_observability.py          # 넣기 (다시 실행하면 지우고 새로 넣음)
uv run python scripts/seed_observability.py --clear  # 시드 데이터만 삭제
```
