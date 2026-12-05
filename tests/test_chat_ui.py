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

    second = client.post("/api/v1/chat/open", headers=AUTH).json()
    assert second["greeting"] is None
    assert second["recent"] is True


def test_chat_requires_token(client):
    assert client.post("/api/v1/chat/say", json={"content": "hi"}).status_code == 401
    assert client.get("/api/v1/chat/messages").status_code == 401
