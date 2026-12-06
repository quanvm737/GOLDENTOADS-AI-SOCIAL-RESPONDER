from app.models import Answer, Question
from app.store import Store

Q = Question(message_id="M1", content="hi", created_at="2026-10-23 10:00:00")
A = Answer(message_id="M1", action="auto_reply", answer="ok", confidence=0.8)


def event(eid="E1", mid="M1"):
    return {"type": "event", "event_id": eid, "payload": {
        "message_id": mid, "content": "hi", "created_at": "2026-10-23 10:00:00",
        "pipeline_stage": "ANALYZED_ONLY"}}


def test_claim_once(tmp_path):
    s = Store(tmp_path / "a.db")
    assert s.claim("M1") is True and s.claim("M1") is False


def test_duplicate_event(tmp_path):
    s = Store(tmp_path / "a.db")
    assert s.save_event(event()) is True and s.save_event(event()) is False


def test_save_and_get(tmp_path):
    s = Store(tmp_path / "a.db")
    s.save_answer(Q, A)
    assert s.get("M1")["answer"]["answer"] == "ok"
    assert s.recent()[0]["question"]["content"] == "hi"
    assert s.stats()["by_action"] == {"auto_reply": 1}


def test_restart_keeps_unanswered_work(tmp_path):
    s = Store(tmp_path / "a.db")
    s.save_event(event())
    s.claim("M1")
    again = Store(tmp_path / "a.db")
    assert [q.message_id for q in again.pending()] == ["M1"]
    assert again.claim("M1") is True


def fill(tmp_path):
    s = Store(tmp_path / "f.db")
    rows = [("auto_reply", "trả lời theo nguồn"), ("escalate", "ca nhạy cảm, cần nhân viên"),
            ("escalate", "ca nhạy cảm, cần nhân viên"), ("escalate", "AI lỗi: Timeout"),
            ("escalate", "AI lỗi: RateLimit"), ("ignore", "spam")]
    for i, (action, reason) in enumerate(rows):
        s.save_answer(Question(message_id=f"M{i}", content=f"q{i}", created_at="2026-10-23 10:00:00"),
                      Answer(message_id=f"M{i}", action=action, reason=reason))
    return s


def test_stats_count_reasons_per_action(tmp_path):
    reasons = fill(tmp_path).stats()["by_reason"]
    assert reasons["escalate"] == {"ca nhạy cảm, cần nhân viên": 2, "AI lỗi": 2}
    assert reasons["ignore"] == {"spam": 1}


def test_recent_filters_by_action_and_reason(tmp_path):
    s = fill(tmp_path)
    assert len(s.recent(50, action="escalate")) == 4
    assert [r["question"]["content"] for r in s.recent(50, action="escalate", reason="AI lỗi")] == ["q4", "q3"]
    assert s.recent(50, reason="spam")[0]["answer"]["action"] == "ignore"
    assert s.recent(50, action="auto_reply", reason="spam") == []


def test_recent_filters_by_word(tmp_path):
    s = fill(tmp_path)
    assert [r["question"]["content"] for r in s.recent(50, contains="Q3")] == ["q3"]


def test_analytics_deduplicates_and_preserves_unknown_labels(tmp_path):
    from app.store import filter_report, summarize_report
    s = Store(tmp_path / 'report.db')
    first = event('E1', 'M1')
    first['payload'].update(film_id='F1', platform='web', topic='pricing', content='tập 3')
    second = {**first, 'event_id': 'E2'}
    s.save_event(first)
    s.save_event(second)
    s.save_event(event('E3', 'M2'))
    q = Question.from_event(first)
    s.save_answer(q, Answer(message_id='M1', action='auto_reply', confidence=.8, latency_ms=100))
    rows = s.analytics_rows()
    assert len(rows) == 2
    summary = summarize_report(rows)
    assert (summary['total'], summary['events'], summary['retry_events'], summary['waiting']) == (2, 3, 1, 1)
    filtered = filter_report(rows, {'film_id':'F1', 'episode':'3', 'start':'2026-10-23T03:00:00Z', 'end':'2026-10-23T10:00:00'})
    assert len(filtered) == 1 and filtered[0]['intent'] == ''
    assert filtered[0]['episode_origin'] == 'text'
    assert summarize_report(filtered)['auto_reply_pct'] == 100
    assert filter_report(rows, {'platform':'__unknown__'})[0]['message_id'] == 'M2'


