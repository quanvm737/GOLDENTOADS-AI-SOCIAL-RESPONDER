from eval.metrics import action_metrics, compute, source_metrics


def case(expect, action, sources=()):
    return {"expect": expect, "actual": {"action": action, "sources": list(sources)}}


def test_source_precision_recall_f1():
    rows = [case({"sources_include": ["A", "B"]}, "auto_reply", ["A", "X"]), case({"sources_include": ["C"]}, "auto_reply", ["C"]), case({"action": "ignore"}, "ignore")]
    m = source_metrics(rows)
    assert m["cases"] == 2 and (m["tp"], m["fp"], m["fn"]) == (2, 1, 1)
    assert m["precision"] == round(2 / 3, 3) and m["recall"] == round(2 / 3, 3) and m["all_expected_sources_found"] == "1/2"


def test_action_metrics_count_each_mistake_once_per_side():
    rows = [case({"action": "auto_reply"}, "auto_reply"), case({"action": "auto_reply"}, "ask_clarify"), case({"action": "escalate"}, "escalate"), case({}, "ignore")]
    m = action_metrics(rows)
    assert m["accuracy"] == "2/3"
    assert (m["per_action"]["auto_reply"]["tp"], m["per_action"]["auto_reply"]["fn"]) == (1, 1)
    assert (m["per_action"]["ask_clarify"]["fp"], m["per_action"]["escalate"]["precision"]) == (1, 1.0)


def test_a_list_of_accepted_actions_counts_as_correct_when_hit():
    m = action_metrics([case({"action": ["escalate", "ask_clarify"]}, "ask_clarify")])
    assert m["accuracy"] == "1/1" and m["per_action"]["ask_clarify"]["recall"] == 1.0


def test_compute_returns_both_groups():
    assert set(compute([case({"action": "ignore"}, "ignore")])) == {"sources", "actions"}
