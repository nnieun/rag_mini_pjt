from langchain_openai import ChatOpenAI
from langchain_openai import OpenAIEmbeddings

from common.telemetry import trace_callback_handler
from common.config import (
    API_KEY,
    BASE_URL,
    EMBEDDING_MODEL,
    MODEL,
)

def get_llm_model(
    model: str = MODEL,
    api_key: str | None = API_KEY,
    temperature: float = 0,
    max_tokens: int = 512
):
    if not api_key:
        raise ValueError("backend/.env에 OPENAI_API_KEY를 설정하세요.")

    return ChatOpenAI(
        model=model,
        api_key=api_key,
        base_url=BASE_URL,
        temperature=temperature,
        use_responses_api=False,  # base url로 할 때는 이부분 넣어야 함.(MonoRouter 사용)
        max_tokens=max_tokens,
        # 요청 범위 RequestTrace에 모든 호출의 토큰·지연을 기록한다.
        callbacks=[trace_callback_handler],
    )


def get_embedding_model():
    if not API_KEY:
        raise ValueError("backend/.env에 OPENAI_API_KEY를 설정하세요.")

    embedding_model = EMBEDDING_MODEL
    embeddings = OpenAIEmbeddings(
        api_key=API_KEY,
        base_url=BASE_URL,
        model=embedding_model
        )
    # print(embeddings)
    return embeddings