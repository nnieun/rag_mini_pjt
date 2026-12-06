import unittest
from unittest.mock import patch

import httpx
from langchain_openai import ChatOpenAI
from openai import AuthenticationError, LengthFinishReasonError
from openai.types.chat import ChatCompletion

from agents.compliance_graph import build_compliance_graph, describe_llm_error, with_max_tokens


def length_error() -> LengthFinishReasonError:
    completion = ChatCompletion.model_validate(
        {
            "id": "c1", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "length",
                         "message": {"role": "assistant", "content": "{\"high_impact\": "}}],
        }
    )
    return LengthFinishReasonError(completion=completion)


class FallbackReasonTest(unittest.TestCase):
    def test_reasons_are_readable(self):
        self.assertIn("출력 길이 한도", describe_llm_error(length_error()))
        self.assertIn("429", describe_llm_error(RuntimeError("Error code: 429 - rate limit")))
        request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
        auth = AuthenticationError("bad key", response=httpx.Response(401, request=request), body=None)
        self.assertIn("OPENAI_API_KEY", describe_llm_error(auth))
        self.assertEqual(describe_llm_error(ValueError("x")), "ValueError: x")

    def test_compliance_llm_gets_a_bigger_output_limit(self):
        llm = ChatOpenAI(model="m", api_key="sk-test", max_tokens=1200)
        bigger = with_max_tokens(llm, 4096)
        self.assertEqual((llm.max_tokens, bigger.max_tokens), (1200, 4096))
        self.assertIs(with_max_tokens(bigger, 2000), bigger)  # 이미 충분하면 그대로
        fake = object()
        self.assertIs(with_max_tokens(fake, 4096), fake)

    def test_graph_uses_env_limit(self):
        class Pipeline:
            llm = ChatOpenAI(model="m", api_key="sk-test", max_tokens=1200)

        captured = {}
        original = with_max_tokens

        def spy(llm, max_tokens):
            captured["max_tokens"] = max_tokens
            return original(llm, max_tokens)

        with patch.dict("os.environ", {"RAG_COMPLIANCE_MAX_TOKENS": "5000"}), patch(
            "agents.compliance_graph.with_max_tokens", spy
        ):
            build_compliance_graph(Pipeline())
        self.assertEqual(captured["max_tokens"], 5000)
