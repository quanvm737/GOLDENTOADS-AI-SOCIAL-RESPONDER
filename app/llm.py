import json
import re
import time

from openai import OpenAI


class LLMError(Exception):
    pass


def _clean_json(text: str) -> str:
    """Một số nhà cung cấp bỏ qua response_format và bọc JSON trong ```json ... ``` hoặc thêm chữ thừa."""
    t = text.strip()
    m = re.match(r"^```(?:json)?\s*(.*?)\s*```$", t, re.S | re.I)
    if m:
        t = m.group(1).strip()
    if not t.startswith("{"):
        start, end = t.find("{"), t.rfind("}")
        if start != -1 and end > start:
            t = t[start:end + 1]
    return t


class LLMClient:
    def __init__(self, settings, sleep=time.sleep):
        if not settings.llm_api_key:
            raise LLMError("Thiếu LLM_API_KEY trong .env")
        self.model = settings.llm_model
        self.sleep = sleep
        try:
            timeout = float(getattr(settings, "llm_timeout", 10) or 10)
        except ValueError:
            timeout = 10.0
        self.client = OpenAI(base_url=settings.llm_base_url, api_key=settings.llm_api_key,
                             timeout=timeout, max_retries=0)

    def chat(self, system: str, user: str, json_mode: bool = False, max_tokens: int = 300) -> str:
        extra = {"response_format": {"type": "json_object"}} if json_mode else {}
        last = None
        for delay in (0.5, 1.0, None):
            try:
                r = self.client.chat.completions.create(
                    model=self.model, max_tokens=max_tokens, temperature=0,
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                    **extra)
                content = r.choices[0].message.content or ""
                return _clean_json(content) if json_mode else content
            except Exception as e:  # mạng, hết lượt, quá thời gian
                last = e
                if delay is not None:
                    self.sleep(delay)
        raise LLMError(type(last).__name__)


class MockLLM:
    """Không gọi mạng: trả nguyên văn nguồn đầu tiên."""

    def chat(self, system: str, user: str, json_mode: bool = False, max_tokens: int = 300) -> str:
        m = re.search(r"^SOURCE \[([^\]]+)\] (.*)$", user, re.M)
        if not m:
            return json.dumps({"sufficient": False, "answer": "", "used": []})
        return json.dumps({"sufficient": True, "answer": m.group(2), "used": [m.group(1)]}, ensure_ascii=False)


def get_llm(settings):
    return LLMClient(settings) if settings.llm_mode == "real" else MockLLM()
