import os

from dotenv import load_dotenv

load_dotenv(override=True)

# LLM과 임베딩이 같은 키를 쓴다. OPENAI_API_KEY가 기본이다.
# OPENAI_API_KEY가 있으면 공식 OpenAI 엔드포인트를 쓴다(다른 주소는 OPENAI_BASE_URL로만 지정).
# OPENAI_API_KEY가 비어 있을 때만 예전 이름 LLM_API_KEY/LLM_BASE_URL(OpenAI 호환 게이트웨이)을 읽는다.
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
if OPENAI_API_KEY:
    API_KEY = OPENAI_API_KEY
    BASE_URL = os.getenv("OPENAI_BASE_URL", "").strip() or None
else:
    API_KEY = os.getenv("LLM_API_KEY", "").strip() or None
    BASE_URL = os.getenv("LLM_BASE_URL", "").strip() or None

MODEL = os.getenv("LLM_MODEL", "gpt-5.4-mini")
TEMPERATURE = os.getenv("LLM_TEMPERATURE", 2)
MAX_TOKENS = os.getenv("LLM_MAX_TOKENS", 2086)

EMBEDDING_MODEL = os.getenv(
    "EMBEDDING_MODEL",
    "text-embedding-3-small"
)

QDRANT_URL = os.getenv(
    "QDRANT_URL",
    "http://localhost:6333"
)

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://aiuser:local_dev_password@localhost:5432/ai_basic_law",
)
