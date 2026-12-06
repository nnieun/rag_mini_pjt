BEGIN;

-- 자연어 사용량 분석(SQL 에이전트) 전용 읽기 전용 역할.
-- 관측 테이블 4개만 SELECT 할 수 있고, 쿼리는 5초를 넘기면 끊긴다.
-- 비밀번호는 로컬 개발용 기본값이다. 외부에 여는 DB에서는 반드시 바꾼다:
--   ALTER ROLE analytics_ro PASSWORD '...';
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'analytics_ro') THEN
        CREATE ROLE analytics_ro LOGIN PASSWORD 'analytics_ro_local_password'
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION
            CONNECTION LIMIT 5;
    END IF;
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO analytics_ro', current_database());
END
$$;

ALTER ROLE analytics_ro SET default_transaction_read_only = on;
ALTER ROLE analytics_ro SET statement_timeout = '5s';
ALTER ROLE analytics_ro SET idle_in_transaction_session_timeout = '10s';

GRANT USAGE ON SCHEMA public TO analytics_ro;
REVOKE CREATE ON SCHEMA public FROM analytics_ro;
GRANT SELECT ON request_runs, model_calls, tool_calls, compliance_runs TO analytics_ro;

COMMIT;
