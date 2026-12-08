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


def test_json_mode_strips_code_fences():
    from app.llm import _clean_json
    assert _clean_json('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert _clean_json('Đây là kết quả: {"a": 1} xong.') == '{"a": 1}'
    assert _clean_json('{"a": 1}') == '{"a": 1}'


def test_timeout_from_settings():
    client = LLMClient(Settings(llm_mode="real", llm_api_key="x", llm_timeout="45"))
    assert client.client.timeout == 45.0
