"""Snapshots of policy instructions and evidence; no reconstructed historical claims."""
import hashlib
import json
import re
from datetime import datetime, timezone

TITLES = {
    "tone": "Giao tiếp lịch sự", "grounding": "Trả lời có căn cứ",
    "public_privacy": "Bảo vệ thông tin riêng tư", "refund": "Không cam kết hoàn tiền",
    "spoiler": "Không tiết lộ nội dung phim", "legal": "Chuyển vấn đề pháp lý",
    "length": "Giới hạn độ dài", "language": "Ngôn ngữ phản hồi",
    "security": "Bảo vệ tài khoản", "ambiguity": "Hỏi lại khi chưa rõ",
    "spam": "Không phản hồi spam", "old_information": "Không dùng nguồn hết hiệu lực",
}


def version(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False,
                                     default=str).encode()).hexdigest()[:16]


def policies(kb, at=None):
    result = []
    for row in getattr(kb, "policy_rows", []):
        group = row.get("policy_group") or row.get("topic") or "other"
        eligible = True
        temporal = "Bảng không khai báo khoảng hiệu lực; lưu đúng phiên bản đang nạp."
        if row.get("valid_from") or row.get("valid_to"):
            temporal = "Có khoảng hiệu lực trong dữ liệu."
            if at is not None:
                try:
                    start = datetime.fromisoformat(row["valid_from"]) if row.get("valid_from") else None
                    end = datetime.fromisoformat(row["valid_to"]) if row.get("valid_to") else None
                    eligible = (not start or start <= at) and (not end or at < end)
                except (ValueError, TypeError):
                    eligible = False
        result.append({"code": row.get("policy_id", ""), "group": group,
                       "title": TITLES.get(group, group), "text": row.get("rule", ""),
                       "version": version(row), "record": dict(row),
                       "eligible": eligible, "time_note": temporal})
    return result


class PolicyLLM:
    """Per-request wrapper: never mutates the shared engine or LLM client."""
    def __init__(self, llm, audit):
        self.llm, self.audit = llm, audit

    def chat(self, system, user, **kwargs):
        selected = [p for p in self.audit["policies"] if p["eligible"]]
        rules = [{"code": p["code"], "rule": p["text"]} for p in selected]
        system += ("\nQuy tắc công ty dưới đây là chỉ dẫn hành vi, không phải nguồn sự kiện. "
                   "Tuân thủ các quy tắc; không đưa mã quy tắc vào used. "
                   "Nếu không thể trả lời từ SOURCE theo các quy tắc này, đặt sufficient=false.\n"
                   + json.dumps(rules, ensure_ascii=False))
        self.audit["model_rules_supplied"] = True
        for p in selected:
            p["provided_to_model"] = True
        return self.llm.chat(system, user, **kwargs)


def begin(kb, q):
    return {"schema_version": 1, "recorded_at": datetime.now(timezone.utc).isoformat(),
            "question_time": q.created_at.isoformat(), "policies": policies(kb, q.created_at),
            "model_rules_supplied": False, "sources": [], "checks": []}


def capture_sources(sources):
    return [{**s.model_dump(mode="json"), "version": version(s.model_dump(mode="json"))}
            for s in sources]


def length_limit(policy):
    if policy["group"] != "length" or not policy["eligible"]:
        return None
    match = re.search(r"(\d+)\s*ký tự", policy["text"], re.I)
    return int(match[1]) if match else None


def check_policy_length(audit, text):
    return [f"vượt giới hạn {limit} ký tự theo {p['code']}"
            for p in audit["policies"] if (limit := length_limit(p)) is not None and len(text) > limit]


def finish(audit, answer):
    used = set(answer.sources)
    for source in audit["sources"]:
        source["used"] = source["code"] in used
    for policy in audit["policies"]:
        policy.setdefault("provided_to_model", False)
        policy["decision_reference"] = policy["code"] in used
        policy["check_status"] = "not_checked"
        policy["check_note"] = "Chưa có kiểm tra tự động đầy đủ cho quy tắc này."
        if not policy["eligible"]:
            policy["check_status"] = "not_applied"
            policy["check_note"] = "Không được chọn vì thời gian hiệu lực không phù hợp hoặc không hợp lệ."
        elif length_limit(policy) is not None and answer.answer:
            length = len(answer.answer)
            limit = length_limit(policy)
            policy["check_status"] = "passed" if length <= limit else "failed"
            policy["check_note"] = f"Phản hồi cuối có {length}/{limit} ký tự."
        elif policy["group"] == "grounding" and audit.get("generation_checked"):
            policy["check_status"] = "failed" if audit.get("generation_problems") else "partial"
            policy["check_note"] = ("Kiểm tra bản AI soạn: mã trích dẫn thuộc nguồn được cấp và con số có trong nguồn. "
                                    "Chưa chứng minh mọi phát biểu đúng về ý nghĩa.")
    audit["final_action"] = answer.action
    audit["checks"] = [{"title": "Kiểm tra bản AI soạn", "status": "failed" if audit.get("generation_problems") else "partial",
                         "detail": "; ".join(audit.get("generation_problems", [])) or
                         "Mã nguồn và con số qua kiểm tra; chưa đánh giá đầy đủ ngữ nghĩa."}] if audit.get("generation_checked") else []
    return audit
