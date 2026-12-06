import pytest

from app.config import Settings
from app.llm import LLMClient, LLMError


def test_retries_then_raises(monkeypatch):
    client = LLMClient(Settings(llm_mode="real", llm_api_key="x"), sleep=lambda _: None)
    calls = []

    def boom(**kw):
        calls.append(kw)
        raise TimeoutError()

    monkeypatch.setattr(client.client.chat.completions, "create", boom)
    with pytest.raises(LLMError):
        client.chat("s", "u")
    assert len(calls) == 3
