"""Retrieval evaluation backed by Evidently's ranking metrics."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd
from evidently import Report
from evidently.core.datasets import DataDefinition, Dataset, Recsys
from evidently.metrics import FBetaTopK, PrecisionTopK, RecallTopK

from app.knowledge import KnowledgeBase

TESTSET_DIR = Path(__file__).parent / "testsets"
RETRIEVAL_METRIC_VERSION = 2


def load_testset(name: str = "retrieval") -> list[dict]:
    path = TESTSET_DIR / (name if name.endswith(".json") else f"{name}.json")
    cases = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"Empty or invalid retrieval testset: {path}")
    return cases


def _value_at_k(snapshot: dict, metric_name: str, k: int) -> float:
    item = next(metric for metric in snapshot["metrics"] if metric["metric_name"].startswith(metric_name))
    values = item["value"]["value"]
    ranks = item["value"]["rank"]
    for index, rank in ranks.items():
        if int(rank) == k:
            value = values[index]
            return float(value) if value is not None else 0.0
    raise ValueError(f"Evidently did not return rank {k} for {metric_name}")


def _precision_ceiling(cases: list[dict], k: int) -> float:
    """Maximum achievable macro Precision@k for a testset's gold labels."""
    if not cases:
        return 0.0
    return sum(min(k, len(set(case["relevant_sources"]))) / k for case in cases) / len(cases)


def testset_precision_ceilings(k: int = 10) -> dict[str, float]:
    """Return a ceiling for every checked-in testset, not just the selected one."""
    paths = sorted(TESTSET_DIR.glob("*.json"))
    return {path.stem: round(_precision_ceiling(load_testset(path.stem), k), 8) for path in paths}


def evaluate_retrieval(data_dir: str | Path, testset: str = "retrieval", k: int = 10) -> dict:
    cases = load_testset(testset)
    kb = KnowledgeBase.load(data_dir)
    records: list[dict] = []
    for case in cases:
        query_id = str(case["id"])
        at = datetime.fromisoformat(case["created_at"])
        relevant = {str(value) for value in case["relevant_sources"]}
        if case.get("retrieval_mode") == "schedule":
            found = kb.schedule(case["film_id"], case.get("episode_no"), at)[:k]
        elif case.get("retrieval_mode") == "film_info":
            source = kb.film_info(case["film_id"], need_runtime=True)
            found = [source] if source else []
        else:
            found = kb.search(case["content"], case.get("film_id"), at, k=k)
        candidates: dict[str, tuple[float, bool]] = {
            source.code: (float(k - rank), source.code in relevant)
            for rank, source in enumerate(found, 1)
        }
        # Empty slots count toward Precision@k. Keep missed gold labels below
        # those slots so they contribute only to the Recall@k denominator.
        while len(candidates) < k:
            candidates[f"__empty_slot_{query_id}_{len(candidates)}"] = (-1.0 - len(candidates), False)
        for rank, code in enumerate(sorted(relevant - candidates.keys()), k + 1):
            candidates[code] = (-float(rank), True)
        for source_id, (score, is_relevant) in candidates.items():
            records.append({"user_id": query_id, "item_id": source_id,
                            "target": int(is_relevant), "prediction": score})

    frame = pd.DataFrame.from_records(records)
    definition = DataDefinition(ranking=[Recsys()])
    dataset = Dataset.from_pandas(frame, data_definition=definition)
    report = Report(metrics=[PrecisionTopK(k=k), RecallTopK(k=k), FBetaTopK(k=k, beta=1.0)]).run(dataset)
    # Evidently emits NaN for F1 when both precision and recall are zero.
    report_json = json.loads(report.json(), parse_constant=lambda _: None)
    ceilings = testset_precision_ceilings(k)
    return {
        "precision@5": _value_at_k(report_json, "PrecisionTopK", 5),
        "recall@5": _value_at_k(report_json, "RecallTopK", 5),
        "precision@10": _value_at_k(report_json, "PrecisionTopK", k),
        "recall@10": _value_at_k(report_json, "RecallTopK", k),
        "f1@10": _value_at_k(report_json, "FBetaTopK", k),
        "case_count": len(cases),
        "precision@10_theoretical_ceiling": ceilings,
        "evidently_report": report_json,
    }
