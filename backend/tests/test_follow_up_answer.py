import asyncio
import unittest
from types import SimpleNamespace

from rag.graph import LangGraphRAG, conversation_text
from rag.pipeline import FOLLOW_UP_INSTRUCTION, RAGPipeline
from tests.test_agentic_features import AgenticFakePipeline
from tests.test_pipeline import FakeRetriever

HISTORY = [
    {
        "question": "투명성 의무 관련 조문 정리해줘",
        "answer": "제31조는 투명성 확보 의무입니다. [S1]",
        "source_articles": ["제31조", "제2조"],
    }
]


class RecordingLLM:
    def __init__(self):
        self.messages = None

    async def ainvoke(self, messages):
        self.messages = messages
        return SimpleNamespace(content="[[ANSWERABLE:YES]]\n아니요, 중복이 아닙니다. [S1]")


class RecordingPipeline(AgenticFakePipeline):
    def __init__(self):
        super().__init__()
        self.answer_kwargs = []

    async def answer(self, question, **kwargs):
        self.answer_kwargs.append(kwargs)
        return await super().answer(question, **kwargs)


class FollowUpPromptTest(unittest.TestCase):
    def test_follow_up_prompt_has_user_question_and_conversation(self):
        llm = RecordingLLM()
        pipeline = RAGPipeline(retriever=FakeRetriever(), llm=llm)
        result = asyncio.run(
            pipeline.answer(
                "투명성 의무 관련 조문 전체 정리",  # 검색 질의는 목록형이어도
                user_question="중복으로 준거야?",  # 사용자의 질문은 목록 요청이 아니다
                conversation=conversation_text(HISTORY),
            )
        )
        system, human = llm.messages[0][1], llm.messages[1][1]
        self.assertIn(FOLLOW_UP_INSTRUCTION, system)
        self.assertNotIn("RELATED_SOURCES", system)
        self.assertIn("사용자의 후속 질문: 중복으로 준거야?", human)
        self.assertIn("제31조는 투명성 확보 의무입니다", human)
        self.assertTrue(result.answer.startswith("아니요"))
        self.assertIn("첫 문장은 '중복으로 준거야?'에 대한 직접 답", human)
        self.assertEqual([source.source_id for source in result.sources], ["S1"])

    def test_first_question_prompt_is_unchanged(self):
        llm = RecordingLLM()
        pipeline = RAGPipeline(retriever=FakeRetriever(), llm=llm)
        asyncio.run(pipeline.answer("고영향 인공지능이란?"))
        self.assertNotIn(FOLLOW_UP_INSTRUCTION, llm.messages[0][1])
        self.assertTrue(llm.messages[1][1].startswith("질문: 고영향 인공지능이란?"))

    def test_conversation_text(self):
        text = conversation_text(HISTORY)
        self.assertIn("[1] 질문: 투명성 의무 관련 조문 정리해줘", text)
        self.assertIn("인용한 조문: 제31조, 제2조", text)
        self.assertEqual(len(conversation_text([{**HISTORY[0], "answer": "가" * 5000}], answer_chars=100)) < 300, True)


class FollowUpGraphTest(unittest.IsolatedAsyncioTestCase):
    async def test_graph_passes_user_question_and_history_to_generation(self):
        pipeline = RecordingPipeline()
        await LangGraphRAG(pipeline).answer("중복으로 준거야?", history=HISTORY)
        kwargs = pipeline.answer_kwargs[-1]
        self.assertEqual(kwargs["user_question"], "중복으로 준거야?")
        self.assertIn("제31조는 투명성 확보 의무입니다", kwargs["conversation"])

    async def test_first_question_has_no_follow_up_context(self):
        pipeline = RecordingPipeline()
        await LangGraphRAG(pipeline).answer("고영향 인공지능이란?")
        self.assertNotIn("user_question", pipeline.answer_kwargs[-1])
