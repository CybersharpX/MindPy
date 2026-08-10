"""
Tests for the LLM manager's provider selection and streaming behavior.
"""

import pytest

from mindpy.llm.manager import LLMManager
from mindpy.llm.provider import LLMMessage, LLMProvider, LLMResponse, MessageRole


class StaticProvider(LLMProvider):
    def __init__(self, *, streaming: bool = True) -> None:
        super().__init__(model="static")
        self.streaming = streaming
        self.generated_kwargs = None

    async def generate(self, messages: list[LLMMessage], **kwargs) -> LLMResponse:
        self.generated_kwargs = kwargs
        return LLMResponse(content=messages[-1].content.upper(), model=self.model)

    async def generate_stream(self, messages: list[LLMMessage], **kwargs):
        yield "chunk-1"
        yield "chunk-2"

    def supports_streaming(self) -> bool:
        return self.streaming

    def supports_function_calling(self) -> bool:
        return False


def user_message(content: str = "hello") -> list[LLMMessage]:
    return [LLMMessage(role=MessageRole.USER, content=content)]


class TestLLMManager:
    async def test_generate_uses_default_provider_and_forwards_kwargs(self) -> None:
        manager = LLMManager()
        provider = StaticProvider()
        manager.register_provider("static", provider)
        assert manager.set_default_provider("static") is True

        response = await manager.generate(user_message(), temperature=0.2)

        assert response.content == "HELLO"
        assert provider.generated_kwargs == {"temperature": 0.2}

    async def test_generate_with_missing_provider_raises_clear_error(self) -> None:
        manager = LLMManager()

        with pytest.raises(ValueError, match="Provider not found: missing"):
            await manager.generate(user_message(), provider="missing")

    async def test_generate_stream_yields_provider_chunks(self) -> None:
        manager = LLMManager()
        manager.register_provider("static", StaticProvider(streaming=True))
        manager.set_default_provider("static")

        chunks = [chunk async for chunk in manager.generate_stream(user_message())]

        assert chunks == ["chunk-1", "chunk-2"]

    async def test_generate_stream_rejects_non_streaming_provider(self) -> None:
        manager = LLMManager()
        manager.register_provider("static", StaticProvider(streaming=False))
        manager.set_default_provider("static")

        with pytest.raises(ValueError, match="Provider does not support streaming"):
            [chunk async for chunk in manager.generate_stream(user_message())]

    def test_unregister_provider_does_not_report_missing_provider_as_removed(self) -> None:
        manager = LLMManager()
        manager.register_provider("static", StaticProvider())

        assert manager.unregister_provider("static") is True
        assert manager.unregister_provider("static") is False
        assert manager.get_providers() == []
