import json
import re
import time

from openai import OpenAI


class LLMError(Exception):
    pass


class LLMClient:
    def __init__(self, settings, sleep=time.sleep):
        if not settings.llm_api_key:
            raise LLMError("Thiếu LLM_API_KEY trong .env")
        self.model = settings.llm_model
        self.sleep = sleep
        self.client = OpenAI(base_url=settings.llm_base_url, api_key=settings.llm_api_key,
                             timeout=10, max_retries=0)

    def chat(self, system: str, user: str, json_mode: bool = False, max_tokens: int = 300) -> str:
        extra = {"response_format": {"type": "json_object"}} if json_mode else {}
        last = None
        for delay in (0.5, 1.0, None):
            try:
                r = self.client.chat.completions.create(
                    model=self.model, max_tokens=max_tokens, temperature=0,
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                    **extra)
                return r.choices[0].message.content or ""
            except Exception as e:  # mạng, hết lượt, quá thời gian
                last = e
                if delay is not None:
                    self.sleep(delay)
        raise LLMError(type(last).__name__)


class MockLLM:
    """Không gọi mạng: chọn phương án đầu mỗi phần, hoặc sao nguồn cho bản nháp."""

    def chat(self, system: str, user: str, json_mode: bool = False, max_tokens: int = 300) -> str:
        if user.startswith("{"):
            parts = json.loads(user)["parts"]
            choices = [part["options"][0]["id"] for part in parts if part["options"]]
            return json.dumps({"sufficient": len(choices) == len(parts), "choices": choices})
        m = re.search(r"^SOURCE \[([^\]]+)\] (.*)$", user, re.M)
        if not m:
            return json.dumps({"sufficient": False, "answer": "", "used": []})
        return json.dumps({"sufficient": True, "answer": m.group(2), "used": [m.group(1)]}, ensure_ascii=False)


def get_llm(settings):
    return LLMClient(settings) if settings.llm_mode == "real" else MockLLM()
