"""聊天式记录界面：/chat/say | messages | open。"""

from __future__ import annotations

AUTH = {"Authorization": "Bearer test-token"}


def test_say_stores_entry_and_replies_with_question(client):
    response = client.post(
        "/api/v1/chat/say",
        json={"content": "去年冬天我妈住院，我天天往医院跑"},
        headers=AUTH,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["reply"]
    assert data["question"]["target"] == "place"
    assert data["task_id"]

    entries = client.get("/api/v1/entries", headers=AUTH).json()
    assert entries["total"] == 1

    messages = client.get("/api/v1/chat/messages", headers=AUTH).json()["messages"]
    assert [message["role"] for message in messages] == ["user", "assistant"]
    assert messages[1]["question"]["text"]


def test_say_respects_user_who_does_not_want_to_talk(client):
    response = client.post(
        "/api/v1/chat/say",
        json={"content": "今天不想说了，只想记一句"},
        headers=AUTH,
    )
    data = response.json()
    assert data["question"] is None
    assert data["reply"]


def test_open_greets_first_time_then_stays_quiet(client):
    first = client.post("/api/v1/chat/open", headers=AUTH).json()
    assert first["greeting"]
    assert first["question"]
    assert first["resumed"] is False

    second = client.post("/api/v1/chat/open", headers=AUTH).json()
    assert second["greeting"] is None
    assert second["recent"] is True


def test_open_resumes_unanswered_question(client):
    """上次的问题没回答就离开，回来时应接着问，而不是重新开场。"""
    first = client.post(
        "/api/v1/chat/say",
        json={"content": "去年冬天我妈住院，我天天往医院跑"},
        headers=AUTH,
    ).json()
    assert first["question"]["text"] == "是在哪家医院？"

    # 模拟离开很久：把最后一条消息挪到 6 小时以前
    db = client.app.state.db
    db.conn.execute(
        "UPDATE chat_messages SET created_at = '2026-01-01T00:00:00+00:00'"
    )
    db.conn.commit()

    resumed = client.post("/api/v1/chat/open", headers=AUTH).json()
    assert resumed["resumed"] is True
    assert resumed["greeting"]
    assert resumed["question"]["text"] == "是在哪家医院？"


def test_open_does_not_resume_after_question_was_answered(client):
    client.post(
        "/api/v1/chat/say",
        json={"content": "去年冬天我妈住院，我天天往医院跑"},
        headers=AUTH,
    )
    # 用户明确收住，助手不再提问 → 没有待答问题
    client.post(
        "/api/v1/chat/say",
        json={"content": "今天不想说了"},
        headers=AUTH,
    )
    db = client.app.state.db
    db.conn.execute(
        "UPDATE chat_messages SET created_at = '2026-01-01T00:00:00+00:00'"
    )
    db.conn.commit()

    opened = client.post("/api/v1/chat/open", headers=AUTH).json()
    assert opened["greeting"]
    assert opened["resumed"] is False


def test_chat_requires_token(client):
    assert client.post("/api/v1/chat/say", json={"content": "hi"}).status_code == 401
    assert client.get("/api/v1/chat/messages").status_code == 401