def test_report_keywords_follow_filters_and_exclude_spam(tmp_path):
    from app.store import filter_report, summarize_report
    s = Store(tmp_path / 'words.db')
    for i in range(4):
        e = event('E'+str(i), 'M'+str(i))
        e['payload'].update(content='gia hạn', film_id='F1' if i < 3 else 'F2')
        s.save_event(e)
        s.save_event({**e, 'event_id':'retry'+str(i)})
    e = event('SPAM', 'SPAM')
    e['payload'].update(content='khuyến mãi khuyến mãi khuyến mãi', spam=True)
    s.save_event(e)
    rows = s.analytics_rows()
    words = summarize_report(rows)['keywords']
    assert words == [{'text':'gia hạn','count':4}]
    assert summarize_report(filter_report(rows,{'film_id':'F1'}))['keywords'] == [{'text':'gia hạn','count':3}]
    assert summarize_report(filter_report(rows,{'film_id':'F2'}))['keywords'] == []


def test_keyword_bubbles_group_by_input_topic():
    from app.store import summarize_report
    rows = []
    for topic, content in [('pricing','gia hạn'),('pricing','gia hạn'),('technical_issue','lỗi v502'),('spam','quảng cáo')]:
        rows.append({'question':{'content':content},'answer':None,'topic':topic,'action':'pending','status':'waiting','event_count':1})
    groups = summarize_report(rows)['keyword_groups']
    assert len(groups) == 2 and groups[0]['topic'] == 'pricing'
    assert groups[0]['comments'] == 2 and groups[0]['words'] == [{'text':'gia hạn','count':2}]
    assert groups[1]['topic'] == 'technical_issue'


def test_recent_filters_by_sender(tmp_path):
    s = Store(tmp_path / "u.db")
    for mid, user in (("U1", "SOC1"), ("U2", "SOC2"), ("U3", "SOC1")):
        s.save_answer(Question(message_id=mid, content=f"c{mid}", created_at="2026-10-23 10:00:00", user_id=user, platform="tiktok"),
                      Answer(message_id=mid, action="auto_reply"))
    assert sorted(r["question"]["message_id"] for r in s.recent(50, user="SOC1")) == ["U1", "U3"]
    assert s.recent(50, user="SOC9") == []


def test_recent_filters_by_film_topic_and_sentiment(tmp_path):
    s = Store(tmp_path / "l.db")
    labels = [("F1", "pricing", "neutral"), ("F1", "refund", "negative"), ("F2", "pricing", "negative")]
    for i, (film, topic, sentiment) in enumerate(labels):
        s.save_answer(Question(message_id=f"L{i}", content=f"c{i}", created_at="2026-10-23 10:00:00", film_id=film,
                               topic=topic, sentiment=sentiment), Answer(message_id=f"L{i}", action="auto_reply"))
    got = lambda **kw: sorted(r["question"]["content"] for r in s.recent(50, **kw))
    assert got(film_id="F1") == ["c0", "c1"] and got(topic="pricing") == ["c0", "c2"] and got(sentiment="negative") == ["c1", "c2"]
    assert got(film_id="F1", topic="pricing", sentiment="neutral") == ["c0"] and got(film_id="nope") == []


def test_recent_can_tell_social_questions_from_dashboard_tests(tmp_path):
    s = Store(tmp_path / "o.db")
    for mid in ("MSG1", "ASK-1", "MSG2"):
        s.save_answer(Question(message_id=mid, content=mid, created_at="2026-10-23 10:00:00"), Answer(message_id=mid, action="auto_reply"))
    ids = lambda origin: sorted(r["question"]["message_id"] for r in s.recent(50, origin=origin))
    assert ids("social") == ["MSG1", "MSG2"] and ids("test") == ["ASK-1"] and ids(None) == ["ASK-1", "MSG1", "MSG2"]


def replay_event(eid, mid, replay):
    e = event(eid, mid)
    e["is_replay"] = replay
    return e


def test_live_status_reports_rate_age_and_replays(tmp_path):
    s = Store(tmp_path / "live.db")
    assert s.live_status() == {"events": 0, "replays": 0, "per_minute": 0, "last_event_age_s": None, "recent_new": 0, "recent_total": 0}
    s.save_event(replay_event("E1", "M1", True))
    s.save_event(replay_event("E2", "M2", True))
    s.save_event(replay_event("E3", "M3", False))
    live = s.live_status()
    assert (live["events"], live["replays"], live["per_minute"]) == (3, 2, 3)
    assert live["recent_total"] == 3 and live["recent_new"] == 1 and 0 <= live["last_event_age_s"] < 5


def test_old_database_without_receive_time_still_opens(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE events(event_id TEXT PRIMARY KEY, message_id TEXT, raw TEXT)")
    db.execute("INSERT INTO events VALUES('E0','M0','{\"is_replay\": true}')")
    db.commit()
    db.close()
    s = Store(path)
    s.save_event(replay_event("E1", "M1", False))
    live = s.live_status()
    assert live["events"] == 2 and live["per_minute"] == 1 and live["replays"] == 1
